"""Tests for the presence, confidence, state and per-source entities."""

from __future__ import annotations

from homeassistant.const import (
    PERCENTAGE,
    STATE_HOME,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from custom_components.better_presence.const import (
    CONF_SOURCES,
    PresencePhase,
    SourceRole,
)
from custom_components.better_presence.sources import serialize_entity_source

PRESENCE = "binary_sensor.better_presence"
MOTION_ACTIVE = "binary_sensor.better_presence_motion_kitchen_active"
PHONE_ACTIVE = "binary_sensor.better_presence_phone_active"
CONFIDENCE = "sensor.better_presence_confidence"
STATE_SENSOR = "sensor.better_presence_state"
LAST_SEEN = "sensor.better_presence_last_seen"


async def test_entities_are_created_for_sources_and_aggregate(
    hass: HomeAssistant, setup_presence
) -> None:
    """Fused sensor, confidence, state, last_seen and per-source diagnostics exist."""
    hass.states.async_set("binary_sensor.motion_kitchen", STATE_OFF)
    hass.states.async_set("device_tracker.phone", STATE_HOME)
    await setup_presence(["binary_sensor.motion_kitchen", "device_tracker.phone"])

    assert hass.states.get(PRESENCE).state == STATE_ON
    assert hass.states.get(MOTION_ACTIVE).state == STATE_OFF
    assert hass.states.get(PHONE_ACTIVE).state == STATE_ON

    confidence = hass.states.get(CONFIDENCE)
    assert confidence is not None
    assert confidence.state == "80"
    assert confidence.attributes["unit_of_measurement"] == PERCENTAGE
    assert confidence.attributes["contributions"] == {"Phone": 80}

    state_sensor = hass.states.get(STATE_SENSOR)
    assert state_sensor is not None
    assert state_sensor.state == PresencePhase.PRESENT

    last_seen = hass.states.get(LAST_SEEN)
    assert last_seen is not None
    assert last_seen.state not in (STATE_UNAVAILABLE, "unknown")


async def test_source_sensor_exposes_its_input_role_and_weight(
    hass: HomeAssistant, setup_presence
) -> None:
    """The diagnostic sensor exposes entity, role, weight and contribution."""
    hass.states.async_set("binary_sensor.motion_kitchen", STATE_ON)
    await setup_presence(
        [
            serialize_entity_source(
                "binary_sensor.motion_kitchen",
                role=SourceRole.HOLD,
                weight=65,
            )
        ]
    )

    state = hass.states.get(MOTION_ACTIVE)
    assert state.state == STATE_ON
    assert state.attributes["source_entity"] == "binary_sensor.motion_kitchen"
    assert state.attributes["source_state"] == STATE_ON
    assert state.attributes["source_type"] == "entity"
    assert state.attributes["source_role"] == SourceRole.HOLD
    assert state.attributes["source_weight"] == 65
    assert state.attributes["signal_strength"] == 1.0
    assert state.attributes["confidence_contribution"] == 65


async def test_source_sensor_becomes_unavailable(
    hass: HomeAssistant, setup_presence
) -> None:
    """A vanished source entity makes its diagnostic sensor unavailable."""
    hass.states.async_set("binary_sensor.motion_kitchen", STATE_ON)
    await setup_presence(["binary_sensor.motion_kitchen"], hold_time=60)

    hass.states.async_remove("binary_sensor.motion_kitchen")
    await hass.async_block_till_done()

    assert hass.states.get(MOTION_ACTIVE).state == STATE_UNAVAILABLE
    assert hass.states.get(PRESENCE).state == STATE_ON


async def test_removing_source_cleans_up_stale_entity(
    hass: HomeAssistant, setup_presence
) -> None:
    """Deleting a source via options removes its orphaned diagnostic entity."""
    hass.states.async_set("binary_sensor.motion_kitchen", STATE_OFF)
    hass.states.async_set("device_tracker.phone", STATE_HOME)
    entry = await setup_presence(
        ["binary_sensor.motion_kitchen", "device_tracker.phone"]
    )

    ent_reg = er.async_get(hass)
    assert ent_reg.async_get(MOTION_ACTIVE) is not None

    # Remove motion_kitchen through options flow.
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "remove_source"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_SOURCES: ["motion_kitchen"]}
    )
    await hass.async_block_till_done()

    assert ent_reg.async_get(MOTION_ACTIVE) is None
    assert ent_reg.async_get(PHONE_ACTIVE) is not None


async def test_friendly_names_and_slugs(hass: HomeAssistant, setup_presence) -> None:
    """Source names come from the watched entity, not the raw object id."""
    hass.states.async_set("person.philip_phone", STATE_HOME)
    await setup_presence(["person.philip_phone"], title="Living Room")

    assert hass.states.get("binary_sensor.living_room").state == STATE_ON
    assert hass.states.get("binary_sensor.living_room").attributes[
        "active_sources"
    ] == ["Philip Phone"]
    assert hass.states.get("binary_sensor.living_room_philip_phone_active") is not None
    assert hass.states.get("sensor.living_room_confidence") is not None
