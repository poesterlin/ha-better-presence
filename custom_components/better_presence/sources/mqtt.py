"""Presence source fed by an MQTT topic.

Not implemented yet: this is the extension point for ESPresense, ESPHome room
presence and any other MQTT publisher.
"""

from __future__ import annotations

from .base import PresenceSource


class MqttPresenceSource(PresenceSource):
    """Presence source subscribing to an MQTT topic.

    To finish this source type:

    1. Add ``CONF_TOPIC``, ``CONF_PAYLOAD_ON`` and ``CONF_PAYLOAD_OFF`` to
       ``const.py``.
    2. Add an ``mqtt`` branch to the source picker in ``config_flow.py`` that
       stores those options in the source's ``options`` dict.
    3. Subscribe with ``homeassistant.components.mqtt.async_subscribe`` in
       ``async_start``, keep the returned unsubscribe callback and call it in
       ``stop``. Call ``self._notify()`` from the message handler.
    4. Keep the payload comparison in one place so it can be unit tested.
    """

    @property
    def is_active(self) -> bool:
        """Return whether the topic currently reports presence."""
        return False

    async def async_start(self) -> None:
        """Start the MQTT subscription."""
        raise NotImplementedError("MQTT presence sources are not implemented yet")
