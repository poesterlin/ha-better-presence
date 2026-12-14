"""Presence source driven by service calls or automations.

Not implemented yet: this is the extension point for a manual override or for
another integration that wants to push a state into the fusion without owning an
entity.
"""

from __future__ import annotations

from .base import PresenceSource


class ManualPresenceSource(PresenceSource):
    """Presence source that is set explicitly.

    To finish this source type:

    1. Register ``better_presence.mark_present`` / ``mark_absent`` services in
       the integration's ``async_setup``.
    2. Route the calls to the matching manager/source, update ``self._active``,
       ``self.last_active`` and call ``self._notify()``.
    3. Optionally expire the override after a timeout with
       ``homeassistant.helpers.event.async_call_later``.
    """

    @property
    def is_active(self) -> bool:
        """Return whether the source was marked present."""
        return False

    async def async_start(self) -> None:
        """Start accepting manual updates."""
        raise NotImplementedError("Manual presence sources are not implemented yet")
