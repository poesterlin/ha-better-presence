"""Fuse configured presence sources into presence state and confidence.

The fusion engine combines two complementary ideas:

1. **Source roles** separate fast entry triggers from stationary keep-alive
   sensors:

   * ``trigger_and_hold`` (e.g. IR/PIR motion, reliable trackers): can activate
     presence from absent and keeps presence on while active.
   * ``hold`` (e.g. mmWave radar, TV, chair sensor): cannot activate presence
     from absent on its own, but keeps presence on once already active.
   * ``trigger`` (e.g. door contact): activates presence on a rising edge
     without holding presence on indefinitely while left open.
   * ``confidence_only`` (e.g. BLE beacon, ambient hint): contributes to the
     combined confidence score without directly triggering or holding unless
     confidence thresholds are configured.

2. **Noisy-OR confidence** combines active source weights (and continuous
   signal strengths such as BLE distance/RSSI) into a 0..100% score without
   diluting a strong sensor when another sensor is quiet:

   ``confidence = 1 - prod(1 - contribution_i)``

   Optional ``confidence_trigger_threshold`` and ``confidence_hold_threshold``
   let combined evidence (such as mmWave + BLE beacon) trigger or sustain
   presence with hysteresis.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util

from .const import (
    DEFAULT_CONFIDENCE_HOLD_THRESHOLD,
    DEFAULT_CONFIDENCE_TRIGGER_THRESHOLD,
    PresencePhase,
    SourceRole,
    signal_update,
)
from .sources import PresenceSource, SourceConfig, create_source

_LOGGER = logging.getLogger(__name__)


def compute_confidence(sources: Sequence[PresenceSource]) -> int:
    """Combine active source confidence contributions via Noisy-OR (0..100)."""
    miss_probability = 1.0
    for source in sources:
        contribution = source.confidence_contribution
        if contribution > 0.0:
            miss_probability *= 1.0 - contribution
    return round((1.0 - miss_probability) * 100)


class PresenceManager:
    """Own the sources, role state machine, confidence score and timers."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        source_configs: Sequence[SourceConfig],
        on_delay: int,
        hold_time: int,
        *,
        confidence_trigger_threshold: int = DEFAULT_CONFIDENCE_TRIGGER_THRESHOLD,
        confidence_hold_threshold: int = DEFAULT_CONFIDENCE_HOLD_THRESHOLD,
    ) -> None:
        """Initialise the manager and build its sources."""
        self.hass = hass
        self.entry = entry
        self.on_delay = on_delay
        self.hold_time = hold_time
        self.confidence_trigger_threshold = max(
            0, min(100, int(confidence_trigger_threshold))
        )
        self.confidence_hold_threshold = max(
            0, min(100, int(confidence_hold_threshold))
        )
        self.sources: list[PresenceSource] = [
            create_source(hass, config, self._async_source_changed)
            for config in source_configs
        ]
        self.is_present = False
        self.last_active: datetime | None = None
        self.triggered_by: str | None = None
        self._unsub_turn_on: CALLBACK_TYPE | None = None
        self._unsub_turn_off: CALLBACK_TYPE | None = None
        self._hold_expires_at: datetime | None = None
        self._previous_active: dict[str, bool] = {}
        self._pending_trigger_sources: set[str] = set()

    @property
    def signal(self) -> str:
        """Return the dispatcher signal used to publish state updates."""
        return signal_update(self.entry.entry_id)

    @property
    def active_sources(self) -> list[PresenceSource]:
        """Return all sources that currently observe activity."""
        return [source for source in self.sources if source.is_active]

    @property
    def active_trigger_sources(self) -> list[PresenceSource]:
        """Return active sources whose role can trigger presence."""
        return [
            source
            for source in self.sources
            if source.is_active
            and source.role in (SourceRole.TRIGGER_AND_HOLD, SourceRole.TRIGGER)
        ]

    @property
    def active_hold_sources(self) -> list[PresenceSource]:
        """Return active sources whose role can sustain presence."""
        return [
            source
            for source in self.sources
            if source.is_active
            and source.role in (SourceRole.TRIGGER_AND_HOLD, SourceRole.HOLD)
        ]

    @property
    def confidence(self) -> int:
        """Return the combined Noisy-OR presence confidence (0..100)."""
        return compute_confidence(self.sources)

    @property
    def confidence_contributions(self) -> dict[str, int]:
        """Return per-source confidence contributions (%) for active sources."""
        result: dict[str, int] = {}
        for source in self.sources:
            contribution = round(source.confidence_contribution * 100)
            if contribution > 0:
                result[source.name] = contribution
        return result

    @property
    def phase(self) -> PresencePhase:
        """Return the current lifecycle phase of the presence state machine."""
        if self.is_present:
            if self._unsub_turn_off is not None:
                return PresencePhase.HOLDING
            return PresencePhase.PRESENT
        if self._unsub_turn_on is not None:
            return PresencePhase.PENDING_ON
        return PresencePhase.ABSENT

    @property
    def hold_expires_at(self) -> datetime | None:
        """Return when the current hold countdown expires, if holding."""
        return self._hold_expires_at

    async def async_start(self) -> None:
        """Start every source and adopt qualifying initial presence state."""
        for source in self.sources:
            await source.async_start()
            self._previous_active[source.source_id] = source.is_active

        initiator = self._startup_initiator()
        if initiator is not None:
            self.is_present = True
            self.triggered_by = initiator
            self.last_active = dt_util.utcnow()
            if not self._is_sustained():
                self._async_start_hold()
            self._async_notify()

    @callback
    def async_shutdown(self) -> None:
        """Cancel pending timers and stop all sources."""
        self._async_cancel_turn_on()
        self._async_cancel_turn_off()
        for source in self.sources:
            source.stop()

    @callback
    def async_clear(self) -> None:
        """Force presence to absent and cancel pending timers."""
        self._async_cancel_turn_on()
        self._async_cancel_turn_off()
        self._pending_trigger_sources.clear()
        self.is_present = False
        self.triggered_by = None
        self._async_notify()

    def _startup_initiator(self) -> str | None:
        """Return an initial presence initiator on startup/reload, if any."""
        for source in self.sources:
            if source.role is SourceRole.TRIGGER_AND_HOLD and source.is_active:
                return source.name
        if (
            self.confidence_trigger_threshold > 0
            and self.confidence >= self.confidence_trigger_threshold
        ):
            return "confidence"
        return None

    def _trigger_initiator(self) -> str | None:
        """Return the source name (or ``confidence``) that can trigger now."""
        for source in self.sources:
            if source.role is SourceRole.TRIGGER_AND_HOLD and source.is_active:
                return source.name
        for source in self.sources:
            if (
                source.role is SourceRole.TRIGGER
                and source.is_active
                and source.source_id in self._pending_trigger_sources
            ):
                return source.name
        if (
            self.confidence_trigger_threshold > 0
            and self.confidence >= self.confidence_trigger_threshold
        ):
            return "confidence"
        return None

    def _is_sustained(self) -> bool:
        """Return True while active inputs should keep presence on."""
        if any(
            source.is_active
            and source.role in (SourceRole.TRIGGER_AND_HOLD, SourceRole.HOLD)
            for source in self.sources
        ):
            return True
        return (
            self.confidence_hold_threshold > 0
            and self.confidence >= self.confidence_hold_threshold
        )

    @callback
    def _async_source_changed(self) -> None:
        """Handle a source telling us it may have changed."""
        self._async_recompute()

    @callback
    def _async_recompute(self) -> None:
        """Recalculate the fused state after a source change."""
        for source in self.sources:
            was_active = self._previous_active.get(source.source_id, False)
            now_active = source.is_active
            self._previous_active[source.source_id] = now_active
            if source.role is SourceRole.TRIGGER:
                if now_active and not was_active:
                    self._pending_trigger_sources.add(source.source_id)
                elif not now_active:
                    self._pending_trigger_sources.discard(source.source_id)

        if self.is_present:
            self._async_cancel_turn_on()
            if self._is_sustained():
                self._async_cancel_turn_off()
                self._pending_trigger_sources.clear()
                self.last_active = dt_util.utcnow()
            elif self._pending_trigger_sources:
                # A new rising edge on a momentary trigger refreshes the hold
                # window while already present.
                self._pending_trigger_sources.clear()
                self.last_active = dt_util.utcnow()
                self._async_cancel_turn_off()
                self._async_start_hold()
            elif self._unsub_turn_off is None:
                self._async_start_hold()
            self._async_notify()
            return

        # Currently absent: only a qualifying trigger can activate presence.
        initiator = self._trigger_initiator()
        if initiator is None:
            self._async_cancel_turn_on()
            self._async_notify()
            return

        if self.on_delay <= 0:
            self._async_activate(initiator)
        elif self._unsub_turn_on is None:
            self._unsub_turn_on = async_call_later(
                self.hass, self.on_delay, self._async_turn_on_done
            )
        self._async_notify()

    @callback
    def _async_activate(self, initiator: str) -> None:
        """Transition from absent to present."""
        self._async_cancel_turn_on()
        self._async_cancel_turn_off()
        self._pending_trigger_sources.clear()
        self.is_present = True
        self.triggered_by = initiator
        self.last_active = dt_util.utcnow()
        if not self._is_sustained():
            self._async_start_hold()

    @callback
    def _async_start_hold(self) -> None:
        """Start the hold countdown or clear immediately when hold_time is 0."""
        if self.hold_time <= 0:
            self.is_present = False
            self.triggered_by = None
            self._hold_expires_at = None
            return
        self._hold_expires_at = dt_util.utcnow() + timedelta(seconds=self.hold_time)
        self._unsub_turn_off = async_call_later(
            self.hass, self.hold_time, self._async_hold_done
        )

    @callback
    def _async_turn_on_done(self, _now: datetime) -> None:
        """Turn presence on once the on delay expired."""
        self._unsub_turn_on = None
        initiator = self._trigger_initiator()
        if initiator is not None:
            self._async_activate(initiator)
        self._async_notify()

    @callback
    def _async_hold_done(self, _now: datetime) -> None:
        """Turn presence off once the hold time expired."""
        self._unsub_turn_off = None
        self._hold_expires_at = None
        if not self._is_sustained():
            self.is_present = False
            self.triggered_by = None
        self._async_notify()

    @callback
    def _async_cancel_turn_on(self) -> None:
        """Cancel a pending on delay."""
        if self._unsub_turn_on is not None:
            self._unsub_turn_on()
            self._unsub_turn_on = None

    @callback
    def _async_cancel_turn_off(self) -> None:
        """Cancel a pending off / hold timer."""
        if self._unsub_turn_off is not None:
            self._unsub_turn_off()
            self._unsub_turn_off = None
        self._hold_expires_at = None

    @callback
    def _async_notify(self) -> None:
        """Publish the current state to the entities."""
        async_dispatcher_send(self.hass, self.signal)

    def diagnostics(self) -> dict[str, Any]:
        """Return debug data for the diagnostics platform."""
        return {
            "present": self.is_present,
            "phase": str(self.phase),
            "confidence": self.confidence,
            "contributions": self.confidence_contributions,
            "triggered_by": self.triggered_by,
            "last_active": self.last_active.isoformat() if self.last_active else None,
            "on_delay": self.on_delay,
            "hold_time": self.hold_time,
            "hold_expires_at": (
                self._hold_expires_at.isoformat() if self._hold_expires_at else None
            ),
            "confidence_trigger_threshold": self.confidence_trigger_threshold,
            "confidence_hold_threshold": self.confidence_hold_threshold,
            "turn_on_pending": self._unsub_turn_on is not None,
            "turn_off_pending": self._unsub_turn_off is not None,
            "sources": [source.diagnostics() for source in self.sources],
        }
