"""Tests for the config, options and reconfigure flows."""

from __future__ import annotations

from homeassistant import config_entries, data_entry_flow
from homeassistant.const import STATE_OFF
from homeassistant.core import HomeAssistant

from custom_components.better_presence.config_flow import CONF_ADVANCED
from custom_components.better_presence.const import (
    CONF_ACTIVE_STATES,
    CONF_CONFIDENCE_HOLD_THRESHOLD,
    CONF_CONFIDENCE_TRIGGER_THRESHOLD,
    CONF_ENTITY_ID,
    CONF_HOLD_SOURCES,
    CONF_HOLD_TIME,
    CONF_INVERT,
    CONF_NAME,
    CONF_NUMERIC_DIRECTION,
    CONF_NUMERIC_PEAK,
    CONF_NUMERIC_THRESHOLD,
    CONF_ON_DELAY,
    CONF_ROLE,
    CONF_SOURCE_ID,
    CONF_SOURCES,
    CONF_TRIGGER_SOURCES,
    CONF_WEIGHT,
    DOMAIN,
    NumericDirection,
    SourceRole,
)


async def test_user_flow_creates_trigger_and_hold_entry(hass: HomeAssistant) -> None:
    """Initial setup maps trigger_sources and hold_sources to their roles."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is data_entry_flow.FlowResultType.FORM

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Living Room",
            CONF_TRIGGER_SOURCES: ["binary_sensor.ir", "binary_sensor.ir"],
            CONF_HOLD_SOURCES: ["binary_sensor.mmwave"],
            CONF_ON_DELAY: 0,
            CONF_HOLD_TIME: 45,
        },
    )
    await hass.async_block_till_done()

    assert result["type"] is data_entry_flow.FlowResultType.CREATE_ENTRY
    assert result["title"] == "Living Room"
    sources = result["data"][CONF_SOURCES]
    assert len(sources) == 2
    assert sources[0][CONF_ENTITY_ID] == "binary_sensor.ir"
    assert sources[0][CONF_ROLE] == SourceRole.TRIGGER_AND_HOLD
    assert sources[1][CONF_ENTITY_ID] == "binary_sensor.mmwave"
    assert sources[1][CONF_ROLE] == SourceRole.HOLD
    assert result["data"][CONF_HOLD_TIME] == 45
    assert hass.states.get("binary_sensor.living_room") is not None
    assert hass.states.get("sensor.living_room_confidence") is not None


async def test_user_flow_validation_errors(hass: HomeAssistant) -> None:
    """Empty source lists and duplicate entities are rejected."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Office",
            CONF_TRIGGER_SOURCES: [],
            CONF_HOLD_SOURCES: [],
            CONF_ON_DELAY: 0,
            CONF_HOLD_TIME: 60,
        },
    )
    assert result["type"] is data_entry_flow.FlowResultType.FORM
    assert result["errors"] == {"base": "no_sources"}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Office",
            CONF_TRIGGER_SOURCES: ["binary_sensor.ir"],
            CONF_HOLD_SOURCES: ["binary_sensor.ir"],
            CONF_ON_DELAY: 0,
            CONF_HOLD_TIME: 60,
        },
    )
    assert result["type"] is data_entry_flow.FlowResultType.FORM
    assert result["errors"] == {"base": "duplicate_source"}


async def test_multiple_rooms_allowed_but_duplicate_name_aborts(
    hass: HomeAssistant, setup_presence
) -> None:
    """Distinct room names succeed while duplicate room names abort."""
    await setup_presence(["binary_sensor.ir_living"], title="Living Room")

    # Different room succeeds.
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Office",
            CONF_TRIGGER_SOURCES: ["binary_sensor.ir_office"],
            CONF_HOLD_SOURCES: [],
            CONF_ON_DELAY: 0,
            CONF_HOLD_TIME: 60,
        },
    )
    await hass.async_block_till_done()
    assert result["type"] is data_entry_flow.FlowResultType.CREATE_ENTRY
    assert hass.states.get("binary_sensor.office") is not None

    # Same room name aborts.
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Living Room",
            CONF_TRIGGER_SOURCES: ["binary_sensor.other"],
            CONF_HOLD_SOURCES: [],
            CONF_ON_DELAY: 0,
            CONF_HOLD_TIME: 60,
        },
    )
    assert result["type"] is data_entry_flow.FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_options_flow_add_edit_remove_and_settings(
    hass: HomeAssistant, setup_presence
) -> None:
    """Options menu supports adding BLE sources, editing, removing and settings."""
    hass.states.async_set("binary_sensor.ir", STATE_OFF)
    hass.states.async_set("sensor.ble_distance", "5.0")
    entry = await setup_presence(["binary_sensor.ir"], hold_time=120)

    # 1. Menu initially hides remove_source because only 1 source exists.
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is data_entry_flow.FlowResultType.MENU
    assert "remove_source" not in result["menu_options"]

    # 2. Add a BLE distance sensor with smooth ramp.
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "add_source"}
    )
    assert result["type"] is data_entry_flow.FlowResultType.FORM

    # Reject invalid numeric range (peak >= threshold for BELOW).
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_ENTITY_ID: "sensor.ble_distance",
            CONF_ROLE: SourceRole.CONFIDENCE_ONLY.value,
            CONF_WEIGHT: 70,
            CONF_NAME: "BLE Phone",
            CONF_ADVANCED: {
                CONF_INVERT: False,
                CONF_NUMERIC_DIRECTION: NumericDirection.BELOW.value,
                CONF_NUMERIC_THRESHOLD: 2.0,
                CONF_NUMERIC_PEAK: 4.0,
            },
        },
    )
    assert result["type"] is data_entry_flow.FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_numeric_range"}

    # Submit valid BLE distance ramp.
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_ENTITY_ID: "sensor.ble_distance",
            CONF_ROLE: SourceRole.CONFIDENCE_ONLY.value,
            CONF_WEIGHT: 70,
            CONF_NAME: "BLE Phone",
            CONF_ADVANCED: {
                CONF_INVERT: False,
                CONF_NUMERIC_DIRECTION: NumericDirection.BELOW.value,
                CONF_NUMERIC_THRESHOLD: 4.0,
                CONF_NUMERIC_PEAK: 1.0,
            },
        },
    )
    await hass.async_block_till_done()
    assert result["type"] is data_entry_flow.FlowResultType.CREATE_ENTRY
    assert len(entry.runtime_data.sources) == 2
    ble_source = entry.runtime_data.sources[1]
    assert ble_source.name == "BLE Phone"
    assert ble_source.role is SourceRole.CONFIDENCE_ONLY
    assert ble_source.weight == 70

    # 3. Edit the BLE source to change its role, weight and active_states.
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert "remove_source" in result["menu_options"]
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "edit_source"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_SOURCE_ID: ble_source.source_id}
    )
    assert result["step_id"] == "edit_source_detail"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_ENTITY_ID: "sensor.ble_distance",
            CONF_ROLE: SourceRole.HOLD.value,
            CONF_WEIGHT: 55,
            CONF_NAME: "BLE Room",
            CONF_ADVANCED: {
                CONF_INVERT: False,
                CONF_ACTIVE_STATES: "Living Room, Sofa",
            },
        },
    )
    await hass.async_block_till_done()
    assert result["type"] is data_entry_flow.FlowResultType.CREATE_ENTRY
    edited = entry.runtime_data.sources[1]
    assert edited.source_id == ble_source.source_id
    assert edited.name == "BLE Room"
    assert edited.role is SourceRole.HOLD
    assert edited.weight == 55
    assert edited.config.options[CONF_ACTIVE_STATES] == ["Living Room", "Sofa"]

    # 4. Update timings and confidence thresholds (and check hysteresis validation).
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "settings"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_ON_DELAY: 2,
            CONF_HOLD_TIME: 45,
            CONF_CONFIDENCE_TRIGGER_THRESHOLD: 50,
            CONF_CONFIDENCE_HOLD_THRESHOLD: 70,
        },
    )
    assert result["type"] is data_entry_flow.FlowResultType.FORM
    assert result["errors"] == {"base": "hold_above_trigger"}

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_ON_DELAY: 2,
            CONF_HOLD_TIME: 45,
            CONF_CONFIDENCE_TRIGGER_THRESHOLD: 75,
            CONF_CONFIDENCE_HOLD_THRESHOLD: 40,
        },
    )
    await hass.async_block_till_done()
    assert result["type"] is data_entry_flow.FlowResultType.CREATE_ENTRY
    assert entry.runtime_data.on_delay == 2
    assert entry.runtime_data.hold_time == 45
    assert entry.runtime_data.confidence_trigger_threshold == 75
    assert entry.runtime_data.confidence_hold_threshold == 40

    # 5. Remove source rejects removing all sources, then succeeds for one.
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "remove_source"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_SOURCES: [src.source_id for src in entry.runtime_data.sources]},
    )
    assert result["type"] is data_entry_flow.FlowResultType.FORM
    assert result["errors"] == {"base": "no_sources"}

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_SOURCES: [ble_source.source_id]}
    )
    await hass.async_block_till_done()
    assert result["type"] is data_entry_flow.FlowResultType.CREATE_ENTRY
    assert len(entry.runtime_data.sources) == 1


async def test_options_add_source_rejects_duplicate_and_missing_threshold(
    hass: HomeAssistant, setup_presence
) -> None:
    """Duplicate entities and peak-without-threshold are rejected cleanly."""
    hass.states.async_set("binary_sensor.ir", STATE_OFF)
    entry = await setup_presence(["binary_sensor.ir"])

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "add_source"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_ENTITY_ID: "binary_sensor.ir",
            CONF_ROLE: SourceRole.HOLD.value,
            CONF_WEIGHT: 60,
        },
    )
    assert result["errors"] == {"base": "duplicate_source"}

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_ENTITY_ID: "sensor.ble",
            CONF_ROLE: SourceRole.CONFIDENCE_ONLY.value,
            CONF_WEIGHT: 50,
            CONF_ADVANCED: {CONF_NUMERIC_PEAK: 1.0},
        },
    )
    assert result["errors"] == {"base": "missing_numeric_threshold"}


async def test_reconfigure_flow_updates_settings_and_preserves_sources(
    hass: HomeAssistant, setup_presence
) -> None:
    """Reconfigure updates timings/thresholds without clobbering custom sources."""
    hass.states.async_set("binary_sensor.motion", STATE_OFF)
    entry = await setup_presence(["binary_sensor.motion"])

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={
            "source": config_entries.SOURCE_RECONFIGURE,
            "entry_id": entry.entry_id,
        },
    )
    assert result["type"] is data_entry_flow.FlowResultType.FORM

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_ON_DELAY: 2,
            CONF_HOLD_TIME: 30,
            CONF_CONFIDENCE_TRIGGER_THRESHOLD: 75,
            CONF_CONFIDENCE_HOLD_THRESHOLD: 40,
        },
    )
    await hass.async_block_till_done()

    assert result["type"] is data_entry_flow.FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_ON_DELAY] == 2
    assert entry.data[CONF_HOLD_TIME] == 30
    assert entry.data[CONF_CONFIDENCE_TRIGGER_THRESHOLD] == 75
    assert entry.data[CONF_CONFIDENCE_HOLD_THRESHOLD] == 40
    assert len(entry.data[CONF_SOURCES]) == 1
    assert entry.options == {}
    assert entry.runtime_data.on_delay == 2
    assert entry.runtime_data.confidence_trigger_threshold == 75
