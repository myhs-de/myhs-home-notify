"""A new message can also light lamps in a matching colour and be spoken."""
import asyncio
import json
import logging
from urllib.parse import quote

from homeassistant.util import dt as dt_util

from .rules import CRITICAL
from .custom_audio import audio_reference
from .speech import event_speech

_LOGGER = logging.getLogger(__name__)

COLORS = {"water": (0, 60, 255), "alarm": (255, 0, 0), "doorbell": (255, 255, 255),
          "windows": (255, 110, 0), "doors": (255, 110, 0), "finished": (0, 255, 60),
          "energy": (255, 200, 0), "outdoor": (0, 200, 120), "weather": (90, 160, 255),
          "reminder": (255, 0, 140), "battery": (170, 0, 255)}
FLASHES = 3
PRESENT_MINUTES = 3  # a motion sensor may report "empty" while somebody sits still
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

    def guest_mode_active(self):
        entity_id = self.settings["guest_mode_entity"]
        state = self.hass.states.get(entity_id) if entity_id else None
        return state is not None and state.state == "on"

    def guest_targets(self, targets):
        """Mute only the physical output devices in the selected guest rooms."""
        areas = self.settings["guest_areas"]
        if not areas or not self.guest_mode_active():
            return list(targets)
        allowed = []
        for entity_id in targets:
            state = self.hass.states.get(entity_id)
            if state is not None and self.info(state).area_id not in areas:
                allowed.append(entity_id)
        return allowed

    def greeting_speakers(self, category):
        """Specific speakers for greetings override the normal output and presence routing."""
        return self.settings.get(f"{category}_speakers", []) if category in {"morning", "goodnight"} else []

    def configured_speakers(self, category):
        return self.greeting_speakers(category) or self.settings["speakers"]

    def alarm_target(self, event):
        # Samples and manually sent messages must never operate a real siren.
        target = self.settings.get("alarm_trigger_entity", "")
        if event.category != "alarm" or event.key.startswith("manual:") or not target:
            return ""
        state = self.hass.states.get(target)
        if state is None or state.state in {"unavailable", "unknown"}:
            return ""
        return target if self.guest_targets([target]) else ""

    def voice_configured(self, category):
        return bool(self.configured_speakers(category) and
                    (self.settings["tts_entity"] or audio_reference(self.settings, category)))

    async def activate_alarm(self, target):
        state = self.hass.states.get(target)
        if state and state.state == "off" and self.guest_targets([target]):
            await self.call(target.split(".", 1)[0], "turn_on", {"entity_id": target})

    def signal_event(self, event):
        s = self.settings
        lamps = (self.guest_targets(s["signal_lights"])
                 if not event.speech_only and event.category in s["light_categories"] else [])
        audible = event.category in s["speak_categories"]
        target = self.alarm_target(event) if audible else ""
        if target:
            # An explicitly selected physical alarm also works when nobody is at home.
            self.hass.async_create_task(self.activate_alarm(target))
        speak = audible and not target and self.voice_configured(event.category)
        if (lamps or speak) and not self.nobody_home():
            self.hass.async_create_task(self.send_signal(event, lamps, speak))

    async def call(self, domain, service, data):
        try:
            await self.hass.services.async_call(domain, service, data, blocking=True)
        except Exception as error:  # a missing lamp or speaker must not stop the notification
            _LOGGER.warning("%s.%s fehlgeschlagen: %s", domain, service, error)

    def speakers_for(self, category):
        """Of the selected speakers those where somebody is; all of them for water and alarm
        and whenever no presence is detected near any of them."""
        selected = self.guest_targets(self.configured_speakers(category))
        selected = [e for e in selected
                    if getattr(self.hass.states.get(e), "state", None) != "unavailable"]
        if (self.greeting_speakers(category) or not self.settings["announce_presence"]
                or category in CRITICAL | {"doorbell"}):
            return selected
        now = dt_util.utcnow().timestamp()
        occupied = []
        for entity_id in selected:
            state = self.hass.states.get(entity_id)
            empty = None if state is None else self.empty_minutes(self.info(state).area_id, now)
            if empty is not None and empty < PRESENT_MINUTES:
                occupied.append(entity_id)
        return occupied or selected

    def tts_engine(self):
        component = self.hass.data.get("entity_components", {}).get("tts")
        return component.get_entity(self.settings["tts_entity"]) if component else None

    def tts_language(self):
        """The messages are German. A service set to another language is asked for German."""
        entity = self.tts_engine()
        if str(getattr(entity, "default_language", None) or "de").lower().startswith("de"):
            return None
        german = [x for x in getattr(entity, "supported_languages", None) or [] if x.lower().startswith("de")]
        return next((x for x in german if x.lower().replace("_", "-") in {"de-de", "de"}),
                    german[0] if german else None)

    def tts_supports(self):
        """Options which the chosen TTS service accepts; an unknown one would stop the announcement."""
        return set(getattr(self.tts_engine(), "supported_options", None) or [])

    def tts_options(self):
        supported, options = self.tts_supports(), {}
        if self.settings["tts_voice"] and "voice" in supported:
            options["voice"] = self.settings["tts_voice"]
        if self.settings["tts_speed"] != 100 and "speed" in supported:
            options["speed"] = self.settings["tts_speed"] / 100
        return options

    def speech_url(self, text):
        url = f"media-source://tts/{self.settings['tts_entity']}?message={quote(text)}"
        language = self.tts_language()
        if language:
            url += "&language=" + quote(language)
        options = self.tts_options()
        return url + "&tts_options=" + quote(json.dumps(options)) if options else url

    def volume_for(self, speaker):
        """The set volume is a minimum: louder music gets an equally loud announcement."""
        wanted = int(self.settings["announce_volume"])
        level = getattr(self.hass.states.get(speaker), "attributes", {}).get("volume_level")
        return max(wanted, round(level * 100)) if wanted and level else wanted

    async def play(self, speakers, url):
        """Announce on top of the music; the speaker goes back to it afterwards."""
        calls = []
        for speaker in self.guest_targets(speakers):  # one speaker per call, even if one fails
            data = {"entity_id": speaker, "media_content_id": url, "media_content_type": "music", "announce": True}
            volume = self.volume_for(speaker)
            if volume:
                data["extra"] = {"volume": volume}
            calls.append(self.call("media_player", "play_media", data))
        await asyncio.gather(*calls)

    async def announce(self, event):
        # One announcement after the other, so that none cuts off the one before.
        async with self.speak_lock:
            speakers = self.speakers_for(event.category)
            if not speakers:
                return
            audio = audio_reference(self.settings, event.category)
            if audio:
                await self.play(speakers, audio)
                await pause(self.settings.get(event.category + "_audio_seconds", 5))
                return
            if not self.settings["tts_entity"]:
                return
            if (self.settings["gong"] and
                    (event.category not in {"morning", "goodnight"} or self.settings[f"{event.category}_gong"])):
                sound, seconds = ((GONG, GONG_SECONDS) if event.category == "doorbell"
                                  else (TONE, TONE_SECONDS))
                await self.play(speakers, sound)
                await pause(seconds)
            text = event_speech(event, self.settings)
            await self.play(speakers, self.speech_url(text))
            # Roughly the time it takes to say the sentence.
            await pause(len(text) / 13 * 100 / self.settings["tts_speed"] + 1)

    async def send_signal(self, event, lamps, speak):
        if speak:
            self.hass.async_create_task(self.announce(event))
        # One after the other, so that the old state of a lamp is never a signal colour.
        async with self.signal_lock:
            before = [state for state in map(self.hass.states.get, self.guest_targets(lamps))
                      if state is not None and state.state in {"on", "off"}]
            if not before:
                return
            ids = [state.entity_id for state in before]
            colour = {"entity_id": ids, "rgb_color": list(COLORS.get(event.category, (255, 255, 255))),
                      "brightness_pct": 100}
            self.flashing.update(ids)
            try:
                if event.category in CRITICAL | {"doorbell"}:
                    for _ in range(FLASHES):
                        active = self.guest_targets(ids)
                        if not active:
                            break
                        await self.call("light", "turn_on", {**colour, "entity_id": active})
                        await pause(0.7)
                        active = self.guest_targets(active)
                        if active:
                            await self.call("light", "turn_off", {"entity_id": active})
                        await pause(0.5)
                active = self.guest_targets(ids)
                if active:
                    await self.call("light", "turn_on", {**colour, "entity_id": active})
                    await pause(self.settings["signal_seconds"])
            finally:
                for state in before:
                    if state.state == "on":
                        await self.call("light", "turn_on", restore_data(state))
                    else:
                        await self.call("light", "turn_off", {"entity_id": state.entity_id})
                self.flashing.difference_update(ids)
