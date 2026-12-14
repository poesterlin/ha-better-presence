"""Tests for the entity source semantics, inversion and BLE/numeric scaling."""

from __future__ import annotations

import pytest
from homeassistant.const import (
    STATE_HOME,
    STATE_NOT_HOME,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import State

from custom_components.better_presence.const import NumericDirection
from custom_components.better_presence.sources.entity import (
    state_is_active,
    state_signal_strength,
)


@pytest.mark.parametrize(
    ("entity_id", "state", "expected"),
    [
        ("device_tracker.phone", STATE_HOME, True),
        ("device_tracker.phone", "garden", True),
        ("device_tracker.phone", STATE_NOT_HOME, False),
        ("device_tracker.phone", STATE_UNAVAILABLE, False),
        ("device_tracker.phone", STATE_UNKNOWN, False),
        ("person.philip", STATE_HOME, True),
        ("person.philip", "office", True),
        ("person.philip", STATE_NOT_HOME, False),
        ("binary_sensor.motion", STATE_ON, True),
        ("binary_sensor.motion", STATE_OFF, False),
        ("binary_sensor.motion", STATE_UNAVAILABLE, False),
        ("input_boolean.guest", STATE_ON, True),
        ("input_boolean.guest", STATE_OFF, False),
        ("switch.desk_lamp", STATE_ON, True),
        ("switch.desk_lamp", STATE_OFF, False),
        ("light.office", STATE_ON, True),
        ("light.office", STATE_OFF, False),
        ("media_player.living_room_tv", "playing", True),
        ("media_player.living_room_tv", "idle", False),
        ("media_player.living_room_tv", STATE_OFF, False),
        ("sensor.room_occupancy", "occupied", True),
        ("sensor.room_occupancy", "clear", False),
    ],
)
def test_state_is_active_by_domain(entity_id: str, state: str, expected: bool) -> None:
    """Each supported domain gets sensible presence semantics."""
    assert state_is_active(State(entity_id, state)) is expected


def test_missing_entity_is_inactive() -> None:
    """A source that does not exist cannot report presence."""
    assert state_is_active(None) is False
    assert state_signal_strength(None, invert=True) == 0.0


def test_explicit_active_states_win() -> None:
    """Area sensors (Bermuda/ESPresense) and custom states match verbatim."""
    state = State("sensor.phone_area", "Living Room")
    assert state_is_active(state, ["Living Room"]) is True
    assert state_is_active(State("sensor.phone_area", "Kitchen"), ["Living Room"]) is (
        False
    )
    # Unavailable is never presence, even when explicitly listed or inverted.
    assert (
        state_is_active(
            State("binary_sensor.door", STATE_UNAVAILABLE),
            ["open"],
            invert=True,
        )
        is False
    )


def test_invert_flips_boolean_and_custom_states() -> None:
    """Inverted sources flip active/inactive while keeping unavailable inactive."""
    assert state_is_active(State("binary_sensor.door", STATE_OFF), invert=True) is True
    assert state_is_active(State("binary_sensor.door", STATE_ON), invert=True) is False
    assert (
        state_is_active(State("binary_sensor.door", STATE_UNAVAILABLE), invert=True)
        is False
    )
    assert (
        state_is_active(State("binary_sensor.door", STATE_UNKNOWN), invert=True)
        is False
    )


def test_numeric_step_threshold_above_and_below() -> None:
    """Numeric sensors support step thresholds in both directions."""
    # mmWave target count >= 1
    assert (
        state_signal_strength(
            State("sensor.fp2_targets", "2"),
            numeric_threshold=1.0,
            numeric_direction=NumericDirection.ABOVE,
        )
        == 1.0
    )
    assert (
        state_signal_strength(
            State("sensor.fp2_targets", "0"),
            numeric_threshold=1.0,
            numeric_direction=NumericDirection.ABOVE,
        )
        == 0.0
    )
    # BLE distance <= 4.0 m
    assert (
        state_signal_strength(
            State("sensor.ble_distance", "3.2"),
            numeric_threshold=4.0,
            numeric_direction=NumericDirection.BELOW,
        )
        == 1.0
    )
    assert (
        state_signal_strength(
            State("sensor.ble_distance", "4.5"),
            numeric_threshold=4.0,
            numeric_direction=NumericDirection.BELOW,
        )
        == 0.0
    )


def test_numeric_smooth_ramp_for_ble_distance() -> None:
    """BLE distance smoothly scales signal strength from threshold to peak."""
    kwargs = {
        "numeric_threshold": 4.0,
        "numeric_direction": NumericDirection.BELOW,
        "numeric_peak": 1.0,
    }
    assert state_signal_strength(State("sensor.ble_dist", "0.5"), **kwargs) == 1.0
    assert state_signal_strength(State("sensor.ble_dist", "1.0"), **kwargs) == 1.0
    assert state_signal_strength(State("sensor.ble_dist", "2.5"), **kwargs) == (
        pytest.approx(0.5)
    )
    assert state_signal_strength(State("sensor.ble_dist", "4.0"), **kwargs) == 0.0
    assert state_signal_strength(State("sensor.ble_dist", "6.0"), **kwargs) == 0.0


def test_numeric_smooth_ramp_for_ble_rssi() -> None:
    """BLE RSSI smoothly scales signal strength upward from threshold to peak."""
    kwargs = {
        "numeric_threshold": -80.0,
        "numeric_direction": NumericDirection.ABOVE,
        "numeric_peak": -55.0,
    }
    assert state_signal_strength(State("sensor.ble_rssi", "-50"), **kwargs) == 1.0
    assert state_signal_strength(State("sensor.ble_rssi", "-67.5"), **kwargs) == (
        pytest.approx(0.5)
    )
    assert state_signal_strength(State("sensor.ble_rssi", "-80"), **kwargs) == 0.0
    assert state_signal_strength(State("sensor.ble_rssi", "-92"), **kwargs) == 0.0


@pytest.mark.parametrize("raw", ["not_a_number", "nan", "inf", "-inf"])
def test_numeric_invalid_values_return_zero(raw: str) -> None:
    """Non-finite or unparseable numeric states never count as presence."""
    assert (
        state_signal_strength(
            State("sensor.ble_dist", raw),
            numeric_threshold=4.0,
            numeric_direction=NumericDirection.BELOW,
        )
        == 0.0
    )
