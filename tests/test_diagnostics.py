"""Tests for the diagnostics platform."""

from __future__ import annotations

from homeassistant.const import STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant

from custom_components.better_presence.const import PresencePhase, SourceRole
from custom_components.better_presence.diagnostics import (
    async_get_config_entry_diagnostics,
)
from custom_components.better_presence.sources import serialize_entity_source


async def test_diagnostics_contains_config_and_runtime(
    hass: HomeAssistant, setup_presence
) -> None:
    """Diagnostics show config, confidence, phase and every source."""
    hass.states.async_set("binary_sensor.motion", STATE_ON)
    hass.states.async_set("device_tracker.phone", STATE_UNAVAILABLE)
    entry = await setup_presence(
        [
            serialize_entity_source(
                "binary_sensor.motion",
                role=SourceRole.TRIGGER_AND_HOLD,
                weight=80,
            ),
            serialize_entity_source(
                "device_tracker.phone",
                role=SourceRole.HOLD,
                weight=60,
            ),
        ],
        hold_time=30,
        confidence_trigger_threshold=75,
        confidence_hold_threshold=40,
    )

    diagnostics = await async_get_config_entry_diagnostics(hass, entry)

    assert len(diagnostics["config"]["sources"]) == 2
    assert diagnostics["config"]["confidence_trigger_threshold"] == 75
    assert diagnostics["config"]["confidence_hold_threshold"] == 40
    runtime = diagnostics["runtime"]
    assert runtime["present"] is True
    assert runtime["phase"] == PresencePhase.PRESENT
    assert runtime["confidence"] == 80
    assert runtime["contributions"] == {"Motion": 80}
    assert runtime["hold_time"] == 30
    sources = {source["name"]: source for source in runtime["sources"]}
    assert sources["Motion"]["active"] is True
    assert sources["Motion"]["role"] == SourceRole.TRIGGER_AND_HOLD
    assert sources["Motion"]["weight"] == 80
    assert sources["Motion"]["entity_id"] == "binary_sensor.motion"
    assert sources["Phone"]["active"] is False
    assert sources["Phone"]["available"] is False
    assert sources["Phone"]["role"] == SourceRole.HOLD
