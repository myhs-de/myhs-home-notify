"""A new message can also light lamps in a matching colour and be spoken."""
import asyncio
from datetime import time as clock_time
from contextlib import asynccontextmanager
import json
import logging
from io import BytesIO
import wave
from urllib.parse import quote

from homeassistant.util import dt as dt_util

from .rules import CRITICAL
from .custom_audio import AUDIO_CATEGORIES, DANGER_KINDS, audio_kind, audio_reference
from .speech import event_speech
from .light_restore import restore_data, capture, pause_adaptive, restore, light_targets

_LOGGER = logging.getLogger(__name__)

COLORS = {"water": (0, 60, 255), "alarm": (255, 0, 0), "doorbell": (255, 255, 255),
          "windows": (255, 110, 0), "doors": (255, 110, 0), "finished": (0, 255, 60),
          "energy": (255, 200, 0), "outdoor": (0, 200, 120), "weather": (90, 160, 255),
          "reminder": (255, 0, 140), "battery": (170, 0, 255),
          "morning": (255, 200, 80), "goodnight": (120, 80, 255)}
FLASHES = 3
CLAIMS = "home_notify_claims"  # shared by all profiles
CLAIM_SECONDS = 600  # one scan apart, or a little later because of other waiting times
CLAIM_SECONDS_CRITICAL = 120
CLAIM_SECONDS_SHORT = 30  # may soon happen again
CAN_ANNOUNCE = 512 | 1048576  # media player features: play media and announce
SEEN_IN_ROOM = {"windows", "doors", "energy"}  # whoever is in the room sees it
PRESENT_MINUTES = 3  # a motion sensor may report "empty" while somebody sits still
GONG = "/home_notify/sounds/gong.wav"
GONG_SECONDS = 2
TONE = "/home_notify/sounds/hinweis.wav"
TONE_SECONDS = 1


def presence_mode(value):
    """"all", "prefer" or "strict"; up to 0.26 this setting was a switch."""
    if value is False:
        return "all"
    return value if value in {"all", "strict"} else "prefer"


async def pause(seconds):
    await asyncio.sleep(seconds)


def audio_seconds(extension, content):
    """Measure prepared TTS audio instead of relying on character count."""
    try:
        if extension.lower().lstrip(".") == "wav":
            with wave.open(BytesIO(content), "rb") as wav:
                return wav.getnframes() / wav.getframerate()
        from mutagen import File
        info = File(BytesIO(content))
        return float(info.info.length) if info and info.info else None
    except Exception:
        return None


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
        if category == "calls":
            return self.call_speakers()
        return self.settings.get(f"{category}_speakers", []) if category in {"morning", "goodnight"} else []

    def configured_speakers(self, category):
        if category == "calls" and (self.settings["call_speakers"] or self.settings["call_extra_speakers"]):
            return self.call_speakers()
        return self.settings.get(category + "_speakers") or self.greeting_speakers(category) or self.settings["speakers"]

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

    def sound_time(self, kind):
        """Whether this alarm may be heard now. Equal times: always."""
        if kind not in AUDIO_CATEGORIES:
            return True
        start, end = (clock_time.fromisoformat(self.settings[f"{kind}_audio_{k}"]) for k in ("start", "end"))
        now = dt_util.now().time().replace(tzinfo=None)
        if start == end:
            return True
        return start <= now < end if start < end else now >= start or now < end

    def silent_lamps(self, kind):
        """Lamps replacing the sound of an alarm outside its period."""
        if not self.settings["silent_alarm"] or self.sound_time(kind):
            return []
        return self.guest_targets(self.settings["silent_alarm_lights"] or self.settings["signal_lights"])

    async def activate_alarm(self, target):
        state = self.hass.states.get(target)
        if state and state.state == "off" and self.guest_targets([target]):
            await self.call(target.split(".", 1)[0], "turn_on", {"entity_id": target})

    def signal_event(self, event, only=None):
        """All outputs of an event; `only` names those of one step of a burglar alarm."""
        s = self.settings
        if only is None and self.staged(event):
            self.start_stages(event)
            only = self.loud_outputs(event)
            if not only:
                return
        lamps = (self.guest_targets(s["signal_lights"])
                 if event.category in s["light_categories"] and (only is None or "light" in only) else [])
        audible = event.category in s["speak_categories"] and (only is None or "sound" in only)
        target = self.alarm_target(event) if audible and only is None else ""
        if target:
            # An explicitly selected physical alarm also works when nobody is at home.
            self.hass.async_create_task(self.activate_alarm(target))
        speak = audible and self.voice_configured(audio_kind(event)) and self.sound_time(audio_kind(event))
        seconds = None
        silent = self.silent_lamps(audio_kind(event)) if audible else []
        if silent:
            lamps, seconds = list(dict.fromkeys([*lamps, *silent])), self.settings["silent_alarm_seconds"]
        if (lamps or speak) and (event.category in CRITICAL or not self.nobody_home()):
            token = (event.key, *sorted(only or ()))
            if event.category in CRITICAL and token in self.signal_inflight:
                return
            task = self.hass.async_create_task(self.send_signal(event, lamps, speak, seconds))
            if task is not None:
                self.signal_tasks.add(task)
                task.add_done_callback(self.signal_tasks.discard)
                if event.category in CRITICAL:
                    self.signal_inflight.add(token)
                    task.add_done_callback(lambda _: self.signal_inflight.discard(token))

    async def call(self, domain, service, data):
        try:
            await self.hass.services.async_call(domain, service, data, blocking=True)
            return True
        except Exception as error:  # a missing lamp or speaker must not stop the notification
            _LOGGER.warning("%s.%s fehlgeschlagen: %s", domain, service, error)
            return False

    def reachable_speakers(self, selected):
        """Available speakers; a missing one is replaced by another speaker in its room.

        Also looks into speaker groups, which stay available while a single member is missing."""
        def available(state):
            return state is not None and state.state not in {"unknown", "unavailable"}

        result = [e for e in selected if available(self.hass.states.get(e))]
        if not self.settings["speaker_fallback"]:
            return result
        single = []
        for entity_id in selected:
            members = getattr(self.hass.states.get(entity_id), "attributes", {}).get("entity_id")
            single += members if isinstance(members, (list, tuple)) else [entity_id]
        states = [s for s in map(self.hass.states.get, dict.fromkeys(single)) if s is not None]
        missing = [s for s in states if not available(s)]
        if not missing:
            return result
        covered = {self.info(s).area_id for s in states if available(s)}
        for state in missing:
            info = self.info(state)
            if not info.area_id or info.area_id in covered:
                continue  # no room known, or somebody there hears another selected speaker
            others = []
            for other in self.hass.states.async_all("media_player"):
                a = other.attributes
                if (other.entity_id in single or not available(other) or other.state in {"off", "standby"}
                        or isinstance(a.get("entity_id"), (list, tuple)) or a.get("device_class") == "tv"
                        or int(a.get("supported_features") or 0) & CAN_ANNOUNCE != CAN_ANNOUNCE
                        or other.entity_id in self.settings["exclude_entities"]):
                    continue
                found = self.info(other)
                if found.area_id == info.area_id:
                    others.append((found.platform != info.platform, other.entity_id))
            if others:
                result.append(min(others)[1])
                covered.add(info.area_id)
        return list(dict.fromkeys(result))

    def claim(self, event, content, places):
        """Places not yet served by another profile with the same message; they are taken at once.

        Only other profiles count, so repetitions of one profile still work."""
        if event.key.startswith("manual:test_"):
            return set(places)
        now = dt_util.utcnow().timestamp()
        claims = self.hass.data.setdefault(CLAIMS, {})
        for old in [k for k, (_, at) in claims.items() if now - at > CLAIM_SECONDS]:
            del claims[old]
        # Ordinary messages are the same by their key, free announcements by their content.
        same = (event.key, content if event.key == "manual:announce" else "")
        limit = (CLAIM_SECONDS_CRITICAL if event.category in CRITICAL
                 else CLAIM_SECONDS_SHORT if event.category in {"doorbell", "calls", "wake_alarm"} else CLAIM_SECONDS)
        free = set()
        for place in places:
            owner, at = claims.get((same, place), (None, 0))
            if owner is None or owner == self.entry.entry_id or now - at > limit:
                claims[(same, place)] = (self.entry.entry_id, now)
                free.add(place)
        return free

    def release(self, event):
        """Nothing was played: leave it to another profile."""
        claims = self.hass.data.get(CLAIMS, {})
        for key in [k for k, (owner, _) in claims.items() if k[0][0] == event.key and owner == self.entry.entry_id
                    and not k[1].startswith("light.")]:
            del claims[key]

    def single_speakers(self, entity_id):
        members = getattr(self.hass.states.get(entity_id), "attributes", {}).get("entity_id")
        return list(members) if isinstance(members, (list, tuple)) else [entity_id]

    def unclaimed_speakers(self, event, content, speakers):
        """Leave out rooms in which another profile already says the same.

        A group of which only some rooms are left is split into its members."""
        rooms = {}
        for entity_id in speakers:
            for single in self.single_speakers(entity_id):
                state = self.hass.states.get(single)
                rooms[single] = (self.info(state).area_id if state is not None else "") or single
        free = self.claim(event, content, dict.fromkeys(rooms.values()))
        result = []
        for entity_id in speakers:
            members = self.single_speakers(entity_id)
            left = [m for m in members if rooms[m] in free]
            result += [entity_id] if len(left) == len(members) else [
                m for m in left if self.hass.states.get(m) is not None
                and self.hass.states.get(m).state not in {"unknown", "unavailable"}]
        return list(dict.fromkeys(result))

    def room_occupied(self, area_id, now):
        empty = self.empty_minutes(area_id, now)
        return empty is not None and empty < PRESENT_MINUTES

    def speakers_for(self, category):
        return self.announce_route(category)[0]

    def announce_route(self, category, room=""):
        """Speakers for an announcement, and whether it should wait.

        Dangers, doorbell, alarm clock and own speakers of a category: always all of them.
        Otherwise where somebody is, never in the room the message is about. It waits while
        somebody is only in that room: they see it themselves until they leave.
        Without any presence "prefer" uses the remaining speakers and "strict" none."""
        configured = self.configured_speakers(category)
        selected = list(configured) if category in DANGER_KINDS else self.guest_targets(configured)
        selected = self.reachable_speakers(selected)
        mode = presence_mode(self.settings["announce_presence"])
        if (self.settings.get(category + "_speakers") or self.greeting_speakers(category) or mode == "all"
                or category in DANGER_KINDS | {"doorbell", "wake_alarm"}):
            return selected, False
        now = dt_util.utcnow().timestamp()
        occupied, others = [], []
        for entity_id in selected:
            state = self.hass.states.get(entity_id)
            area_id = self.info(state).area_id
            if room and area_id == room:
                continue
            others.append(entity_id)
            if self.room_occupied(area_id, now):
                occupied.append(entity_id)
        if occupied:
            return occupied, False
        if room and self.room_occupied(room, now):
            return [], True
        return ([] if mode == "strict" else others), False

    def event_route(self, event):
        return self.announce_route(audio_kind(event), event.area if event.category in SEEN_IN_ROOM else "")

    def release_waiting(self, current):
        """Speak a held back message once its room was left and the cause still exists."""
        changed = False
        for key, rec in self.records.items():
            if not rec.get("speech_waiting"):
                continue
            event = current.get(key)
            if event is None:
                if key not in current:  # closed or switched off in the meantime
                    rec.pop("speech_waiting")
                    changed = True
                continue
            if (self.muted_now(key) or self.unwanted(event) or self.ignored(key) or self.quiet(event.category)
                    or self.absent(event.category) or self.nobody_home()
                    or event.category not in self.settings["speak_categories"]
                    or not self.voice_configured(audio_kind(event)) or not self.event_route(event)[0]):
                continue
            rec.pop("speech_waiting")
            changed = True
            self.queue_output_test(self.announce(event))
        return changed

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

    def volume_for(self, speaker, wanted=None):
        """The set volume is a minimum: louder music gets an equally loud announcement or alarm."""
        wanted = int(self.settings["announce_volume"] if wanted is None else wanted)
        state = self.hass.states.get(speaker)
        attributes = getattr(state, "attributes", {})
        level = attributes.get("volume_level")
        if not wanted or not level or state.state != "playing" or attributes.get("is_volume_muted"):
            return wanted
        return max(wanted, round(level * 100))

    async def play(self, speakers, url, volume_override=None, critical=False):
        """One announce command per volume bucket, sent concurrently to Sonos."""
        volumes = {}
        for speaker in dict.fromkeys(speakers if critical else self.guest_targets(speakers)):
            volumes.setdefault(self.volume_for(speaker, volume_override), []).append(speaker)
        calls = []
        for volume, targets in volumes.items():
            data = {"entity_id": targets[0] if len(targets) == 1 else targets,
                    "media_content_id": url, "media_content_type": "music", "announce": True}
            if volume:
                data["extra"] = {"volume": volume}
            calls.append(self.call("media_player", "play_media", data))
        return any(await asyncio.gather(*calls)) if calls else False

    async def prepare_speech(self, url, text, speakers, measure):
        """Pre-generate TTS before the gong so all Sonos requests use cached audio."""
        estimate = len(text) / 13 * 100 / self.settings["tts_speed"] + 1
        if not self.tts_engine():
            return estimate
        if not measure and len(speakers) < 2:
            return estimate
        try:
            from homeassistant.components.tts import async_get_media_source_audio
            extension, content = await asyncio.wait_for(async_get_media_source_audio(self.hass, url.removeprefix("media-source://tts/")), timeout=20)
            duration = await self.hass.async_add_executor_job(audio_seconds, extension, content)
            return duration + 0.3 if duration and 0 < duration <= 600 else estimate
        except Exception as error:
            _LOGGER.debug("TTS-Vorbereitung nicht verfügbar: %s", error)
            return estimate

    def is_real_critical(self, event):
        return event.category in CRITICAL and not event.key.startswith("manual:test_")

    @asynccontextmanager
    async def announcement_slot(self, event):
        # Long custom tones must not block submission of a real danger alert.
        # Sonos handles the actual AudioClip arbitration; do not interrupt the main stream.
        if self.is_real_critical(event):
            self.critical_audio_active += 1
            self.critical_audio_idle.clear()
            try:
                yield
            finally:
                self.critical_audio_active -= 1
                if not self.critical_audio_active:
                    self.critical_audio_idle.set()
        else:
            async with self.speak_lock:
                await self.critical_audio_idle.wait()
                yield

    async def announce(self, event, ready=None, measure=False, speaker_override=None, gong_override=None, audio_override=None, volume_override=None, kind_override=""):
        """Serialize announcements; signal light starts only when playback is ready."""
        def started():
            if ready is not None:
                ready.set()
        try:
            async with self.announcement_slot(event):
                # Quittierte oder bereits behobene Alarme nicht aus einer Warteschlange erneut abspielen.
                if event.category in CRITICAL and not event.key.startswith("manual:test_") and not kind_override:
                    rec = self.records.get(event.key)
                    if not rec or rec.get("ack") or rec.get("condition_cleared") or not rec.get("signalled"):
                        return False
                kind = kind_override or audio_kind(event)
                if volume_override is None and kind in AUDIO_CATEGORIES:
                    volume_override = self.settings[kind + "_audio_volume"]
                elif volume_override is None and kind == "calls":
                    volume_override = self.settings["call_volume"]
                if event.category == "calls":
                    current = self.hass.states.get(self.settings["call_monitor"])
                    if (not event.key.startswith("manual:test_") and (not current or current.state != "ringing")) or not self.call_output_allowed():
                        return False
                if speaker_override is None:
                    speakers, waiting = self.event_route(event)
                    rec = self.records.get(event.key)
                    if waiting and rec and not rec.get("condition_cleared"):
                        rec["speech_waiting"] = True
                        await self.save()
                else:
                    speakers = self.reachable_speakers(speaker_override if event.category in CRITICAL
                                                       else self.guest_targets(speaker_override))
                if speakers:
                    speakers = self.unclaimed_speakers(event, (event.speech, audio_override), speakers)
                if not speakers:
                    return False
                audio = audio_override or ("" if kind_override else audio_reference(self.settings, kind))
                if audio:
                    started()
                    played = await self.play(speakers, audio, volume_override, event.category in CRITICAL)
                    if played:
                        await pause(self.settings.get(kind + "_audio_seconds", 5))
                        return True
                    if audio_override:
                        self.release(event)
                    # An unavailable media file must not suppress a configured warning voice.
                    if audio_override:
                        return False
                    _LOGGER.warning("Adaptive Notification konnte den Ton für %s nicht abspielen – Sprachansage als Rückfall", kind)
                if not self.settings["tts_entity"]:
                    self.release(event)
                    return False
                text = event.speech if kind_override else event_speech(event, self.settings)
                url = self.speech_url(text)
                seconds = await self.prepare_speech(url, text, speakers, measure)
                started()
                if ((self.settings["gong"] if gong_override is None else gong_override) and
                        (event.category not in {"morning", "goodnight"} or self.settings[f"{event.category}_gong"])):
                    sound, tone_seconds = ((GONG, GONG_SECONDS) if event.category == "doorbell"
                                           else (TONE, TONE_SECONDS))
                    if await self.play(speakers, sound, volume_override, event.category in CRITICAL):
                        await pause(tone_seconds)
                played = await self.play(speakers, url, volume_override, event.category in CRITICAL)
                if played:
                    await pause(seconds)
                else:
                    self.release(event)
                return played
        finally:
            started()

    async def wait_signal_audio(self, audio, before, plan):
        """A guest toggle during a long announcement restores newly muted lamps."""
        if not self.settings["guest_mode_entity"] or not self.settings["guest_areas"]:
            return await audio
        while not audio.done():
            allowed = set(self.guest_targets([s.entity_id for s in before]))
            muted = [s for s in before if s.entity_id not in allowed]
            if muted:
                ids = {s.entity_id for s in muted}
                subset = {"hue": [], "adaptive": {i: sw for i, sw in plan["adaptive"].items() if i in ids},
                          "manual": plan.get("manual", set()) & ids}
                await restore(self, muted, subset)
                before[:] = [s for s in before if s.entity_id not in ids]
                plan["hue"] = [choice for choice in plan["hue"] if not ids.intersection(choice[3])]
                plan["adaptive"] = {i: sw for i, sw in plan["adaptive"].items() if i not in ids}
                self.flashing.difference_update(ids)
            await asyncio.wait({audio}, timeout=0.25)
        return await audio

    async def send_signal(self, event, lamps, speak, seconds=None):
        seconds = seconds or self.settings["signal_seconds"]
        # Two profiles must not flash the same lamp: the second would restore the signal colour.
        free = self.claim(event, event.speech, lamps) if lamps else set()
        lamps = [lamp for lamp in lamps if lamp in free]
        if not lamps:
            if speak:
                await self.announce(event)
            return
        # Serialize lamp restoration, but don't delay a real critical AudioClip behind a long light test.
        ready = asyncio.Event()
        audio = None
        try:
            if speak and self.is_real_critical(event):
                audio = asyncio.create_task(self.announce(event, ready, self.settings["light_follow_audio"]))
            async with self.signal_lock:
                if speak and audio is None:
                    audio = asyncio.create_task(self.announce(event, ready, self.settings["light_follow_audio"]))
                if audio and self.settings["light_follow_audio"]:
                    await ready.wait()
                before = [state for state in map(self.hass.states.get, self.guest_targets(light_targets(self, lamps)))
                          if state is not None and state.state in {"on", "off"}]
                if not before:
                    if audio:
                        await audio
                    return
                ids = [state.entity_id for state in before]
                colour = {"entity_id": ids, "rgb_color": list(COLORS.get(event.category, (255, 255, 255))),
                          "brightness_pct": 100}
                plan = capture(self, before)
                self.flashing.update(ids)
                try:
                    await pause_adaptive(self, plan)
                    if event.category in CRITICAL | {"doorbell"}:
                        for _ in range(FLASHES):
                            active = self.guest_targets(ids)
                            if not active:
                                break
                            await self.call("light", "turn_on", {**colour, "entity_id": active})
                            await pause(0.7)
                            active = self.guest_targets(active)
                            # Never switch off while flashing: rooms would see light and
                            # presence going on and off all the time. Dim to 1 % instead.
                            if active:
                                await self.call("light", "turn_on", {"entity_id": active, "brightness_pct": 1})
                            await pause(0.5)
                    active = self.guest_targets(ids)
                    if active:
                        await self.call("light", "turn_on", {**colour, "entity_id": active})
                        if audio and self.settings["light_follow_audio"]:
                            played = await self.wait_signal_audio(audio, before, plan)
                            if not played:
                                await pause(seconds)
                        else:
                            await pause(seconds)
                finally:
                    try:
                        await restore(self, before, plan)
                    finally:
                        self.flashing.difference_update(ids)
                if audio:
                    await audio
        finally:
            if audio and not audio.done():
                audio.cancel()
            if audio:
                await asyncio.gather(audio, return_exceptions=True)
