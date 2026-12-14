"""Config, reconfigure and options flows for Better Presence."""

from __future__ import annotations

from typing import Any

import probatio
from homeassistant import data_entry_flow
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from homeassistant.util import slugify

from .const import (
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
    DEFAULT_CONFIDENCE_HOLD_THRESHOLD,
    DEFAULT_CONFIDENCE_TRIGGER_THRESHOLD,
    DEFAULT_HOLD_TIME,
    DEFAULT_ON_DELAY,
    DEFAULT_WEIGHT,
    DEFAULT_WEIGHT_BY_ROLE,
    DOMAIN,
    MAX_DELAY,
    MAX_WEIGHT,
    MIN_DELAY,
    MIN_WEIGHT,
    NAME,
    SUPPORTED_DOMAINS,
    NumericDirection,
    SourceRole,
)
from .sources import (
    default_entity_name,
    make_source_id,
    serialize_entity_source,
)

CONF_ADVANCED = "advanced"

_ROLE_LABELS: dict[SourceRole, str] = {
    SourceRole.TRIGGER_AND_HOLD: "trigger & keep alive",
    SourceRole.HOLD: "keep alive",
    SourceRole.TRIGGER: "trigger only",
    SourceRole.CONFIDENCE_ONLY: "confidence only",
}


def _delay_selector() -> NumberSelector:
    return NumberSelector(
        NumberSelectorConfig(
            min=MIN_DELAY,
            max=MAX_DELAY,
            step=1,
            mode=NumberSelectorMode.BOX,
            unit_of_measurement="s",
        )
    )


def _percentage_selector(step: int = 5) -> NumberSelector:
    return NumberSelector(
        NumberSelectorConfig(
            min=MIN_WEIGHT,
            max=MAX_WEIGHT,
            step=step,
            mode=NumberSelectorMode.SLIDER,
            unit_of_measurement=PERCENTAGE,
        )
    )


def _role_selector() -> SelectSelector:
    return SelectSelector(
        SelectSelectorConfig(
            options=[role.value for role in SourceRole],
            mode=SelectSelectorMode.DROPDOWN,
            translation_key="source_role",
        )
    )


def _direction_selector() -> SelectSelector:
    return SelectSelector(
        SelectSelectorConfig(
            options=[direction.value for direction in NumericDirection],
            mode=SelectSelectorMode.DROPDOWN,
            translation_key="numeric_direction",
        )
    )


def _user_schema(defaults: dict[str, Any]) -> probatio.Schema:
    """Build the initial room/zone setup form."""
    return probatio.Schema(
        {
            probatio.Required(CONF_NAME, default=defaults.get(CONF_NAME, NAME)): (
                TextSelector(TextSelectorConfig(type=TextSelectorType.TEXT))
            ),
            probatio.Optional(
                CONF_TRIGGER_SOURCES, default=defaults.get(CONF_TRIGGER_SOURCES, [])
            ): EntitySelector(
                EntitySelectorConfig(domain=SUPPORTED_DOMAINS, multiple=True)
            ),
            probatio.Optional(
                CONF_HOLD_SOURCES, default=defaults.get(CONF_HOLD_SOURCES, [])
            ): EntitySelector(
                EntitySelectorConfig(domain=SUPPORTED_DOMAINS, multiple=True)
            ),
            probatio.Required(
                CONF_ON_DELAY, default=defaults.get(CONF_ON_DELAY, DEFAULT_ON_DELAY)
            ): _delay_selector(),
            probatio.Required(
                CONF_HOLD_TIME, default=defaults.get(CONF_HOLD_TIME, DEFAULT_HOLD_TIME)
            ): _delay_selector(),
        }
    )


def _settings_schema(defaults: dict[str, Any]) -> probatio.Schema:
    """Build the timings and confidence threshold form."""
    return probatio.Schema(
        {
            probatio.Required(
                CONF_ON_DELAY, default=defaults.get(CONF_ON_DELAY, DEFAULT_ON_DELAY)
            ): _delay_selector(),
            probatio.Required(
                CONF_HOLD_TIME, default=defaults.get(CONF_HOLD_TIME, DEFAULT_HOLD_TIME)
            ): _delay_selector(),
            probatio.Required(
                CONF_CONFIDENCE_TRIGGER_THRESHOLD,
                default=defaults.get(
                    CONF_CONFIDENCE_TRIGGER_THRESHOLD,
                    DEFAULT_CONFIDENCE_TRIGGER_THRESHOLD,
                ),
            ): _percentage_selector(),
            probatio.Required(
                CONF_CONFIDENCE_HOLD_THRESHOLD,
                default=defaults.get(
                    CONF_CONFIDENCE_HOLD_THRESHOLD,
                    DEFAULT_CONFIDENCE_HOLD_THRESHOLD,
                ),
            ): _percentage_selector(),
        }
    )


def _optional_field(key: str, suggested: Any) -> probatio.Optional:
    """Build an optional probatio field with a suggested value only when set."""
    if suggested is None or suggested == "":
        return probatio.Optional(key)
    return probatio.Optional(key, description={"suggested_value": suggested})


def _source_detail_schema(defaults: dict[str, Any]) -> probatio.Schema:
    """Build the add/edit source form with collapsible advanced matching."""
    advanced_defaults = defaults.get(CONF_ADVANCED, defaults)
    active_states_raw = advanced_defaults.get(CONF_ACTIVE_STATES)
    if isinstance(active_states_raw, list):
        active_states_str = ", ".join(str(item) for item in active_states_raw)
    elif isinstance(active_states_raw, str):
        active_states_str = active_states_raw
    else:
        active_states_str = ""

    advanced_fields: dict[Any, Any] = {
        probatio.Optional(
            CONF_INVERT, default=bool(advanced_defaults.get(CONF_INVERT, False))
        ): BooleanSelector(),
        _optional_field(CONF_ACTIVE_STATES, active_states_str): TextSelector(
            TextSelectorConfig(type=TextSelectorType.TEXT)
        ),
        probatio.Optional(
            CONF_NUMERIC_DIRECTION,
            default=advanced_defaults.get(
                CONF_NUMERIC_DIRECTION, NumericDirection.ABOVE.value
            ),
        ): _direction_selector(),
        _optional_field(
            CONF_NUMERIC_THRESHOLD, advanced_defaults.get(CONF_NUMERIC_THRESHOLD)
        ): NumberSelector(
            NumberSelectorConfig(step="any", mode=NumberSelectorMode.BOX)
        ),
        _optional_field(
            CONF_NUMERIC_PEAK, advanced_defaults.get(CONF_NUMERIC_PEAK)
        ): NumberSelector(
            NumberSelectorConfig(step="any", mode=NumberSelectorMode.BOX)
        ),
    }

    has_advanced = bool(
        advanced_defaults.get(CONF_INVERT)
        or active_states_str
        or advanced_defaults.get(CONF_NUMERIC_THRESHOLD) is not None
        or advanced_defaults.get(CONF_NUMERIC_PEAK) is not None
    )

    entity_default = defaults.get(CONF_ENTITY_ID)
    entity_key = (
        probatio.Required(CONF_ENTITY_ID, default=entity_default)
        if entity_default
        else probatio.Required(CONF_ENTITY_ID)
    )
    name_suggested = defaults.get(CONF_NAME, "")

    return probatio.Schema(
        {
            entity_key: EntitySelector(EntitySelectorConfig(domain=SUPPORTED_DOMAINS)),
            probatio.Required(
                CONF_ROLE,
                default=defaults.get(CONF_ROLE, SourceRole.TRIGGER_AND_HOLD.value),
            ): _role_selector(),
            probatio.Required(
                CONF_WEIGHT,
                default=defaults.get(CONF_WEIGHT, DEFAULT_WEIGHT),
            ): _percentage_selector(),
            _optional_field(CONF_NAME, name_suggested): TextSelector(
                TextSelectorConfig(type=TextSelectorType.TEXT)
            ),
            probatio.Optional(CONF_ADVANCED): data_entry_flow.section(
                probatio.Schema(advanced_fields),
                {"collapsed": not has_advanced},
            ),
        }
    )


def _parse_active_states(raw: Any) -> list[str] | None:
    """Parse a comma-separated active states input into a clean list."""
    if not raw:
        return None
    if isinstance(raw, list):
        items = [str(item).strip() for item in raw if str(item).strip()]
    else:
        items = [part.strip() for part in str(raw).split(",") if part.strip()]
    return items or None


def _parse_optional_float(raw: Any) -> float | None:
    """Convert optional numeric selector input to float or None."""
    if raw is None or raw == "":
        return None
    return float(raw)


def _parse_source_submission(
    user_input: dict[str, Any],
    *,
    existing_sources: list[dict[str, Any]],
    editing_source_id: str | None = None,
) -> tuple[dict[str, Any] | None, dict[str, str]]:
    """Validate add/edit source form input and return a serialised source dict."""
    errors: dict[str, str] = {}
    entity_id = str(user_input[CONF_ENTITY_ID])
    role = SourceRole(user_input.get(CONF_ROLE, SourceRole.TRIGGER_AND_HOLD))
    weight = int(user_input.get(CONF_WEIGHT, DEFAULT_WEIGHT_BY_ROLE[role]))
    name = (user_input.get(CONF_NAME) or "").strip() or None

    advanced = user_input.get(CONF_ADVANCED) or {}
    invert = bool(advanced.get(CONF_INVERT, user_input.get(CONF_INVERT, False)))
    active_states = _parse_active_states(
        advanced.get(CONF_ACTIVE_STATES, user_input.get(CONF_ACTIVE_STATES))
    )
    direction = NumericDirection(
        advanced.get(
            CONF_NUMERIC_DIRECTION,
            user_input.get(CONF_NUMERIC_DIRECTION, NumericDirection.ABOVE),
        )
    )
    threshold = _parse_optional_float(
        advanced.get(CONF_NUMERIC_THRESHOLD, user_input.get(CONF_NUMERIC_THRESHOLD))
    )
    peak = _parse_optional_float(
        advanced.get(CONF_NUMERIC_PEAK, user_input.get(CONF_NUMERIC_PEAK))
    )

    for existing in existing_sources:
        if (
            existing.get(CONF_ENTITY_ID) == entity_id
            and existing.get(CONF_SOURCE_ID) != editing_source_id
        ):
            errors["base"] = "duplicate_source"
            return None, errors

    if peak is not None and threshold is None:
        errors["base"] = "missing_numeric_threshold"
        return None, errors

    if peak is not None and threshold is not None:
        if direction is NumericDirection.BELOW and peak >= threshold:
            errors["base"] = "invalid_numeric_range"
            return None, errors
        if direction is NumericDirection.ABOVE and peak <= threshold:
            errors["base"] = "invalid_numeric_range"
            return None, errors

    used_ids = {
        str(src[CONF_SOURCE_ID]) for src in existing_sources if src.get(CONF_SOURCE_ID)
    }
    source_id = editing_source_id or make_source_id(entity_id, used_ids)

    return (
        serialize_entity_source(
            entity_id,
            role=role,
            weight=weight,
            name=name,
            source_id=source_id,
            invert=invert,
            active_states=active_states,
            numeric_threshold=threshold,
            numeric_direction=direction,
            numeric_peak=peak,
        ),
        errors,
    )


def _validate_settings(
    user_input: dict[str, Any],
) -> tuple[dict[str, int], dict[str, str]]:
    """Normalise and validate entry-level timings and confidence thresholds."""
    data = {
        CONF_ON_DELAY: int(user_input.get(CONF_ON_DELAY, DEFAULT_ON_DELAY)),
        CONF_HOLD_TIME: int(user_input.get(CONF_HOLD_TIME, DEFAULT_HOLD_TIME)),
        CONF_CONFIDENCE_TRIGGER_THRESHOLD: int(
            user_input.get(
                CONF_CONFIDENCE_TRIGGER_THRESHOLD,
                DEFAULT_CONFIDENCE_TRIGGER_THRESHOLD,
            )
        ),
        CONF_CONFIDENCE_HOLD_THRESHOLD: int(
            user_input.get(
                CONF_CONFIDENCE_HOLD_THRESHOLD,
                DEFAULT_CONFIDENCE_HOLD_THRESHOLD,
            )
        ),
    }
    errors: dict[str, str] = {}
    trigger_thr = data[CONF_CONFIDENCE_TRIGGER_THRESHOLD]
    hold_thr = data[CONF_CONFIDENCE_HOLD_THRESHOLD]
    if trigger_thr > 0 and hold_thr > trigger_thr:
        errors["base"] = "hold_above_trigger"
    return data, errors


def _normalise_stored_sources(raw_sources: list[Any]) -> list[dict[str, Any]]:
    """Ensure every stored source entry is a dict with a stable ``id``."""
    normalised: list[dict[str, Any]] = []
    used: set[str] = set()
    for item in raw_sources:
        if isinstance(item, str):
            source_id = make_source_id(item, used)
            normalised.append(serialize_entity_source(item, source_id=source_id))
            continue
        src = dict(item)
        raw_id = src.get(CONF_SOURCE_ID)
        if isinstance(raw_id, str) and raw_id and raw_id not in used:
            used.add(raw_id)
        else:
            src[CONF_SOURCE_ID] = make_source_id(
                str(src.get(CONF_ENTITY_ID, "source")), used
            )
        normalised.append(src)
    return normalised


def _merged_config(entry: ConfigEntry) -> dict[str, Any]:
    """Return the effective config dict for ``entry`` with normalised sources."""
    merged = {**entry.data, **entry.options}
    return {
        CONF_SOURCES: _normalise_stored_sources(list(merged.get(CONF_SOURCES, []))),
        CONF_ON_DELAY: int(merged.get(CONF_ON_DELAY, DEFAULT_ON_DELAY)),
        CONF_HOLD_TIME: int(merged.get(CONF_HOLD_TIME, DEFAULT_HOLD_TIME)),
        CONF_CONFIDENCE_TRIGGER_THRESHOLD: int(
            merged.get(
                CONF_CONFIDENCE_TRIGGER_THRESHOLD,
                DEFAULT_CONFIDENCE_TRIGGER_THRESHOLD,
            )
        ),
        CONF_CONFIDENCE_HOLD_THRESHOLD: int(
            merged.get(
                CONF_CONFIDENCE_HOLD_THRESHOLD,
                DEFAULT_CONFIDENCE_HOLD_THRESHOLD,
            )
        ),
    }


def _source_select_options(
    hass: HomeAssistant, sources: list[dict[str, Any]]
) -> list[SelectOptionDict]:
    """Build readable dropdown options for stored sources."""
    options: list[SelectOptionDict] = []
    for src in sources:
        source_id = str(src[CONF_SOURCE_ID])
        entity_id = str(src.get(CONF_ENTITY_ID, ""))
        name = src.get(CONF_NAME) or (
            default_entity_name(hass, entity_id) if entity_id else source_id
        )
        role = SourceRole(src.get(CONF_ROLE, SourceRole.TRIGGER_AND_HOLD))
        weight = int(src.get(CONF_WEIGHT, DEFAULT_WEIGHT_BY_ROLE[role]))
        label = f"{name} ({_ROLE_LABELS[role]}, {weight}%)"
        options.append(SelectOptionDict(value=source_id, label=label))
    return options


class BetterPresenceConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle initial setup and reconfigure flows."""

    VERSION = 2

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Create a new Better Presence room or zone sensor."""
        errors: dict[str, str] = {}
        if user_input is not None:
            title = (user_input.get(CONF_NAME) or NAME).strip() or NAME
            trigger_ids = list(
                dict.fromkeys(user_input.get(CONF_TRIGGER_SOURCES) or [])
            )
            hold_ids = list(dict.fromkeys(user_input.get(CONF_HOLD_SOURCES) or []))

            if not trigger_ids and not hold_ids:
                errors["base"] = "no_sources"
            elif set(trigger_ids) & set(hold_ids):
                errors["base"] = "duplicate_source"
            else:
                await self.async_set_unique_id(slugify(title) or DOMAIN)
                self._abort_if_unique_id_configured()

                used: set[str] = set()
                sources = [
                    serialize_entity_source(
                        entity_id,
                        role=SourceRole.TRIGGER_AND_HOLD,
                        source_id=make_source_id(entity_id, used),
                    )
                    for entity_id in trigger_ids
                ]
                sources.extend(
                    serialize_entity_source(
                        entity_id,
                        role=SourceRole.HOLD,
                        source_id=make_source_id(entity_id, used),
                    )
                    for entity_id in hold_ids
                )

                return self.async_create_entry(
                    title=title,
                    data={
                        CONF_SOURCES: sources,
                        CONF_ON_DELAY: int(
                            user_input.get(CONF_ON_DELAY, DEFAULT_ON_DELAY)
                        ),
                        CONF_HOLD_TIME: int(
                            user_input.get(CONF_HOLD_TIME, DEFAULT_HOLD_TIME)
                        ),
                        CONF_CONFIDENCE_TRIGGER_THRESHOLD: (
                            DEFAULT_CONFIDENCE_TRIGGER_THRESHOLD
                        ),
                        CONF_CONFIDENCE_HOLD_THRESHOLD: (
                            DEFAULT_CONFIDENCE_HOLD_THRESHOLD
                        ),
                    },
                )

        return self.async_show_form(
            step_id="user",
            data_schema=_user_schema(user_input or {}),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Update timings and confidence thresholds of an existing entry."""
        entry: ConfigEntry = self._get_reconfigure_entry()
        current = _merged_config(entry)
        errors: dict[str, str] = {}
        if user_input is not None:
            settings, errors = _validate_settings(user_input)
            if not errors:
                updated = {**current, **settings}
                return self.async_update_reload_and_abort(
                    entry,
                    data=updated,
                    options={},
                )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=_settings_schema(user_input or current),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow handler."""
        return BetterPresenceOptionsFlow()


class BetterPresenceOptionsFlow(OptionsFlow):
    """Menu-based options flow to manage sources, roles, weights and timings."""

    def __init__(self) -> None:
        """Initialise per-flow state."""
        self._editing_source_id: str | None = None

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the top-level configuration menu."""
        current = _merged_config(self.config_entry)
        menu_options = ["add_source", "edit_source"]
        if len(current[CONF_SOURCES]) > 1:
            menu_options.append("remove_source")
        menu_options.append("settings")
        return self.async_show_menu(
            step_id="init",
            menu_options=menu_options,
        )

    async def async_step_add_source(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Add a new presence source with role, weight and optional matching."""
        current = _merged_config(self.config_entry)
        errors: dict[str, str] = {}
        if user_input is not None:
            new_source, errors = _parse_source_submission(
                user_input,
                existing_sources=current[CONF_SOURCES],
            )
            if new_source is not None and not errors:
                updated = {
                    **current,
                    CONF_SOURCES: [*current[CONF_SOURCES], new_source],
                }
                return self.async_create_entry(data=updated)

        return self.async_show_form(
            step_id="add_source",
            data_schema=_source_detail_schema(user_input or {}),
            errors=errors,
        )

    async def async_step_edit_source(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose which configured source to edit."""
        current = _merged_config(self.config_entry)
        sources = current[CONF_SOURCES]
        if user_input is not None:
            self._editing_source_id = str(user_input[CONF_SOURCE_ID])
            return await self.async_step_edit_source_detail()

        options = _source_select_options(self.hass, sources)
        schema = probatio.Schema(
            {
                probatio.Required(CONF_SOURCE_ID): SelectSelector(
                    SelectSelectorConfig(
                        options=options,
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                )
            }
        )
        return self.async_show_form(step_id="edit_source", data_schema=schema)

    async def async_step_edit_source_detail(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Edit the selected source's role, weight and matching options."""
        current = _merged_config(self.config_entry)
        sources = current[CONF_SOURCES]
        target = next(
            (
                src
                for src in sources
                if src.get(CONF_SOURCE_ID) == self._editing_source_id
            ),
            None,
        )
        if target is None:
            return await self.async_step_init()

        errors: dict[str, str] = {}
        if user_input is not None:
            updated_source, errors = _parse_source_submission(
                user_input,
                existing_sources=sources,
                editing_source_id=self._editing_source_id,
            )
            if updated_source is not None and not errors:
                new_sources = [
                    updated_source
                    if src.get(CONF_SOURCE_ID) == self._editing_source_id
                    else src
                    for src in sources
                ]
                return self.async_create_entry(
                    data={**current, CONF_SOURCES: new_sources}
                )

        return self.async_show_form(
            step_id="edit_source_detail",
            data_schema=_source_detail_schema(user_input or target),
            errors=errors,
        )

    async def async_step_remove_source(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Remove one or more configured sources."""
        current = _merged_config(self.config_entry)
        sources = current[CONF_SOURCES]
        errors: dict[str, str] = {}
        if user_input is not None:
            to_remove = set(user_input.get(CONF_SOURCES) or [])
            remaining = [
                src for src in sources if src.get(CONF_SOURCE_ID) not in to_remove
            ]
            if not remaining:
                errors["base"] = "no_sources"
            else:
                return self.async_create_entry(
                    data={**current, CONF_SOURCES: remaining}
                )

        options = _source_select_options(self.hass, sources)
        schema = probatio.Schema(
            {
                probatio.Required(CONF_SOURCES, default=[]): SelectSelector(
                    SelectSelectorConfig(
                        options=options,
                        mode=SelectSelectorMode.LIST,
                        multiple=True,
                    )
                )
            }
        )
        return self.async_show_form(
            step_id="remove_source",
            data_schema=schema,
            errors=errors,
        )

    async def async_step_settings(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Update fusion timings and confidence thresholds."""
        current = _merged_config(self.config_entry)
        errors: dict[str, str] = {}
        if user_input is not None:
            settings, errors = _validate_settings(user_input)
            if not errors:
                return self.async_create_entry(data={**current, **settings})

        return self.async_show_form(
            step_id="settings",
            data_schema=_settings_schema(user_input or current),
            errors=errors,
        )
