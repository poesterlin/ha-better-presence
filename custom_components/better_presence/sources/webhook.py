"""Presence source fed by a webhook push.

Not implemented yet: this is the extension point for devices that cannot be
polled, for example a BLE beacon bridge that POSTs a "saw beacon X" event.
"""

from __future__ import annotations

from .base import PresenceSource


class WebhookPresenceSource(PresenceSource):
    """Presence source that owns a Home Assistant webhook id.

    To finish this source type:

    1. Register a webhook in ``async_start`` with
       ``hass.components.webhook.async_register`` and remember its id.
    2. Mark the source active on every push, store the arrival time in
       ``self.last_active`` and call ``self._notify()``.
    3. Presence from a push is time based: the source should go inactive after
       its own timeout, for example with
       ``homeassistant.helpers.event.async_call_later``. The manager's hold
       time is a separate, coarser debounce.
    4. Unregister the webhook in ``stop``.
    """

    @property
    def is_active(self) -> bool:
        """Return whether a push marked this source present."""
        return False

    async def async_start(self) -> None:
        """Register the webhook."""
        raise NotImplementedError("Webhook presence sources are not implemented yet")
