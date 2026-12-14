"""Presence sources and the factory that builds them.

Adding a new input type means three things: a ``SourceConfig`` builder that the
config flow can produce, a ``PresenceSource`` subclass, and an entry in
``SOURCE_CLASSES``. Nothing else in the integration needs to know about it.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from homeassistant.const import ATTR_FRIENDLY_NAME
from homeassistant.core import HomeAssistant
from homeassistant.util import slugify

from ..const import (
    CONF_ACTIVE_STATES,
    CONF_ENTITY_ID,
    CONF_INVERT,
    CONF_NAME,
    CONF_NUMERIC_DIRECTION,
    CONF_NUMERIC_PEAK,
    CONF_NUMERIC_THRESHOLD,
    CONF_ROLE,
    CONF_SOURCE_ID,
    CONF_SOURCE_TYPE,
    CONF_WEIGHT,
    DEFAULT_WEIGHT_BY_ROLE,
    SOURCE_TYPE_ENTITY,
    SOURCE_TYPE_MANUAL,
    SOURCE_TYPE_MQTT,
    SOURCE_TYPE_WEBHOOK,
    NumericDirection,
    SourceRole,
)
from .base import PresenceSource, SourceConfig
from .entity import EntityPresenceSource
from .manual import ManualPresenceSource
from .mqtt import MqttPresenceSource
from .webhook import WebhookPresenceSource

SOURCE_CLASSES: dict[str, type[PresenceSource]] = {
    SOURCE_TYPE_ENTITY: EntityPresenceSource,
    SOURCE_TYPE_MQTT: MqttPresenceSource,
    SOURCE_TYPE_WEBHOOK: WebhookPresenceSource,
    SOURCE_TYPE_MANUAL: ManualPresenceSource,
}

__all__ = [
    "PresenceSource",
    "SourceConfig",
    "build_entity_source_configs",
    "build_source_configs",
    "create_source",
    "make_source_id",
    "serialize_entity_source",
]


def create_source(
    hass: HomeAssistant,
    config: SourceConfig,
    on_change: Callable[[], None],
) -> PresenceSource:
    """Build the source described by ``config``."""
    try:
        source_class = SOURCE_CLASSES[config.source_type]
    except KeyError:
        raise ValueError(
            f"Unknown presence source type {config.source_type!r}"
        ) from None
    return source_class(hass, config, on_change)


def make_source_id(entity_id: str, used: set[str]) -> str:
    """Derive a stable, unique source id from an entity id."""
    _, _, object_id = entity_id.partition(".")
    base = slugify(object_id) or "source"
    source_id = base
    suffix = 2
    while source_id in used:
        source_id = f"{base}_{suffix}"
        suffix += 1
    used.add(source_id)
    return source_id


def default_entity_name(hass: HomeAssistant, entity_id: str) -> str:
    """Return a friendly display name for ``entity_id``."""
    state = hass.states.get(entity_id)
    _, _, object_id = entity_id.partition(".")
    return (
        state.attributes.get(ATTR_FRIENDLY_NAME) if state else None
    ) or object_id.replace("_", " ").title()


def serialize_entity_source(
    entity_id: str,
    *,
    role: SourceRole = SourceRole.TRIGGER_AND_HOLD,
    weight: int | None = None,
    name: str | None = None,
    source_id: str | None = None,
    invert: bool = False,
    active_states: list[str] | None = None,
    numeric_threshold: float | None = None,
    numeric_direction: NumericDirection = NumericDirection.ABOVE,
    numeric_peak: float | None = None,
) -> dict[str, Any]:
    """Build a canonical dict representation of an entity source for storage."""
    resolved_role = SourceRole(role)
    resolved_weight = (
        DEFAULT_WEIGHT_BY_ROLE[resolved_role] if weight is None else int(weight)
    )
    entry: dict[str, Any] = {
        CONF_SOURCE_TYPE: SOURCE_TYPE_ENTITY,
        CONF_ENTITY_ID: entity_id,
        CONF_ROLE: str(resolved_role),
        CONF_WEIGHT: resolved_weight,
    }
    if source_id:
        entry[CONF_SOURCE_ID] = source_id
    if name:
        entry[CONF_NAME] = name
    if invert:
        entry[CONF_INVERT] = True
    if active_states:
        entry[CONF_ACTIVE_STATES] = list(active_states)
    if numeric_threshold is not None:
        entry[CONF_NUMERIC_THRESHOLD] = float(numeric_threshold)
        entry[CONF_NUMERIC_DIRECTION] = str(NumericDirection(numeric_direction))
        if numeric_peak is not None:
            entry[CONF_NUMERIC_PEAK] = float(numeric_peak)
    return entry


def build_entity_source_configs(
    hass: HomeAssistant, entity_ids: Iterable[str]
) -> list[SourceConfig]:
    """Build one default source config per entity id."""
    return build_source_configs(hass, entity_ids)


def build_source_configs(
    hass: HomeAssistant, raw_sources: Iterable[str | dict[str, Any]]
) -> list[SourceConfig]:
    """Normalise stored v1 (entity_id strings) and v2 (source dicts) entries."""
    configs: list[SourceConfig] = []
    used: set[str] = set()
    for raw in raw_sources:
        if isinstance(raw, str):
            entity_id = raw
            source_id = make_source_id(entity_id, used)
            configs.append(
                SourceConfig(
                    source_id=source_id,
                    source_type=SOURCE_TYPE_ENTITY,
                    name=default_entity_name(hass, entity_id),
                    role=SourceRole.TRIGGER_AND_HOLD,
                    weight=DEFAULT_WEIGHT_BY_ROLE[SourceRole.TRIGGER_AND_HOLD],
                    options={CONF_ENTITY_ID: entity_id},
                )
            )
            continue

        source_type = str(raw.get(CONF_SOURCE_TYPE, SOURCE_TYPE_ENTITY))
        entity_id = str(raw.get(CONF_ENTITY_ID, ""))
        raw_id = raw.get(CONF_SOURCE_ID)
        if isinstance(raw_id, str) and raw_id and raw_id not in used:
            source_id = raw_id
            used.add(source_id)
        else:
            source_id = make_source_id(entity_id or "source", used)

        role = SourceRole(raw.get(CONF_ROLE, SourceRole.TRIGGER_AND_HOLD))
        raw_weight = raw.get(CONF_WEIGHT)
        weight = int(raw_weight) if raw_weight is not None else None
        name = raw.get(CONF_NAME) or (
            default_entity_name(hass, entity_id) if entity_id else source_id.title()
        )

        options: dict[str, Any] = {}
        if entity_id:
            options[CONF_ENTITY_ID] = entity_id
        if raw.get(CONF_INVERT):
            options[CONF_INVERT] = True
        if raw.get(CONF_ACTIVE_STATES):
            options[CONF_ACTIVE_STATES] = list(raw[CONF_ACTIVE_STATES])
        if raw.get(CONF_NUMERIC_THRESHOLD) is not None:
            options[CONF_NUMERIC_THRESHOLD] = float(raw[CONF_NUMERIC_THRESHOLD])
            options[CONF_NUMERIC_DIRECTION] = str(
                NumericDirection(
                    raw.get(CONF_NUMERIC_DIRECTION, NumericDirection.ABOVE)
                )
            )
            if raw.get(CONF_NUMERIC_PEAK) is not None:
                options[CONF_NUMERIC_PEAK] = float(raw[CONF_NUMERIC_PEAK])

        configs.append(
            SourceConfig(
                source_id=source_id,
                source_type=source_type,
                name=str(name),
                role=role,
                weight=weight,
                options=options,
            )
        )
    return configs
