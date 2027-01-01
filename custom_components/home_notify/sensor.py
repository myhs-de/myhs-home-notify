"""Visible per-person active event count and recent delivery requests."""
from homeassistant.components.sensor import SensorEntity
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.core import callback
from homeassistant.util import slugify
from .const import DOMAIN

async def async_setup_entry(hass, entry, async_add_entities):
    profile = hass.data[DOMAIN][entry.entry_id]
    entities = [NotifyStatus(profile)]
    if profile.settings["call_monitor"] and profile.settings["call_log"]:
        entities.append(CallList(profile))
    async_add_entities(entities)

class NotifyStatus(SensorEntity):
    _attr_should_poll = False
    _attr_icon = "mdi:bell-outline"

    def __init__(self, profile):
        self.profile = profile
        self._attr_name = f"Adaptive Notification {profile.entry.title}"
        # The entity id keeps the former name, so dashboards and automations stay valid.
        self.entity_id = f"sensor.home_notify_{slugify(profile.entry.title)}"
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
                 "destinations": len(r["channels"]), "acknowledged": bool(r.get("ack"))}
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


class CallList(NotifyStatus):
    """Opt-in, local call list; state is the last event and attributes hold the last 20."""
    _attr_icon = "mdi:phone-log"

    def __init__(self, profile):
        super().__init__(profile)
        self._attr_name = f"Adaptive Notification {profile.entry.title} Anrufliste"
        # The entity id keeps the former name, so dashboards and automations stay valid.
        self.entity_id = f"sensor.home_notify_{slugify(profile.entry.title)}_anrufliste"
        self._attr_unique_id = profile.entry.entry_id + "_call_list"

    @property
    def native_value(self):
        from .call_history import display
        return display(self.profile.call_history[-1] if self.profile.call_history else None)[:255]

    @property
    def extra_state_attributes(self):
        return {"person": self.profile.person, "calls": self.profile.call_history[-20:]}
