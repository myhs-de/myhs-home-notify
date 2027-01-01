"""Tells other integrations that an alarm is going on, for example to stop the music."""
from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity

from .const import DOMAIN
from .sensor import NotifyStatus


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([AlarmActive(hass.data[DOMAIN][entry.entry_id])])


class AlarmActive(NotifyStatus, BinarySensorEntity):
    """On during burglary, smoke, gas or carbon monoxide until it is over or acknowledged."""
    _attr_icon = "mdi:alarm-light-outline"
    _attr_device_class = BinarySensorDeviceClass.SAFETY

    def __init__(self, profile):
        super().__init__(profile)
        self._attr_name = f"Home Notify {profile.entry.title} Alarm"
        # Adaptive Audio finds this entity by the end of its id.
        self._attr_unique_id = profile.entry.entry_id + "_alarm_active"

    @property
    def is_on(self):
        return any(
            r["event"]["category"] == "alarm" and not key.startswith("manual:test_")
            and not r.get("ack") and not r.get("condition_cleared")
            for key, r in self.profile.records.items())

    @property
    def state(self):
        return "on" if self.is_on else "off"

    @property
    def extra_state_attributes(self):
        return {"person": self.profile.person}
