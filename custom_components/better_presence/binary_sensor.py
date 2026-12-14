"""Binary sensors for Better Presence: the fused state and one per source."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    ATTR_ACTIVE_SOURCES,
    ATTR_CONFIDENCE,
    ATTR_CONFIDENCE_CONTRIBUTION,
    ATTR_CONFIDENCE_HOLD_THRESHOLD,
    ATTR_CONFIDENCE_TRIGGER_THRESHOLD,
    ATTR_HOLD_EXPIRES_AT,
    ATTR_HOLD_SOURCES,
    ATTR_HOLD_TIME,
    ATTR_LAST_ACTIVE,
    ATTR_ON_DELAY,
    ATTR_PRESENCE_STATE,
    ATTR_SIGNAL_STRENGTH,
    ATTR_SOURCE_COUNT,
    ATTR_SOURCE_ENTITY,
    ATTR_SOURCE_ROLE,
    ATTR_SOURCE_STATE,
    ATTR_SOURCE_TYPE,
    ATTR_SOURCE_WEIGHT,
    ATTR_TRIGGER_SOURCES,
    ATTR_TRIGGERED_BY,
    CONF_ENTITY_ID,
)
from .entity import BetterPresenceEntity
from .manager import PresenceManager
from .sources import PresenceSource


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry[PresenceManager],
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the presence and per-source binary sensors."""
    manager = entry.runtime_data
    entities: list[BinarySensorEntity] = [PresenceBinarySensor(manager)]
    entities.extend(SourceBinarySensor(manager, source) for source in manager.sources)
    async_add_entities(entities)


class PresenceBinarySensor(BetterPresenceEntity, BinarySensorEntity):
    """The fused presence state.

    The entity is unnamed in the platform, so it takes the config entry title
    as its name: an entry called "Living Room" produces
    ``binary_sensor.living_room``.
    """

    _attr_device_class = BinarySensorDeviceClass.PRESENCE

    def __init__(self, manager: PresenceManager) -> None:
        """Initialise the fused presence sensor."""
        super().__init__(manager)
        self._attr_name = None
        self._attr_unique_id = f"{manager.entry.entry_id}_presence"

    @property
    def is_on(self) -> bool:
        """Return the fused presence state."""
        return self.manager.is_present

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose the inputs, roles, confidence and timings of the fusion."""
        active = self.manager.active_sources
        return {
            ATTR_PRESENCE_STATE: self.manager.phase.value,
            ATTR_CONFIDENCE: self.manager.confidence,
            ATTR_ACTIVE_SOURCES: [source.name for source in active],
            ATTR_TRIGGER_SOURCES: [
                source.name for source in self.manager.active_trigger_sources
            ],
            ATTR_HOLD_SOURCES: [
                source.name for source in self.manager.active_hold_sources
            ],
            ATTR_TRIGGERED_BY: self.manager.triggered_by,
            ATTR_SOURCE_COUNT: len(active),
            ATTR_LAST_ACTIVE: (
                self.manager.last_active.isoformat()
                if self.manager.last_active
                else None
            ),
            ATTR_ON_DELAY: self.manager.on_delay,
            ATTR_HOLD_TIME: self.manager.hold_time,
            ATTR_HOLD_EXPIRES_AT: (
                self.manager.hold_expires_at.isoformat()
                if self.manager.hold_expires_at
                else None
            ),
            ATTR_CONFIDENCE_TRIGGER_THRESHOLD: self.manager.confidence_trigger_threshold,
            ATTR_CONFIDENCE_HOLD_THRESHOLD: self.manager.confidence_hold_threshold,
        }


class SourceBinarySensor(BetterPresenceEntity, BinarySensorEntity):
    """Raw state and fusion metadata of one presence source."""

    _attr_device_class = BinarySensorDeviceClass.PRESENCE
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "source"

    def __init__(self, manager: PresenceManager, source: PresenceSource) -> None:
        """Initialise a per-source diagnostic sensor."""
        super().__init__(manager)
        self.source = source
        self._attr_unique_id = f"{manager.entry.entry_id}_source_{source.source_id}"
        self._attr_translation_placeholders = {"name": source.name}

    @property
    def is_on(self) -> bool:
        """Return whether this source currently reports presence."""
        return self.source.is_active

    @property
    def available(self) -> bool:
        """Return whether the source is usable right now."""
        return self.source.available

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose where the source gets its state from and its role/weight."""
        state = self.source.diagnostics()
        return {
            ATTR_SOURCE_TYPE: self.source.source_type,
            ATTR_SOURCE_ROLE: self.source.role.value,
            ATTR_SOURCE_WEIGHT: self.source.weight,
            ATTR_SIGNAL_STRENGTH: round(self.source.signal_strength, 2),
            ATTR_CONFIDENCE_CONTRIBUTION: round(
                self.source.confidence_contribution * 100
            ),
            ATTR_SOURCE_ENTITY: self.source.config.options.get(CONF_ENTITY_ID),
            ATTR_SOURCE_STATE: state.get("state"),
            ATTR_LAST_ACTIVE: (
                self.source.last_active.isoformat() if self.source.last_active else None
            ),
        }
