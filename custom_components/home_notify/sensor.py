"""Visible per-person active event count and recent delivery requests."""
from homeassistant.components.sensor import SensorEntity
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.core import callback
from .const import DOMAIN

async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([NotifyStatus(hass.data[DOMAIN][entry.entry_id])])

class NotifyStatus(SensorEntity):
    _attr_should_poll = False
    _attr_icon = "mdi:bell-outline"

    def __init__(self, profile):
        self.profile = profile
        self._attr_name = f"Home Notify {profile.entry.title}"
        self._attr_unique_id = profile.entry.entry_id + "_status"

    @property
    def native_value(self):
        return self.profile.active_count

    @property
    def extra_state_attributes(self):
        return {
            "person": self.profile.person,
            "active_events": [
                {"event_id": k, "title": r["event"]["title"],
                 "destinations": len(r["channels"])}
                for k, r in self.profile.records.items() if r["channels"]
            ],
            "history": self.profile.history[-20:],
        }

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(async_dispatcher_connect(self.hass, self.profile.signal, self._changed))

    @callback
    def _changed(self):
        self.async_write_ha_state()
