"""Constants for the Better Presence integration."""

from __future__ import annotations

from enum import StrEnum
from typing import Final

DOMAIN: Final = "better_presence"
NAME: Final = "Better Presence"
VERSION: Final = "0.1.0"

# Config keys (entry level)
CONF_NAME: Final = "name"
CONF_SOURCES: Final = "sources"
CONF_TRIGGER_SOURCES: Final = "trigger_sources"
CONF_HOLD_SOURCES: Final = "hold_sources"
CONF_ON_DELAY: Final = "on_delay"
CONF_HOLD_TIME: Final = "hold_time"
CONF_CONFIDENCE_TRIGGER_THRESHOLD: Final = "confidence_trigger_threshold"
CONF_CONFIDENCE_HOLD_THRESHOLD: Final = "confidence_hold_threshold"

# Config keys (per source)
CONF_SOURCE_ID: Final = "id"
CONF_SOURCE_TYPE: Final = "type"
CONF_ENTITY_ID: Final = "entity_id"
CONF_ROLE: Final = "role"
CONF_WEIGHT: Final = "weight"
CONF_ACTIVE_STATES: Final = "active_states"
CONF_INVERT: Final = "invert"
CONF_NUMERIC_THRESHOLD: Final = "numeric_threshold"
CONF_NUMERIC_DIRECTION: Final = "numeric_direction"
CONF_NUMERIC_PEAK: Final = "numeric_peak"

# Defaults (seconds / percent)
DEFAULT_ON_DELAY: Final = 0
DEFAULT_HOLD_TIME: Final = 120
DEFAULT_CONFIDENCE_TRIGGER_THRESHOLD: Final = 0
DEFAULT_CONFIDENCE_HOLD_THRESHOLD: Final = 0
MIN_DELAY: Final = 0
MAX_DELAY: Final = 3600
MIN_WEIGHT: Final = 0
MAX_WEIGHT: Final = 100
DEFAULT_WEIGHT: Final = 80


class SourceRole(StrEnum):
    """How a source participates in presence state transitions."""

    TRIGGER_AND_HOLD = "trigger_and_hold"
    HOLD = "hold"
    TRIGGER = "trigger"
    CONFIDENCE_ONLY = "confidence_only"


DEFAULT_WEIGHT_BY_ROLE: Final[dict[SourceRole, int]] = {
    SourceRole.TRIGGER_AND_HOLD: 80,
    SourceRole.HOLD: 60,
    SourceRole.TRIGGER: 75,
    SourceRole.CONFIDENCE_ONLY: 50,
}


class NumericDirection(StrEnum):
    """Comparison direction for numeric presence sources (e.g. BLE distance/RSSI)."""

    ABOVE = "above"
    BELOW = "below"


class PresencePhase(StrEnum):
    """Lifecycle phase of the fused presence state machine."""

    ABSENT = "absent"
    PENDING_ON = "pending_on"
    PRESENT = "present"
    HOLDING = "holding"


# Source types. Only "entity" is wired up; the others are stubs, see
# custom_components/better_presence/sources/.
SOURCE_TYPE_ENTITY: Final = "entity"
SOURCE_TYPE_MQTT: Final = "mqtt"
SOURCE_TYPE_WEBHOOK: Final = "webhook"
SOURCE_TYPE_MANUAL: Final = "manual"

# Entity domains that make sense as presence inputs. Extend this list when a
# new source type brings its own entities.
SUPPORTED_DOMAINS: Final = [
    "binary_sensor",
    "device_tracker",
    "person",
    "input_boolean",
    "sensor",
    "media_player",
    "switch",
    "light",
]

# Extra state attributes
ATTR_PRESENCE_STATE: Final = "presence_state"
ATTR_CONFIDENCE: Final = "confidence"
ATTR_CONTRIBUTIONS: Final = "contributions"
ATTR_ACTIVE_SOURCES: Final = "active_sources"
ATTR_TRIGGER_SOURCES: Final = "trigger_sources"
ATTR_HOLD_SOURCES: Final = "hold_sources"
ATTR_TRIGGERED_BY: Final = "triggered_by"
ATTR_SOURCE_COUNT: Final = "source_count"
ATTR_LAST_ACTIVE: Final = "last_active"
ATTR_ON_DELAY: Final = "on_delay"
ATTR_HOLD_TIME: Final = "hold_time"
ATTR_HOLD_EXPIRES_AT: Final = "hold_expires_at"
ATTR_CONFIDENCE_TRIGGER_THRESHOLD: Final = "confidence_trigger_threshold"
ATTR_CONFIDENCE_HOLD_THRESHOLD: Final = "confidence_hold_threshold"
ATTR_SOURCE_ENTITY: Final = "source_entity"
ATTR_SOURCE_STATE: Final = "source_state"
ATTR_SOURCE_TYPE: Final = "source_type"
ATTR_SOURCE_ROLE: Final = "source_role"
ATTR_SOURCE_WEIGHT: Final = "source_weight"
ATTR_SIGNAL_STRENGTH: Final = "signal_strength"
ATTR_CONFIDENCE_CONTRIBUTION: Final = "confidence_contribution"


def signal_update(entry_id: str) -> str:
    """Return the dispatcher signal for one config entry."""
    return f"{DOMAIN}_{entry_id}_update"
