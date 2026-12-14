"""Base class and shared types for presence sources.

A *source* is one input of the fused presence state: an HA entity, an MQTT
topic, a webhook push or a manual override. Sources are deliberately small:
they answer "am I active right now?" and "how strong is my signal (0..1)?" and
call ``_notify()`` when that answer may have changed. All fusion rules (roles,
confidence combination, on delay, hold time) live in
``custom_components.better_presence.manager``.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from homeassistant.core import HomeAssistant, callback

from ..const import (
    DEFAULT_WEIGHT_BY_ROLE,
    MAX_WEIGHT,
    MIN_WEIGHT,
    SourceRole,
)


@dataclass(frozen=True, slots=True)
class SourceConfig:
    """Description of one configured source.

    ``source_id`` must be stable and unique inside a config entry, because the
    diagnostic entities and their unique ids are derived from it.
    """

    source_id: str
    source_type: str
    name: str
    role: SourceRole = SourceRole.TRIGGER_AND_HOLD
    weight: int | None = None
    options: dict[str, Any] = field(default_factory=dict)

    @property
    def resolved_weight(self) -> int:
        """Return the configured confidence weight clamped to 0..100."""
        raw = (
            DEFAULT_WEIGHT_BY_ROLE[self.role]
            if self.weight is None
            else int(self.weight)
        )
        return max(MIN_WEIGHT, min(MAX_WEIGHT, raw))


class PresenceSource(ABC):
    """One input that can observe presence."""

    def __init__(
        self,
        hass: HomeAssistant,
        config: SourceConfig,
        on_change: Callable[[], None],
    ) -> None:
        """Initialise the source."""
        self.hass = hass
        self.config = config
        self.last_active: datetime | None = None
        self._on_change = on_change

    @property
    def source_id(self) -> str:
        """Return the stable id of this source."""
        return self.config.source_id

    @property
    def name(self) -> str:
        """Return the display name of this source."""
        return self.config.name

    @property
    def source_type(self) -> str:
        """Return the source type, e.g. ``entity``."""
        return self.config.source_type

    @property
    def role(self) -> SourceRole:
        """Return how this source participates in presence fusion."""
        return self.config.role

    @property
    def weight(self) -> int:
        """Return the maximum confidence contribution (0..100) of this source."""
        return self.config.resolved_weight

    @property
    def available(self) -> bool:
        """Return False when the source cannot currently report state."""
        return True

    @property
    @abstractmethod
    def is_active(self) -> bool:
        """Return True while this source observes presence."""

    @property
    def signal_strength(self) -> float:
        """Return normalised signal strength in [0.0, 1.0].

        Binary sources return 1.0 when active and 0.0 when inactive. Continuous
        sources (such as BLE distance or RSSI) can override this to report
        graded confidence.
        """
        return 1.0 if self.is_active else 0.0

    @property
    def confidence_contribution(self) -> float:
        """Return this source's current confidence contribution in [0.0, 1.0]."""
        if not self.is_active:
            return 0.0
        strength = max(0.0, min(1.0, self.signal_strength))
        return strength * (self.weight / 100.0)

    @abstractmethod
    async def async_start(self) -> None:
        """Start listening for updates."""

    @callback
    def stop(self) -> None:
        """Stop listening for updates.

        Default implementation does nothing; sources that subscribe to
        something must override it. Must be safe to call twice.
        """
        return

    @callback
    def _notify(self) -> None:
        """Tell the manager that this source may have changed."""
        self._on_change()

    def diagnostics(self) -> dict[str, Any]:
        """Return debug data for the diagnostics platform."""
        return {
            "id": self.source_id,
            "type": self.source_type,
            "name": self.name,
            "role": str(self.role),
            "weight": self.weight,
            "available": self.available,
            "active": self.is_active,
            "signal_strength": round(self.signal_strength, 3),
            "confidence_contribution": round(self.confidence_contribution * 100),
            "last_active": self.last_active.isoformat() if self.last_active else None,
            "options": dict(self.config.options),
        }
