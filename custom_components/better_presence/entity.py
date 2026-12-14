"""Shared entity base class for Better Presence."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity

from .const import DOMAIN, NAME, VERSION
from .manager import PresenceManager


class BetterPresenceEntity(Entity):
    """Base entity bound to one config entry and its manager."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, manager: PresenceManager) -> None:
        """Initialise the entity."""
        self.manager = manager
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, manager.entry.entry_id)},
            name=manager.entry.title or NAME,
            manufacturer=NAME,
            model="Presence fusion",
            entry_type=DeviceEntryType.SERVICE,
            sw_version=VERSION,
        )

    async def async_added_to_hass(self) -> None:
        """Subscribe to state pushes from the manager."""
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, self.manager.signal, self.async_write_ha_state
            )
        )
