"""Pytest configuration and shared fixtures for Better Presence."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from typing import Any

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.util import slugify
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.better_presence.const import (
    CONF_CONFIDENCE_HOLD_THRESHOLD,
    CONF_CONFIDENCE_TRIGGER_THRESHOLD,
    CONF_HOLD_TIME,
    CONF_NAME,
    CONF_ON_DELAY,
    CONF_SOURCES,
    DEFAULT_CONFIDENCE_HOLD_THRESHOLD,
    DEFAULT_CONFIDENCE_TRIGGER_THRESHOLD,
    DOMAIN,
)
from custom_components.better_presence.sources import (
    make_source_id,
    serialize_entity_source,
)

pytest_plugins = "pytest_homeassistant_custom_component"

SetupPresence = Callable[..., Awaitable[MockConfigEntry]]


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Enable loading custom integrations in every test."""
    yield


def _normalise_fixture_sources(
    sources: Sequence[str | dict[str, Any]],
) -> list[dict[str, Any]]:
    """Allow tests to pass either entity_id strings or full source dicts."""
    normalised: list[dict[str, Any]] = []
    used: set[str] = set()
    for item in sources:
        if isinstance(item, str):
            normalised.append(
                serialize_entity_source(item, source_id=make_source_id(item, used))
            )
        else:
            src = dict(item)
            if "id" not in src:
                src["id"] = make_source_id(str(src.get("entity_id", "source")), used)
            else:
                used.add(str(src["id"]))
            normalised.append(src)
    return normalised


@pytest.fixture
def setup_presence(hass: HomeAssistant) -> SetupPresence:
    """Return a helper that creates and sets up a config entry."""

    async def _setup(
        sources: Sequence[str | dict[str, Any]],
        *,
        on_delay: int = 0,
        hold_time: int = 120,
        confidence_trigger_threshold: int = DEFAULT_CONFIDENCE_TRIGGER_THRESHOLD,
        confidence_hold_threshold: int = DEFAULT_CONFIDENCE_HOLD_THRESHOLD,
        title: str = "Better Presence",
        options: dict[str, Any] | None = None,
        version: int = 2,
    ) -> MockConfigEntry:
        stored_sources = (
            list(sources) if version == 1 else _normalise_fixture_sources(sources)
        )
        entry = MockConfigEntry(
            domain=DOMAIN,
            title=title,
            unique_id=slugify(title) or DOMAIN,
            version=version,
            data={
                CONF_NAME: title,
                CONF_SOURCES: stored_sources,
                CONF_ON_DELAY: on_delay,
                CONF_HOLD_TIME: hold_time,
                CONF_CONFIDENCE_TRIGGER_THRESHOLD: confidence_trigger_threshold,
                CONF_CONFIDENCE_HOLD_THRESHOLD: confidence_hold_threshold,
            },
            options=options or {},
        )
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        return entry

    return _setup
