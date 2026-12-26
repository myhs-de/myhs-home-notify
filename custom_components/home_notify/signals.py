"""A new message can also light lamps in a matching colour and be spoken."""
import asyncio
import logging

from .rules import CRITICAL
from .speech import spoken

_LOGGER = logging.getLogger(__name__)

COLORS = {"water": (0, 60, 255), "alarm": (255, 0, 0), "doorbell": (0, 220, 255),
          "windows": (255, 110, 0), "doors": (255, 110, 0), "finished": (0, 255, 60),
          "energy": (255, 200, 0), "outdoor": (0, 200, 120), "weather": (90, 160, 255),
          "reminder": (255, 0, 140), "battery": (170, 0, 255)}
FLASHES = 3
GONG = "/home_notify/sounds/gong.wav"
GONG_SECONDS = 2
TONE = "/home_notify/sounds/hinweis.wav"
TONE_SECONDS = 1


async def pause(seconds):
    await asyncio.sleep(seconds)


def restore_data(state):
    """Service data which brings a lamp back to how it was."""
    a = state.attributes
    data = {"entity_id": state.entity_id}
    if a.get("brightness") is not None:
        data["brightness"] = a["brightness"]
    if a.get("color_mode") == "color_temp" and a.get("color_temp_kelvin"):
        data["color_temp_kelvin"] = a["color_temp_kelvin"]
    elif a.get("color_mode") in {"hs", "rgb", "rgbw", "rgbww", "xy"} and a.get("hs_color"):
        data["hs_color"] = list(a["hs_color"])
    return data


class Signals:
    """Mixed into Profile."""

    def signal_event(self, event):
        s = self.settings
        lamps = s["signal_lights"] if event.category in s["light_categories"] else []
        speak = bool(s["speakers"] and s["tts_entity"]) and event.category in s["speak_categories"]
        if (lamps or speak) and not self.nobody_home():
            self.hass.async_create_task(self.send_signal(event, lamps, speak))

    async def call(self, domain, service, data):
        try:
            await self.hass.services.async_call(domain, service, data, blocking=True)
        except Exception as error:  # a missing lamp or speaker must not stop the notification
            _LOGGER.warning("%s.%s fehlgeschlagen: %s", domain, service, error)

    async def send_signal(self, event, lamps, speak):
        # One after the other, so that the old state of a lamp is never a signal colour.
        async with self.signal_lock:
            if speak:
                text = spoken(event.title, event.message)
                if self.settings["gong"]:
                    sound, seconds = ((GONG, GONG_SECONDS) if event.category == "doorbell"
                                      else (TONE, TONE_SECONDS))
                    await self.call("media_player", "play_media", {
                        "entity_id": self.settings["speakers"], "media_content_id": sound,
                        "media_content_type": "music", "announce": True})
                    await pause(seconds)
                await self.call("tts", "speak", {"entity_id": self.settings["tts_entity"],
                                                 "media_player_entity_id": self.settings["speakers"],
                                                 "message": text})
            before = [state for state in map(self.hass.states.get, lamps)
                      if state is not None and state.state in {"on", "off"}]
            if not before:
                return
            ids = [state.entity_id for state in before]
            colour = {"entity_id": ids, "rgb_color": list(COLORS.get(event.category, (255, 255, 255))),
                      "brightness_pct": 100}
            self.flashing.update(ids)
            try:
                if event.category in CRITICAL:
                    for _ in range(FLASHES):
                        await self.call("light", "turn_on", colour)
                        await pause(0.7)
                        await self.call("light", "turn_off", {"entity_id": ids})
                        await pause(0.5)
                await self.call("light", "turn_on", colour)
                await pause(self.settings["signal_seconds"])
            finally:
                for state in before:
                    if state.state == "on":
                        await self.call("light", "turn_on", restore_data(state))
                    else:
                        await self.call("light", "turn_off", {"entity_id": state.entity_id})
                self.flashing.difference_update(ids)
