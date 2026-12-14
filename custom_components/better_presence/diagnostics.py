"""Diagnostics support for Better Presence."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import (
    CONF_CONFIDENCE_HOLD_THRESHOLD,
    CONF_CONFIDENCE_TRIGGER_THRESHOLD,
    CONF_HOLD_TIME,
    CONF_ON_DELAY,
    CONF_SOURCES,
)
from .manager import PresenceManager


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry[PresenceManager]
) -> dict[str, Any]:
    """Return config and runtime data for troubleshooting."""
    manager = entry.runtime_data
    return {
        "config": {
            "sources": list(entry.data.get(CONF_SOURCES, [])),
            "on_delay": entry.data.get(CONF_ON_DELAY),
            "hold_time": entry.data.get(CONF_HOLD_TIME),
            "confidence_trigger_threshold": entry.data.get(
                CONF_CONFIDENCE_TRIGGER_THRESHOLD
            ),
            "confidence_hold_threshold": entry.data.get(CONF_CONFIDENCE_HOLD_THRESHOLD),
        },
        "options": dict(entry.options),
        "runtime": manager.diagnostics(),
    }
