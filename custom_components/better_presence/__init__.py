"""Set up the Better Presence integration."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import (
    CONF_CONFIDENCE_HOLD_THRESHOLD,
    CONF_CONFIDENCE_TRIGGER_THRESHOLD,
    CONF_HOLD_TIME,
    CONF_ON_DELAY,
    CONF_SOURCES,
    DEFAULT_CONFIDENCE_HOLD_THRESHOLD,
    DEFAULT_CONFIDENCE_TRIGGER_THRESHOLD,
    DEFAULT_HOLD_TIME,
    DEFAULT_ON_DELAY,
)
from .manager import PresenceManager
from .sources import build_source_configs, make_source_id, serialize_entity_source

PLATFORMS: list[Platform] = [Platform.BINARY_SENSOR, Platform.SENSOR]

BetterPresenceConfigEntry = ConfigEntry[PresenceManager]


def _migrate_source_list(raw_sources: list[Any]) -> list[dict[str, Any]]:
    """Upgrade v1 entity_id string lists into v2 structured source dicts."""
    migrated: list[dict[str, Any]] = []
    used: set[str] = set()
    for item in raw_sources:
        if isinstance(item, str):
            source_id = make_source_id(item, used)
            migrated.append(serialize_entity_source(item, source_id=source_id))
        elif isinstance(item, dict):
            migrated.append(dict(item))
    return migrated


async def async_migrate_entry(
    hass: HomeAssistant, entry: BetterPresenceConfigEntry
) -> bool:
    """Migrate config entries from older schema versions."""
    if entry.version == 1:
        new_data = dict(entry.data)
        if CONF_SOURCES in new_data:
            new_data[CONF_SOURCES] = _migrate_source_list(
                list(new_data.get(CONF_SOURCES, []))
            )
        new_data.setdefault(
            CONF_CONFIDENCE_TRIGGER_THRESHOLD, DEFAULT_CONFIDENCE_TRIGGER_THRESHOLD
        )
        new_data.setdefault(
            CONF_CONFIDENCE_HOLD_THRESHOLD, DEFAULT_CONFIDENCE_HOLD_THRESHOLD
        )

        new_options = dict(entry.options)
        if CONF_SOURCES in new_options:
            new_options[CONF_SOURCES] = _migrate_source_list(
                list(new_options.get(CONF_SOURCES, []))
            )

        hass.config_entries.async_update_entry(
            entry,
            data=new_data,
            options=new_options,
            version=2,
        )
    return True


def _async_cleanup_stale_source_entities(
    hass: HomeAssistant,
    entry: BetterPresenceConfigEntry,
    manager: PresenceManager,
) -> None:
    """Remove diagnostic entities for sources that were deleted."""
    ent_reg = er.async_get(hass)
    prefix = f"{entry.entry_id}_source_"
    valid_unique_ids = {f"{prefix}{source.source_id}" for source in manager.sources}
    for entity_entry in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
        if (
            entity_entry.unique_id.startswith(prefix)
            and entity_entry.unique_id not in valid_unique_ids
        ):
            ent_reg.async_remove(entity_entry.entity_id)


async def async_setup_entry(
    hass: HomeAssistant, entry: BetterPresenceConfigEntry
) -> bool:
    """Set up Better Presence from a config entry."""
    config = {**entry.data, **entry.options}
    manager = PresenceManager(
        hass,
        entry,
        build_source_configs(hass, config.get(CONF_SOURCES, [])),
        int(config.get(CONF_ON_DELAY, DEFAULT_ON_DELAY)),
        int(config.get(CONF_HOLD_TIME, DEFAULT_HOLD_TIME)),
        confidence_trigger_threshold=int(
            config.get(
                CONF_CONFIDENCE_TRIGGER_THRESHOLD,
                DEFAULT_CONFIDENCE_TRIGGER_THRESHOLD,
            )
        ),
        confidence_hold_threshold=int(
            config.get(
                CONF_CONFIDENCE_HOLD_THRESHOLD,
                DEFAULT_CONFIDENCE_HOLD_THRESHOLD,
            )
        ),
    )
    entry.runtime_data = manager
    _async_cleanup_stale_source_entities(hass, entry, manager)
    await manager.async_start()
    entry.async_on_unload(manager.async_shutdown)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: BetterPresenceConfigEntry
) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_update_listener(
    hass: HomeAssistant, entry: BetterPresenceConfigEntry
) -> None:
    """Reload the entry when its options change."""
    await hass.config_entries.async_reload(entry.entry_id)
