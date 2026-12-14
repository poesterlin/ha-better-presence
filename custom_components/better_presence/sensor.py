"""Sensors for Better Presence: confidence, lifecycle state and last seen."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    ATTR_CONFIDENCE_HOLD_THRESHOLD,
    ATTR_CONFIDENCE_TRIGGER_THRESHOLD,
    ATTR_CONTRIBUTIONS,
    ATTR_PRESENCE_STATE,
    PresencePhase,
)
from .entity import BetterPresenceEntity
from .manager import PresenceManager


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry[PresenceManager],
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Better Presence sensors."""
    manager = entry.runtime_data
    async_add_entities(
        [
            ConfidenceSensor(manager),
            PresenceStateSensor(manager),
            LastSeenSensor(manager),
        ]
    )


class ConfidenceSensor(BetterPresenceEntity, SensorEntity):
    """Combined presence confidence score (0-100%) across all active sources."""

    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 0
    _attr_translation_key = "confidence"
    _attr_icon = "mdi:gauge"

    def __init__(self, manager: PresenceManager) -> None:
        """Initialise the confidence sensor."""
        super().__init__(manager)
        self._attr_unique_id = f"{manager.entry.entry_id}_confidence"

    @property
    def native_value(self) -> int:
        """Return the current Noisy-OR confidence percentage."""
        return self.manager.confidence

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose per-source contributions and configured thresholds."""
        return {
            ATTR_CONTRIBUTIONS: self.manager.confidence_contributions,
            ATTR_PRESENCE_STATE: self.manager.phase.value,
            ATTR_CONFIDENCE_TRIGGER_THRESHOLD: self.manager.confidence_trigger_threshold,
            ATTR_CONFIDENCE_HOLD_THRESHOLD: self.manager.confidence_hold_threshold,
        }


class PresenceStateSensor(BetterPresenceEntity, SensorEntity):
    """Lifecycle phase of the presence state machine (absent/confirming/present/holding)."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "state"

    def __init__(self, manager: PresenceManager) -> None:
        """Initialise the presence state sensor."""
        super().__init__(manager)
        self._attr_unique_id = f"{manager.entry.entry_id}_state"
        self._attr_options = [phase.value for phase in PresencePhase]

    @property
    def native_value(self) -> str:
        """Return the current presence lifecycle phase."""
        return self.manager.phase.value


class LastSeenSensor(BetterPresenceEntity, SensorEntity):
    """Time presence was last observed, for automations and dashboards."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "last_seen"

    def __init__(self, manager: PresenceManager) -> None:
        """Initialise the last seen sensor."""
        super().__init__(manager)
        self._attr_unique_id = f"{manager.entry.entry_id}_last_seen"

    @property
    def native_value(self) -> datetime | None:
        """Return when presence was last observed."""
        return self.manager.last_active
