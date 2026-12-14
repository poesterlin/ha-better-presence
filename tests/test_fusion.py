"""Tests for fused presence logic, source roles, confidence and timings."""

from __future__ import annotations

from datetime import timedelta

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import (
    STATE_HOME,
    STATE_NOT_HOME,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
)
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.better_presence.const import (
    NumericDirection,
    PresencePhase,
    SourceRole,
)
from custom_components.better_presence.sources import serialize_entity_source

PRESENCE = "binary_sensor.better_presence"
CONFIDENCE = "sensor.better_presence_confidence"
STATE_SENSOR = "sensor.better_presence_state"


async def _advance(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, seconds: int
) -> None:
    """Move the clock forward and fire due timers."""
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


def _presence(hass: HomeAssistant) -> str:
    """Return the fused presence state."""
    return hass.states.get(PRESENCE).state


def _confidence(hass: HomeAssistant) -> int:
    """Return the fused confidence integer value."""
    return int(hass.states.get(CONFIDENCE).state)


def _phase(hass: HomeAssistant) -> str:
    """Return the lifecycle phase state."""
    return hass.states.get(STATE_SENSOR).state


async def test_follows_source_with_hold_time(
    hass: HomeAssistant, setup_presence, freezer: FrozenDateTimeFactory
) -> None:
    """Presence turns on with the first source and off after the hold time."""
    hass.states.async_set("binary_sensor.motion", STATE_OFF)
    await setup_presence(["binary_sensor.motion"], hold_time=60)
    assert _presence(hass) == STATE_OFF
    assert _phase(hass) == PresencePhase.ABSENT

    hass.states.async_set("binary_sensor.motion", STATE_ON)
    await hass.async_block_till_done()
    assert _presence(hass) == STATE_ON
    assert _phase(hass) == PresencePhase.PRESENT

    hass.states.async_set("binary_sensor.motion", STATE_OFF)
    await hass.async_block_till_done()
    assert _presence(hass) == STATE_ON
    assert _phase(hass) == PresencePhase.HOLDING
    assert hass.states.get(PRESENCE).attributes["hold_expires_at"] is not None

    await _advance(hass, freezer, 30)
    assert _presence(hass) == STATE_ON

    await _advance(hass, freezer, 31)
    assert _presence(hass) == STATE_OFF
    assert _phase(hass) == PresencePhase.ABSENT
    assert hass.states.get(PRESENCE).attributes["hold_expires_at"] is None


async def test_zero_hold_time_turns_off_immediately(
    hass: HomeAssistant, setup_presence
) -> None:
    """A hold time of zero is a plain OR over trigger_and_hold sources."""
    hass.states.async_set("binary_sensor.motion", STATE_ON)
    await setup_presence(["binary_sensor.motion"], hold_time=0)
    assert _presence(hass) == STATE_ON

    hass.states.async_set("binary_sensor.motion", STATE_OFF)
    await hass.async_block_till_done()
    assert _presence(hass) == STATE_OFF


async def test_any_active_source_keeps_presence_on(
    hass: HomeAssistant, setup_presence, freezer: FrozenDateTimeFactory
) -> None:
    """The last sustaining source that goes inactive starts the hold timer."""
    hass.states.async_set("device_tracker.phone", STATE_HOME)
    hass.states.async_set("binary_sensor.motion", STATE_ON)
    await setup_presence(["device_tracker.phone", "binary_sensor.motion"], hold_time=60)
    assert _presence(hass) == STATE_ON

    hass.states.async_set("device_tracker.phone", STATE_NOT_HOME)
    await hass.async_block_till_done()
    assert _presence(hass) == STATE_ON

    hass.states.async_set("binary_sensor.motion", STATE_OFF)
    await hass.async_block_till_done()
    assert _presence(hass) == STATE_ON

    await _advance(hass, freezer, 61)
    assert _presence(hass) == STATE_OFF


async def test_on_delay_waits_for_stable_source(
    hass: HomeAssistant, setup_presence, freezer: FrozenDateTimeFactory
) -> None:
    """Presence turns on only after a trigger stayed active for on_delay."""
    hass.states.async_set("binary_sensor.motion", STATE_OFF)
    await setup_presence(["binary_sensor.motion"], on_delay=30, hold_time=0)
    hass.states.async_set("binary_sensor.motion", STATE_ON)
    await hass.async_block_till_done()
    assert _presence(hass) == STATE_OFF
    assert _phase(hass) == PresencePhase.PENDING_ON

    await _advance(hass, freezer, 29)
    assert _presence(hass) == STATE_OFF

    await _advance(hass, freezer, 2)
    assert _presence(hass) == STATE_ON
    assert _phase(hass) == PresencePhase.PRESENT


async def test_on_delay_is_cancelled_when_source_clears(
    hass: HomeAssistant, setup_presence, freezer: FrozenDateTimeFactory
) -> None:
    """A short activation never turns presence on."""
    hass.states.async_set("binary_sensor.motion", STATE_OFF)
    await setup_presence(["binary_sensor.motion"], on_delay=30, hold_time=0)

    hass.states.async_set("binary_sensor.motion", STATE_ON)
    await hass.async_block_till_done()
    await _advance(hass, freezer, 10)
    hass.states.async_set("binary_sensor.motion", STATE_OFF)
    await hass.async_block_till_done()
    assert _phase(hass) == PresencePhase.ABSENT
    await _advance(hass, freezer, 60)

    assert _presence(hass) == STATE_OFF


async def test_unavailable_source_does_not_hold_presence(
    hass: HomeAssistant, setup_presence, freezer: FrozenDateTimeFactory
) -> None:
    """A source that drops off the network counts as inactive."""
    hass.states.async_set("device_tracker.phone", STATE_HOME)
    await setup_presence(["device_tracker.phone"], hold_time=30)
    assert _presence(hass) == STATE_ON

    hass.states.async_set("device_tracker.phone", STATE_UNAVAILABLE)
    await hass.async_block_till_done()
    assert _presence(hass) == STATE_ON

    await _advance(hass, freezer, 31)
    assert _presence(hass) == STATE_OFF


async def test_ir_trigger_and_mmwave_hold_lifecycle(
    hass: HomeAssistant, setup_presence, freezer: FrozenDateTimeFactory
) -> None:
    """IR triggers fast, mmWave keeps stationary presence on without false triggers."""
    hass.states.async_set("binary_sensor.ir", STATE_OFF)
    hass.states.async_set("binary_sensor.mmwave", STATE_OFF)
    await setup_presence(
        [
            serialize_entity_source(
                "binary_sensor.ir",
                role=SourceRole.TRIGGER_AND_HOLD,
                weight=80,
                name="IR Motion",
            ),
            serialize_entity_source(
                "binary_sensor.mmwave",
                role=SourceRole.HOLD,
                weight=60,
                name="mmWave Radar",
            ),
        ],
        hold_time=60,
    )
    assert _presence(hass) == STATE_OFF
    assert _confidence(hass) == 0

    # Ceiling fan triggers mmWave while room is empty -> must NOT trigger presence.
    hass.states.async_set("binary_sensor.mmwave", STATE_ON)
    await hass.async_block_till_done()
    assert _presence(hass) == STATE_OFF
    assert _phase(hass) == PresencePhase.ABSENT
    assert _confidence(hass) == 60
    assert hass.states.get(PRESENCE).attributes["last_active"] is None

    hass.states.async_set("binary_sensor.mmwave", STATE_OFF)
    await hass.async_block_till_done()
    assert _confidence(hass) == 0

    # Person enters -> IR triggers immediately.
    hass.states.async_set("binary_sensor.ir", STATE_ON)
    await hass.async_block_till_done()
    assert _presence(hass) == STATE_ON
    assert _phase(hass) == PresencePhase.PRESENT
    assert _confidence(hass) == 80
    assert hass.states.get(PRESENCE).attributes["triggered_by"] == "IR Motion"

    # mmWave locks on -> Noisy-OR confidence rises to 1 - 0.2 * 0.4 = 92%.
    hass.states.async_set("binary_sensor.mmwave", STATE_ON)
    await hass.async_block_till_done()
    assert _confidence(hass) == 92

    # Person sits still -> IR clears, mmWave holds presence indefinitely.
    hass.states.async_set("binary_sensor.ir", STATE_OFF)
    await hass.async_block_till_done()
    assert _presence(hass) == STATE_ON
    assert _phase(hass) == PresencePhase.PRESENT
    assert _confidence(hass) == 60

    # Even hours later, mmWave keeps presence on.
    await _advance(hass, freezer, 3600)
    assert _presence(hass) == STATE_ON
    assert _phase(hass) == PresencePhase.PRESENT

    # Person leaves -> mmWave clears -> hold timer starts.
    hass.states.async_set("binary_sensor.mmwave", STATE_OFF)
    await hass.async_block_till_done()
    assert _presence(hass) == STATE_ON
    assert _phase(hass) == PresencePhase.HOLDING
    assert _confidence(hass) == 0

    await _advance(hass, freezer, 61)
    assert _presence(hass) == STATE_OFF
    assert _phase(hass) == PresencePhase.ABSENT
    assert hass.states.get(PRESENCE).attributes["triggered_by"] is None


async def test_fast_ir_pulse_hands_off_to_slow_mmwave_during_hold(
    hass: HomeAssistant, setup_presence, freezer: FrozenDateTimeFactory
) -> None:
    """If IR clears before mmWave locks on, hold_time bridges the handoff."""
    hass.states.async_set("binary_sensor.ir", STATE_OFF)
    hass.states.async_set("binary_sensor.mmwave", STATE_OFF)
    await setup_presence(
        [
            serialize_entity_source(
                "binary_sensor.ir", role=SourceRole.TRIGGER_AND_HOLD, weight=80
            ),
            serialize_entity_source(
                "binary_sensor.mmwave", role=SourceRole.HOLD, weight=60
            ),
        ],
        hold_time=30,
    )

    hass.states.async_set("binary_sensor.ir", STATE_ON)
    await hass.async_block_till_done()
    assert _presence(hass) == STATE_ON

    # IR clears immediately before mmWave detects the person.
    hass.states.async_set("binary_sensor.ir", STATE_OFF)
    await hass.async_block_till_done()
    assert _phase(hass) == PresencePhase.HOLDING

    # 3 seconds later mmWave locks on -> cancels hold timer and sustains presence.
    await _advance(hass, freezer, 3)
    hass.states.async_set("binary_sensor.mmwave", STATE_ON)
    await hass.async_block_till_done()
    assert _phase(hass) == PresencePhase.PRESENT

    await _advance(hass, freezer, 120)
    assert _presence(hass) == STATE_ON


async def test_trigger_only_door_does_not_hold_forever(
    hass: HomeAssistant, setup_presence, freezer: FrozenDateTimeFactory
) -> None:
    """A trigger-only source fires on rising edge and does not hold if left open."""
    hass.states.async_set("binary_sensor.door", STATE_OFF)
    hass.states.async_set("binary_sensor.mmwave", STATE_OFF)
    await setup_presence(
        [
            serialize_entity_source(
                "binary_sensor.door", role=SourceRole.TRIGGER, weight=75, name="Door"
            ),
            serialize_entity_source(
                "binary_sensor.mmwave", role=SourceRole.HOLD, weight=60, name="mmWave"
            ),
        ],
        hold_time=30,
    )

    # Door opens and stays open, nobody enters (mmWave stays off).
    hass.states.async_set("binary_sensor.door", STATE_ON)
    await hass.async_block_till_done()
    assert _presence(hass) == STATE_ON
    assert _phase(hass) == PresencePhase.HOLDING
    assert hass.states.get(PRESENCE).attributes["triggered_by"] == "Door"

    # After hold_time, presence clears even though the door is still open.
    await _advance(hass, freezer, 31)
    assert _presence(hass) == STATE_OFF
    assert _phase(hass) == PresencePhase.ABSENT

    # An unrelated change does not re-trigger while the door remains open.
    hass.states.async_set("binary_sensor.mmwave", STATE_ON)
    await hass.async_block_till_done()
    assert _presence(hass) == STATE_OFF

    # Closing and opening the door again creates a fresh rising edge.
    hass.states.async_set("binary_sensor.mmwave", STATE_OFF)
    hass.states.async_set("binary_sensor.door", STATE_OFF)
    await hass.async_block_till_done()
    hass.states.async_set("binary_sensor.door", STATE_ON)
    await hass.async_block_till_done()
    assert _presence(hass) == STATE_ON


async def test_trigger_only_already_open_on_startup_stays_absent(
    hass: HomeAssistant, setup_presence
) -> None:
    """A trigger-only door already open on restart does not falsely trigger."""
    hass.states.async_set("binary_sensor.door", STATE_ON)
    await setup_presence(
        [serialize_entity_source("binary_sensor.door", role=SourceRole.TRIGGER)],
        hold_time=30,
    )
    assert _presence(hass) == STATE_OFF


async def test_ble_confidence_scaling_and_hysteresis_thresholds(
    hass: HomeAssistant, setup_presence, freezer: FrozenDateTimeFactory
) -> None:
    """BLE distance contributes continuous confidence and triggers with mmWave."""
    hass.states.async_set("binary_sensor.mmwave", STATE_OFF)
    hass.states.async_set("sensor.ble_distance", "6.0")
    await setup_presence(
        [
            serialize_entity_source(
                "binary_sensor.mmwave",
                role=SourceRole.HOLD,
                weight=60,
                name="mmWave",
            ),
            serialize_entity_source(
                "sensor.ble_distance",
                role=SourceRole.CONFIDENCE_ONLY,
                weight=50,
                name="BLE Phone",
                numeric_threshold=4.0,
                numeric_direction=NumericDirection.BELOW,
                numeric_peak=1.0,
            ),
        ],
        hold_time=30,
        confidence_trigger_threshold=75,
        confidence_hold_threshold=40,
    )
    assert _presence(hass) == STATE_OFF
    assert _confidence(hass) == 0

    # mmWave alone (60% < 75%) does not trigger.
    hass.states.async_set("binary_sensor.mmwave", STATE_ON)
    await hass.async_block_till_done()
    assert _presence(hass) == STATE_OFF
    assert _confidence(hass) == 60

    # BLE phone walks closer: 2.5m -> strength 0.5 -> 25% contribution.
    # Combined Noisy-OR: 1 - (0.4 * 0.75) = 70% < 75% -> still not triggered.
    hass.states.async_set("sensor.ble_distance", "2.5")
    await hass.async_block_till_done()
    assert _confidence(hass) == 70
    assert _presence(hass) == STATE_OFF

    # BLE phone enters room: 1.0m -> strength 1.0 -> 50% contribution.
    # Combined Noisy-OR: 1 - (0.4 * 0.5) = 80% >= 75% -> triggers presence!
    hass.states.async_set("sensor.ble_distance", "1.0")
    await hass.async_block_till_done()
    assert _confidence(hass) == 80
    assert _presence(hass) == STATE_ON
    assert hass.states.get(PRESENCE).attributes["triggered_by"] == "confidence"

    # mmWave drops out, but BLE is still 50% (>= 40% hold threshold) -> stays on!
    hass.states.async_set("binary_sensor.mmwave", STATE_OFF)
    await hass.async_block_till_done()
    assert _confidence(hass) == 50
    assert _presence(hass) == STATE_ON
    assert _phase(hass) == PresencePhase.PRESENT

    # BLE walks further away: 2.5m -> 25% (< 40% hold threshold) -> starts hold timer.
    hass.states.async_set("sensor.ble_distance", "2.5")
    await hass.async_block_till_done()
    assert _confidence(hass) == 25
    assert _phase(hass) == PresencePhase.HOLDING

    await _advance(hass, freezer, 31)
    assert _presence(hass) == STATE_OFF


async def test_clear_resets_stuck_hold_sensor_without_retriggering(
    hass: HomeAssistant, setup_presence
) -> None:
    """Clearing presence forces absent even if a hold-only sensor is stuck on."""
    hass.states.async_set("binary_sensor.ir", STATE_ON)
    hass.states.async_set("binary_sensor.mmwave", STATE_ON)
    entry = await setup_presence(
        [
            serialize_entity_source(
                "binary_sensor.ir", role=SourceRole.TRIGGER_AND_HOLD
            ),
            serialize_entity_source("binary_sensor.mmwave", role=SourceRole.HOLD),
        ],
        hold_time=60,
    )
    assert _presence(hass) == STATE_ON

    hass.states.async_set("binary_sensor.ir", STATE_OFF)
    await hass.async_block_till_done()
    assert _presence(hass) == STATE_ON

    entry.runtime_data.async_clear()
    await hass.async_block_till_done()
    assert _presence(hass) == STATE_OFF
    assert _phase(hass) == PresencePhase.ABSENT


async def test_attributes_describe_the_fusion(
    hass: HomeAssistant, setup_presence
) -> None:
    """The main sensor exposes the inputs, roles, confidence and timings."""
    hass.states.async_set("binary_sensor.motion", STATE_ON)
    hass.states.async_set("device_tracker.phone", STATE_NOT_HOME)
    await setup_presence(
        ["binary_sensor.motion", "device_tracker.phone"], on_delay=5, hold_time=90
    )

    state = hass.states.get(PRESENCE)
    assert state.attributes["presence_state"] == PresencePhase.PRESENT
    assert state.attributes["confidence"] == 80
    assert state.attributes["active_sources"] == ["Motion"]
    assert state.attributes["trigger_sources"] == ["Motion"]
    assert state.attributes["hold_sources"] == ["Motion"]
    assert state.attributes["triggered_by"] == "Motion"
    assert state.attributes["source_count"] == 1
    assert state.attributes["on_delay"] == 5
    assert state.attributes["hold_time"] == 90
    assert state.attributes["last_active"] is not None


async def test_v1_entry_migrates_to_v2(hass: HomeAssistant, setup_presence) -> None:
    """A v1 config entry with string source list migrates transparently to v2."""
    hass.states.async_set("binary_sensor.motion", STATE_ON)
    entry = await setup_presence(["binary_sensor.motion"], version=1)

    assert entry.version == 2
    assert isinstance(entry.data["sources"][0], dict)
    assert entry.data["sources"][0]["entity_id"] == "binary_sensor.motion"
    assert entry.data["sources"][0]["role"] == SourceRole.TRIGGER_AND_HOLD
    assert _presence(hass) == STATE_ON


async def test_reload_restores_state_from_sources(
    hass: HomeAssistant, setup_presence
) -> None:
    """A reload adopts whatever qualifying sources report right now."""
    hass.states.async_set("binary_sensor.motion", STATE_ON)
    entry = await setup_presence(["binary_sensor.motion"], hold_time=60)
    assert _presence(hass) == STATE_ON

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()

    assert _presence(hass) == STATE_ON


async def test_unload_stops_listening(hass: HomeAssistant, setup_presence) -> None:
    """Unloading removes the entities and the state listeners."""
    hass.states.async_set("binary_sensor.motion", STATE_OFF)
    entry = await setup_presence(["binary_sensor.motion"])
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    state = hass.states.get(PRESENCE)
    assert state is None or state.state == STATE_UNAVAILABLE

    hass.states.async_set("binary_sensor.motion", STATE_ON)
    await hass.async_block_till_done()
    state = hass.states.get(PRESENCE)
    assert state is None or state.state == STATE_UNAVAILABLE


async def test_unknown_source_type_is_rejected(hass: HomeAssistant) -> None:
    """The factory fails loudly for a type that is not registered."""
    from custom_components.better_presence.sources import create_source
    from custom_components.better_presence.sources.base import SourceConfig

    with pytest.raises(ValueError, match="Unknown presence source type"):
        create_source(
            hass,
            SourceConfig(source_id="x", source_type="nope", name="Nope"),
            lambda: None,
        )
