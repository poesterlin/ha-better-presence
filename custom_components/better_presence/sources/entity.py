"""Presence source backed by a Home Assistant entity."""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

from homeassistant.const import (
    STATE_HOME,
    STATE_NOT_HOME,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, State, callback
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.util import dt as dt_util

from ..const import (
    CONF_ACTIVE_STATES,
    CONF_ENTITY_ID,
    CONF_INVERT,
    CONF_NUMERIC_DIRECTION,
    CONF_NUMERIC_PEAK,
    CONF_NUMERIC_THRESHOLD,
    NumericDirection,
)
from .base import PresenceSource, SourceConfig

# Device trackers and people use the zone name as state, so anything that is
# not "not_home" counts as present. Custom zones ("garden", "gym") are presence
# too.
_ZONE_DOMAINS = ("device_tracker", "person")
_BOOLEAN_DOMAINS = ("binary_sensor", "input_boolean", "switch", "light")
_MEDIA_ACTIVE_STATES = ("playing", STATE_ON)
_SENSOR_ACTIVE_STATES = (STATE_ON, STATE_HOME, "detected", "occupied", "true")


def state_signal_strength(
    state: State | None,
    active_states: list[str] | None = None,
    *,
    invert: bool = False,
    numeric_threshold: float | None = None,
    numeric_direction: NumericDirection = NumericDirection.ABOVE,
    numeric_peak: float | None = None,
) -> float:
    """Return a normalised presence signal strength in [0.0, 1.0].

    Unavailable and unknown entities always return 0.0, even when ``invert`` is
    enabled. Explicit ``active_states`` take precedence, followed by numeric
    threshold/ramp evaluation (for BLE distance, RSSI or target counters), and
    finally domain-specific defaults.
    """
    if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
        return 0.0

    if active_states:
        matched = state.state in active_states
        if invert:
            matched = not matched
        return 1.0 if matched else 0.0

    if numeric_threshold is not None:
        try:
            value = float(state.state)
        except ValueError, TypeError:
            return 0.0
        if math.isnan(value) or math.isinf(value):
            return 0.0

        if numeric_direction is NumericDirection.BELOW:
            if numeric_peak is not None and numeric_peak < numeric_threshold:
                if value <= numeric_peak:
                    strength = 1.0
                elif value >= numeric_threshold:
                    strength = 0.0
                else:
                    strength = (numeric_threshold - value) / (
                        numeric_threshold - numeric_peak
                    )
            else:
                strength = 1.0 if value <= numeric_threshold else 0.0
        else:
            if numeric_peak is not None and numeric_peak > numeric_threshold:
                if value >= numeric_peak:
                    strength = 1.0
                elif value <= numeric_threshold:
                    strength = 0.0
                else:
                    strength = (value - numeric_threshold) / (
                        numeric_peak - numeric_threshold
                    )
            else:
                strength = 1.0 if value >= numeric_threshold else 0.0

        if invert:
            strength = 1.0 - strength
        return max(0.0, min(1.0, strength))

    domain = state.entity_id.split(".", 1)[0]
    if domain in _ZONE_DOMAINS:
        active = state.state != STATE_NOT_HOME
    elif domain in _BOOLEAN_DOMAINS:
        active = state.state == STATE_ON
    elif domain == "media_player":
        active = state.state in _MEDIA_ACTIVE_STATES
    elif domain == "sensor":
        active = state.state.lower() in _SENSOR_ACTIVE_STATES
    else:
        active = state.state in (STATE_ON, STATE_HOME)

    if invert:
        active = not active
    return 1.0 if active else 0.0


def state_is_active(
    state: State | None,
    active_states: list[str] | None = None,
    *,
    invert: bool = False,
    numeric_threshold: float | None = None,
    numeric_direction: NumericDirection = NumericDirection.ABOVE,
    numeric_peak: float | None = None,
) -> bool:
    """Return whether an entity state counts as presence."""
    return (
        state_signal_strength(
            state,
            active_states,
            invert=invert,
            numeric_threshold=numeric_threshold,
            numeric_direction=numeric_direction,
            numeric_peak=numeric_peak,
        )
        > 0.0
    )


class EntityPresenceSource(PresenceSource):
    """Presence source that watches one existing entity."""

    def __init__(
        self,
        hass: HomeAssistant,
        config: SourceConfig,
        on_change: Callable[[], None],
    ) -> None:
        """Initialise the source."""
        super().__init__(hass, config, on_change)
        self.entity_id: str = config.options[CONF_ENTITY_ID]
        active_states = config.options.get(CONF_ACTIVE_STATES)
        self.active_states: list[str] | None = (
            list(active_states) if active_states else None
        )
        self.invert: bool = bool(config.options.get(CONF_INVERT, False))
        raw_threshold = config.options.get(CONF_NUMERIC_THRESHOLD)
        self.numeric_threshold: float | None = (
            float(raw_threshold) if raw_threshold is not None else None
        )
        raw_direction = config.options.get(
            CONF_NUMERIC_DIRECTION, NumericDirection.ABOVE
        )
        self.numeric_direction = NumericDirection(raw_direction)
        raw_peak = config.options.get(CONF_NUMERIC_PEAK)
        self.numeric_peak: float | None = (
            float(raw_peak) if raw_peak is not None else None
        )
        self._unsub: CALLBACK_TYPE | None = None

    @property
    def state(self) -> State | None:
        """Return the current state of the watched entity."""
        return self.hass.states.get(self.entity_id)

    @property
    def signal_strength(self) -> float:
        """Return normalised signal strength of the watched entity."""
        return state_signal_strength(
            self.state,
            self.active_states,
            invert=self.invert,
            numeric_threshold=self.numeric_threshold,
            numeric_direction=self.numeric_direction,
            numeric_peak=self.numeric_peak,
        )

    @property
    def is_active(self) -> bool:
        """Return whether the watched entity reports presence."""
        return self.signal_strength > 0.0

    @property
    def available(self) -> bool:
        """Return whether the watched entity exists and is usable."""
        state = self.state
        return state is not None and state.state not in (
            STATE_UNAVAILABLE,
            STATE_UNKNOWN,
        )

    async def async_start(self) -> None:
        """Subscribe to state changes of the watched entity."""
        if self._unsub is None:
            self._unsub = async_track_state_change_event(
                self.hass, [self.entity_id], self._handle_state_event
            )
        if self.is_active:
            self.last_active = dt_util.utcnow()

    @callback
    def stop(self) -> None:
        """Unsubscribe from state changes."""
        if self._unsub is not None:
            self._unsub()
            self._unsub = None

    @callback
    def _handle_state_event(self, event: Event[Any]) -> None:
        """Handle a state change of the watched entity."""
        if self.is_active:
            self.last_active = dt_util.utcnow()
        self._notify()

    def diagnostics(self) -> dict[str, Any]:
        """Return debug data including the watched entity."""
        data = super().diagnostics()
        data["entity_id"] = self.entity_id
        data["state"] = self.state.state if self.state else None
        return data
