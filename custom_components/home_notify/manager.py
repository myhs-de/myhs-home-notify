"""Persistent notification lifecycle for a single person."""
import asyncio
from dataclasses import asdict, replace
from datetime import time as clock_time, timedelta
import logging
import time
import secrets

from homeassistant.core import callback
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er
from homeassistant.helpers.event import async_call_later, async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.util import dt as dt_util

from . import extras
from .telephone import Telephone, CALL_KEY
from .displays import Displays, HUB
from .custom_audio import sound_kind, audio_kind, with_gas_defaults, AUDIO_CATEGORIES
from .topics import phone_disabled
from .const import CATEGORIES, DOMAIN, DEFAULTS, IMAGE_CATEGORIES, IMAGE_URL, SCAN_SECONDS, DIRECT_TESTS
from .energy import PRESENCE, Energy
from .outdoor import Outdoor
from .signals import Signals, presence_mode
from .stages import Stages
from .windowlight import WindowLight
from .features import ACTION_EVENT, MAX_REPEATS, Features
from .selection import Selection
from .relevance import Info, finished_text, hidden_reason
from .speech import TEST_MARK
from .smart import HEATING_MINUTES, Smart
from .rules import (CRITICAL, DANGER, DANGER_SECONDS, PAUSED, UNKNOWN, URGENT, Event, away_event, candidate, classify,
                    headline, is_open, number, opening, tag, ventilates)
from .ventilation import BAD_WEATHER, Climate, advise, opening_helps

_LOGGER = logging.getLogger(__name__)
LIVE_MIN_SECONDS = 60
STARTUP_GRACE = 300
# Built from several entities or services, which may not all be back after a start.
COMBINED = {"away", "goodnight", "cooling", "weather", "reminder", "humidity", "morning"}

RUN_MIN_SECONDS = 180
IDLE_SECONDS = 60
FINISHED_SECONDS = 6 * 3600
RECONNECT_SECONDS = 60  # after a lost connection a value has to hold before it counts
WATCHED = {"update", "sensor", "binary_sensor", "cover", "alarm_control_panel", "timer"}
SAMPLES = {
    "alarm": Event("", "alarm", "Alarmanlage → Test", "Testalarm", image="alarm", speech="Achtung! Alarm."),
    "firealarm": Event("", "alarm", "Rauchmelder → Test", "Feueralarmtest", image="smoke", speech="Achtung! Feueralarm."),
    "gas": Event("", "alarm", "Gasmelder → Test", "Gas erkannt", image="smoke"),
    "co": Event("", "alarm", "CO-Melder → Test", "Kohlenmonoxid erkannt", image="smoke"),
    "wake_alarm": Event("", "wake_alarm", "Wecker → Test", "Weckerton testen", image="timer_done"),
    "windows": Event("", "windows", "Badezimmer → Dachfenster",
                     "Wetter ungünstig • Fenster schließen empfohlen!", {}, "window_rain", urgent=True),
    "battery": Event("", "battery", "Flur → Bewegungsmelder", "Nur noch 12 % • Batterie bald wechseln!"),
    "water": Event("", "water", "Keller → Wassersensor", "Wasser erkannt • Sofort prüfen!"),
    "finished": Event("", "finished", "Waschküche → Waschmaschine", "Fertig • Wäsche ausräumen!", {}, "laundry_done"),
    "away": away_event(["Dachfenster (Badezimmer)", "Garagentor"]),
    "modes": extras.mode_event("away"),
    "trash": extras.trash_event(["Biotonne"]),
    "wind": extras.wind_event(),
    "updates": Event("", "updates", "Router → Update", "Version 2.1 verfügbar • Installiert: 2.0"),
    "energy": Event("", "energy", "Flur → Licht", "Seit über 2 Std. an • Ausschalten empfohlen!", {}, "energy"),
    "doorbell": Event("", "doorbell", "Eingang → Klingel", "Es hat geklingelt • Bitte nachsehen!", {},
                      "message", urgent=True),
    "morning": Event("", "morning", "Zuhause → Guten Morgen", "15 bis 20 °C · sonnig · Biotonne • Schönen Tag!", {}, "weather",
                     speech="Guten Morgen! Draußen haben wir angenehme 15 Grad. Ich wünsche dir einen schönen Tag!"),
    "goodnight": Event("", "goodnight", "Zuhause → Gute-Nacht-Check",
                       "Noch offen oder an: Garagentor, Flurlicht • Bitte prüfen!", {}, "mode_night",
                       speech="Gute Nacht! Bitte prüfe noch: Garagentor, Flurlicht."),
    "frost": Event("", "weather", "Außenbereich → Frost",
                   "Frost erwartet • Pflanzen und Außenwasser schützen!", {}, "winter"),
    "message": Event("", "manual", "Adaptive Notification", "Verbindung funktioniert • Nichts zu tun!"),
    "calls": Event("", "calls", "Telefon → Eingehender Anruf", "Anruf von Testkontakt", speech="Testanruf von Testkontakt"),
    "doors": Event("", "doors", "Eingang → Tür", "Tür seit längerer Zeit offen • Bitte prüfen!"),
    "cooling": Event("", "cooling", "Wohnzimmer → Lüftung", "Draußen kühler • Lüften empfohlen!"),
    "humidity": Event("", "humidity", "Badezimmer → Luftfeuchte", "Luftfeuchtigkeit erhöht • Lüften empfohlen!"),
    "processes": Event("", "processes", "Waschküche → Waschmaschine", "Vorgang läuft",
                       {"progress": 45, "progress_max": 100}),
    "outdoor": Event("", "outdoor", "Garten → Bewässerung", "Bewässerung prüfen"),
    "offline": Event("", "offline", "Gerät → Verbindung", "Gerät nicht erreichbar"),
    "warnings": Event("", "warnings", "Technik → Warnung", "Bitte Gerät prüfen"),
    "sensorcheck": Event("", "sensorcheck", "Sensor → Prüfung", "Seit mehreren Tagen kein neuer Wert"),
    "service": Event("", "service", "Filter → Wartung", "Filterwechsel empfohlen"),
    "newdevice": Event("", "newdevice", "Gerät → Neu", "Neuer Sensor erkannt"),
    "vehicles": Event("", "vehicles", "Fahrzeug → Hinweis", "Fahrzeug prüfen"),
    "suggest": Event("", "suggest", "Adaptive Notification → Vorschlag", "Meldungseinstellung prüfen"),
    "rain_forecast": Event("", "windows", "Fenster → Regenvorhersage", "Regen erwartet • Fenster schließen empfohlen!"),
    "heating_window": Event("", "windows", "Heizung → Offenes Fenster", "Heizung läuft bei offenem Fenster"),
    "pollen": Event("", "weather", "Außenbereich → Pollen", "Pollenbelastung erhöht"),
    "winter": Event("", "weather", "Zentral → Heizung", "Winterbetrieb empfohlen"),
    "garage": Event("", "doors", "Garage → Tor", "Garagentor länger offen"),
    "energy_away": Event("", "energy", "Zuhause → Energie", "Noch Geräte eingeschaltet"),
    "energy_device": Event("", "energy", "Gerät → Energie", "Gerät länger eingeschaltet"),
    "pv": Event("", "energy", "Photovoltaik → Überschuss", "PV-Überschuss verfügbar"),
    "car_charge": Event("", "vehicles", "Fahrzeug → Laden", "Akku niedrig • Laden empfohlen"),
    "car_done": Event("", "vehicles", "Fahrzeug → Laden", "Ladevorgang abgeschlossen"),
    "awning": Event("", "outdoor", "Markise → Regen", "Einfahren empfohlen"),
    "shade": Event("", "outdoor", "Beschattung → Sonne", "Beschatten empfohlen"),
    "irrigation": Event("", "outdoor", "Garten → Bewässerung", "Bewässerung läuft bei Regen"),
    "sauna_ready": Event("", "outdoor", "Sauna → Bereit", "Sauna hat Zieltemperatur erreicht"),
    "sauna_long": Event("", "outdoor", "Sauna → Laufzeit", "Sauna lange eingeschaltet"),
    "pool_ph": Event("", "outdoor", "Pool → pH", "pH-Wert außerhalb des Protokollbereichs"),
    "pool_temp": Event("", "outdoor", "Pool → Temperatur", "Temperatur unter dem Grenzwert"),
    "trash_evening": Event("", "reminder", "Erinnerung → Müllabfuhr", "Morgen wird die Biotonne geleert"),
}

def image_url(event, settings=None):
    """Every push has an image: own, area, category, common or bundled image."""
    settings = settings or {}
    if "/" in event.image:
        return event.image
    own = event.picture or settings.get("image_" + event.category) or settings.get("custom_image")
    if own:
        return own
    name = event.image or (event.category if event.category in IMAGE_CATEGORIES else "message")
    return f"{IMAGE_URL}/{name}.jpg"

def celsius(value, unit):
    value = number(value)
    if value is not None and unit and "F" in str(unit):
        value = (value - 32) / 1.8
    return value if value is not None and -50 <= value <= 60 else None

def percent(value):
    value = number(value)
    return value if value is not None and 0 < value <= 100 else None

class Profile(Features, Smart, Energy, Outdoor, Stages, Signals, WindowLight, Selection, Telephone, Displays):
    def __init__(self, hass, entry):
        self.hass = hass
        self.entry = entry
        self.settings = {**DEFAULTS, **with_gas_defaults({**entry.data, **entry.options})}
        self.person = entry.data["person"]
        self.store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")
        self.records = {}
        self.history = []
        self.manual = {}
        self.call_history = []
        self.call_active = None
        self.display_last = {}
        self.display_music_buffer = {}
        self.opened = {}      # entity id -> time of opening, survives restarts
        self.running = {}     # entity id -> current run of a process
        self.finished = {}    # entity id -> finished process
        self.away_items = []
        self.house = {}       # mode, wind and season memory
        self.manual_until = {}
        self.muted = {}       # snoozed or muted messages
        self.power = {}       # runs detected by power consumption
        self.rang_at = 0
        self.seen = {}        # last sign of life of safety sensors
        self.gone = {}
        self.damp = {}        # rooms which are too humid, since when
        self.learned = {}     # muted messages and the answers to suggestions
        self.eve = {}
        self.lit = {}         # lights and devices switched on since
        self.window_red = {}  # lamps which are red for an open window, with their old state
        self.confirming = {}  # pending second looks at leak and smoke detectors
        self.back = {}        # entities which have just come back, with the time
        self.added = set()    # detectors added with the button
        self.pending = set()  # new detectors which wait for an answer
        self.known_detectors = None
        self.window_latch = set()  # windows with an advice, until they are closed
        self.since = {}       # garden, sauna, solar and vehicle helpers
        self.flashing = set()  # lamps which currently show a signal
        self.signal_lock = asyncio.Lock()
        self.signal_tasks = set()
        self.signal_inflight = set()
        self.stage_timer = None  # next step of a burglar alarm
        self.sirens = {}      # sirens which a burglar alarm switched on, until when
        self.hot = {}         # sensors above the heat limit, since when
        self.speak_lock = asyncio.Lock()
        self.critical_audio_active = 0
        self.critical_audio_idle = asyncio.Event()
        self.critical_audio_idle.set()
        self.samples_silent = False
        self.goodnight_pending = False  # a toggle edge observed between periodic scans
        self.started_wall = time.time()
        self.rain_soon = False
        self.forecast_at = 0
        self.trash = {}
        self.retry_after = {}
        self.lock = asyncio.Lock()
        self.stopping = False
        self.ready = False
        self.unsub = []
        self.signal = f"{DOMAIN}_{entry.entry_id}"
        self.started_at = time.monotonic()

    async def start(self):
        data = await self.store.async_load() or {}
        self.records = data.get("records", {})
        self.history = data.get("history", [])
        self.manual = data.get("manual", {})
        self.manual.pop(CALL_KEY, None)
        self.call_history = data.get("call_history", [])[-20:] if self.settings["call_log"] else []
        if not self.settings["call_show_number"]:
            self.call_history = [{k: v for k, v in item.items() if k != "number"} for item in self.call_history]
        self.opened = data.get("opened", {})
        self.running = data.get("running", {})
        self.finished = data.get("finished", {})
        self.away_items = data.get("away_items", [])
        self.house = data.get("house", {})
        self.manual_until = data.get("manual_until", {})
        self.manual_until.pop(CALL_KEY, None)
        self.muted = data.get("muted", {})
        self.power = data.get("power", {})
        self.seen = data.get("seen", {})
        self.gone = data.get("gone", {})
        self.damp = data.get("damp", {})
        self.learned = data.get("learned", {})
        self.lit = data.get("lit", {})
        self.since = data.get("since", {})
        self.sirens = data.get("sirens", {})
        self.window_red = data.get("window_red", {})
        self.window_latch = set(data.get("window_latch", []))
        self.added, self.pending = set(data.get("added", [])), set(data.get("pending", []))
        known = data.get("detectors")
        self.known_detectors = None if known is None else set(known)
        self.unsub.append(async_track_time_interval(
            self.hass, self.scan, timedelta(seconds=SCAN_SECONDS)))
        self.unsub.append(self.hass.bus.async_listen("state_changed", self.urgent_event))
        self.unsub.append(self.hass.bus.async_listen(ACTION_EVENT, self.action_event))
        # Wait for the first scheduled scan to allow other integrations to initialize.

    async def stop(self):
        self.stopping = True
        # A reload must not leave the old profile flashing or playing queued audio.
        pending = list(self.signal_tasks)
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        for cancel in self.confirming.values():
            cancel()
        if self.stage_timer:
            self.stage_timer()
            self.stage_timer = None
        for unsubscribe in self.unsub:
            unsubscribe()
        self.unsub.clear()
        async with self.lock:
            await self.save()

    @callback
    def urgent_event(self, event):
        if self.stopping or not self.settings["enabled"]:
            return
        old, new = event.data.get("old_state"), event.data.get("new_state")
        if new is None or (old is not None and old.state == new.state):
            return
        if old is not None and old.state in UNKNOWN and new.state not in UNKNOWN:
            self.back[new.entity_id] = dt_util.utcnow().timestamp()
        if new.entity_id == self.settings["call_monitor"] and old is not None:
            self.hass.async_create_task(self.call_changed(
                old.state, new.state, dict(new.attributes), new.last_changed.isoformat()))
        if (old is not None and old.state not in UNKNOWN and new.state not in UNKNOWN
                and new.entity_id in self.settings["ack_switches"]
                and (new.entity_id.startswith("input_button.") or
                     new.attributes.get("event_type") == self.settings["ack_switch_event_type"]
                     and bool(self.settings["ack_switch_event_type"]))):
            self.hass.async_create_task(self.acknowledge_alarm_switch())
        self.display_state(old,new)
        domain = new.entity_id.split(".", 1)[0]
        if new.entity_id == self.settings["goodnight_trigger_entity"] and self.settings["goodnight_check"]:
            if new.state == "off":
                self.goodnight_pending = False
            elif new.state == "on" and old is not None and old.state == "off":
                self.goodnight_pending = True
        if opening(new) and is_open(new) and old is not None and old.state not in UNKNOWN and not is_open(old):
            # Even a quick close and reopen between scans starts a new ventilation period.
            self.opened.pop(new.entity_id, None)
            self.window_latch.discard(new.entity_id)
        if self.doorbell_pressed(old, new):
            self.hass.async_create_task(self.ring())
            return
        if (domain in {"alarm_control_panel", "person", "weather"} or opening(new)
                or (self.settings["window_lights"] and new.attributes.get("device_class") in PRESENCE)
                or new.entity_id in (self.settings["mode_entity"], self.settings["rain_entity"],
                                     self.settings["guest_mode_entity"], self.settings["goodnight_trigger_entity"])
                or self.heat_changed(new)
                or (domain == "binary_sensor" and new.attributes.get("device_class") in {"water", "moisture", *DANGER})):
            if time.monotonic() - self.started_at >= 30:
                self.hass.async_create_task(self.scan())
                self.confirm_later(new)

    def settling(self, entity_id):
        """Has this entity only just come back from "unavailable" or "unknown"?"""
        since = self.back.get(entity_id)
        return since is not None and dt_util.utcnow().timestamp() - since < RECONNECT_SECONDS

    def confirm_later(self, state):
        """Look again as soon as a leak or smoke detector has been on long enough."""
        cls = state.attributes.get("device_class")
        heat = state.entity_id in self.settings["heat_entities"] and self.too_hot(state)
        if not heat and (state.state != "on" or cls not in {"water", "moisture", *DANGER}):
            return
        seconds = DANGER_SECONDS if heat or cls in DANGER else self.settings["water_seconds"]
        pending = self.confirming.pop(state.entity_id, None)
        if pending:
            pending()
        self.confirming[state.entity_id] = async_call_later(self.hass, seconds + 1, self.scan)

    @property
    def active_count(self):
        return sum(1 for r in self.records.values() if r.get("channels"))

    def quiet(self, category):
        if category in CRITICAL | {"doorbell", "goodnight", "wake_alarm"} or not self.settings["quiet_enabled"]:
            return False
        now = dt_util.now().time().replace(tzinfo=None)
        start = clock_time.fromisoformat(self.settings["quiet_start"])
        end = clock_time.fromisoformat(self.settings["quiet_end"])
        if start == end:
            return False
        return start <= now < end if start < end else now >= start or now < end

    async def save(self):
        await self.store.async_save({"records": self.records, "history": self.history[-100:], "manual": self.manual,
                                     "opened": self.opened, "running": self.running,
                                     "finished": self.finished, "away_items": self.away_items,
                                     "call_history": self.call_history[-20:] if self.settings["call_log"] else [],
                                     "house": self.house, "manual_until": self.manual_until,
                                     "muted": self.muted, "power": self.power,
                                     "seen": self.seen, "gone": self.gone, "damp": self.damp,
                                     "learned": self.learned, "lit": self.lit, "since": self.since, "window_red": self.window_red, "sirens": self.sirens,
                                     "window_latch": sorted(self.window_latch),
                                     "added": sorted(self.added), "pending": sorted(self.pending),
                                     "detectors": None if self.known_detectors is None else sorted(self.known_detectors)})
        async_dispatcher_send(self.hass, self.signal)
        if HUB in self.hass.data:
            self.hass.data[HUB].update(self)

    def log(self, status, event, action):
        self.history.append({"time": dt_util.utcnow().isoformat(),
                             "status": status, "title": event.get("title", ""),
                             "event": event.get("key", ""), "action": action})
        self.history = self.history[-100:]

    async def send_payload(self, action, payload, retry_key):
        now = time.time()
        if self.retry_after.get(retry_key, 0) > now:
            return False
        if not action.startswith("notify.mobile_app_"):
            return False
        domain, service = action.split(".", 1)
        if not self.hass.services.has_service(domain, service):
            self.retry_after[retry_key] = now + 120
            _LOGGER.warning("Benachrichtigungsaktion nicht verfügbar: %s (%s)", action, self.person)
            return False
        try:
            await self.hass.services.async_call(domain, service, payload, blocking=True)
            self.retry_after.pop(retry_key, None)
            return True
        except Exception as exc:
            self.retry_after[retry_key] = now + 120
            _LOGGER.warning("Adaptive Notification konnte %s nicht aufrufen (%s): %s", action, self.person, type(exc).__name__)
            return False

    async def reconcile(self, key, event, preserve=False, silent=()):
        """One record per event, independent of how many destination devices it has."""
        rec = self.records.get(key)
        if event is None and preserve:
            return False
        if rec is None and event is None:
            return False
        if rec is None:
            rec = {"event": asdict(event), "channels": {}, "incident": secrets.token_hex(16)}
            self.records[key] = rec
            changed = True
        else:
            changed = False
        desired = {}
        if "incident" not in rec:
            rec["incident"] = secrets.token_hex(16)
            changed = True
        if event is None and not preserve:
            if not rec.get("condition_cleared"):
                changed = True
            rec["condition_cleared"] = True
            rec.pop("speech_waiting", None)
        elif event is not None:
            if rec.pop("condition_cleared", False):
                changed = True
                rec.pop("ack", None)
                rec["repeats"] = 0
                rec["signalled"] = False
                rec.pop("display_shown", None)
                rec["incident"] = secrets.token_hex(16)
        if event is None and not preserve and self.muted.get(key, {}).get("kind") == "later":
            del self.muted[key]  # the cause is gone, a new one is reported again
        active = bool(event is not None and self.settings["enabled"] and not self.muted_now(key)
                      and not self.unwanted(event) and not self.ignored(key))
        phone = active and not event.speech_only and not phone_disabled(event.category, self.settings)
        if phone:
            for action in self.settings.get("actions", []):
                desired[action + "|push"] = (action, False)
                if event.live and self.settings["live_enabled"]:
                    desired[action + "|live"] = (action, True)

        # Selected iPad notification destinations are independent of normal phone output.
        display_ios = self.display_ios_targets(event) if active and not event.speech_only and not (self.samples_silent and key.startswith("manual:test_")) else []
        for action in display_ios:
            desired[action + "|push"] = (action,False)
        phone = bool(desired)

        channels = rec["channels"]
        # End old destinations and channels even during quiet hours.
        for channel in list(channels):
            if channel in desired:
                continue
            action, kind = channel.rsplit("|", 1)
            t = tag(self.entry.entry_id, key, kind == "live")
            payload = {"message": "clear_notification", "data": {"tag": t}}
            if await self.send_payload(action, payload, (key, channel, "clear")):
                self.log("Löschen angefordert", rec["event"], action)
                del channels[channel]
                changed = True

        if event is not None:
            data = asdict(event)
            if rec["event"] != data:
                if event.category == "modes":
                    rec.pop("display_shown",None)
                    rec["incident"] = secrets.token_hex(16)
                rec["event"] = data
                changed = True
            if (active and not rec.get("display_shown") and not rec.get("ack")
                    and not (self.samples_silent and key.startswith("manual:test_"))
                    and self.display_event_selected(event)):
                rec["display_shown"] = True
                self.display_spawn(self.display_event(event,rec["incident"]))
                changed = True
            if not self.quiet(event.category) and not self.absent(event.category):
                if (desired or active and not phone) and not channels and not rec.get("signalled"):
                    rec["signalled"] = changed = True
                    rec["signal_at"] = time.time()
                    if not (self.samples_silent and key.startswith("manual:test_")):
                        self.signal_event(event)
                elif (active and not phone and event.category in CRITICAL and not rec.get("ack") and self.settings["repeat_minutes"]
                        and not key.startswith("manual:test_") and rec.get("repeats", 0) < MAX_REPEATS
                        and time.time() - rec.get("signal_at", 0) >= self.settings["repeat_minutes"] * 60):
                    # Without a phone message the alarm still repeats on speakers and lamps.
                    rec["repeats"] = rec.get("repeats", 0) + 1
                    rec["signal_at"] = time.time()
                    changed = True
                    self.signal_event(event)
                for channel, (action, live) in desired.items():
                    t = tag(self.entry.entry_id, key, live)
                    extra = {"tag": t}
                    if live:
                        extra.update({"live_update": True, **event.live})
                    else:
                        extra["group"] = "home_notify_" + self.entry.entry_id[:10] + "_" + event.category
                        extra["image"] = image_url(event, self.settings)
                        urgent = event.urgent or event.category in URGENT
                        own = {"battery": "sound_battery", "reminder": "sound_reminder", "modes": "sound_modes"}
                        sound = self.settings["sound_urgent" if urgent else own.get(event.category, "sound_normal")]
                        if event.category == "processes":
                            sound = "none"  # only the end of a process deserves attention
                        push = {"sound": sound} if sound else {}
                        if event.category == "doorbell":
                            push["interruption-level"] = "time-sensitive"
                        if event.camera:
                            extra["entity_id"] = event.camera
                        buttons = self.buttons(event)
                        if buttons:
                            extra["actions"] = buttons
                        if event.category in CRITICAL:
                            push["interruption-level"] = "time-sensitive"
                            if self.settings["critical_alerts"]:
                                push = {"sound": {"name": "default", "critical": 1, "volume": 1.0}}
                        if push:
                            extra["push"] = push
                        display_url = self.display_event_url(event,rec,action) if action in display_ios else ""
                        url = display_url or event.url or ("/config/updates" if event.category == "updates" else "")
                        if url:
                            extra.update({"url": url, "clickAction": url})
                    old = channels.get(channel)
                    # Live Activity title is immutable; retain its initial title.
                    title = old.get("payload", {}).get("title", event.title) if old and live else event.title
                    payload = {"title": title, "message": event.message, "data": extra}
                    now = time.time()
                    identical = old and old["payload"] == payload
                    reminder = (not live and old and self.settings["reminder_minutes"] and event.category != "newdevice"
                                and now - old["at"] >= self.settings["reminder_minutes"] * 60)
                    repeat = bool(not live and old and event.category in CRITICAL and self.settings["repeat_minutes"]
                                  and not key.startswith("manual:test_")
                                  and not rec.get("ack") and rec.get("repeats", 0) < MAX_REPEATS
                                  and now - old["at"] >= self.settings["repeat_minutes"] * 60)
                    if event.category in CRITICAL and rec.get("ack"):
                        reminder = False
                    reminder = reminder or repeat
                    if identical and not reminder:
                        continue
                    if old and live and now - old["at"] < LIVE_MIN_SECONDS:
                        continue
                    outgoing = {**payload, "data": dict(extra)}
                    if live and old:
                        outgoing["data"]["silent"] = True
                    if old and not live and not reminder and (event.category == "battery" or event.key in silent):
                        # Refresh the message without another sound.
                        outgoing["data"]["push"] = {"sound": "none"}
                    # Keep reminders as ordinary pushes with stable tags.
                    if await self.send_payload(action, outgoing, (key, channel, "send")):
                        channels[channel] = {"payload": payload, "at": now}
                        if repeat:
                            rec["repeats"] = rec.get("repeats", 0) + 1
                            if now - rec.get("signal_at", 0) > 5:  # once, not once per phone
                                rec["signal_at"] = now
                                self.signal_event(event)
                        self.log("Aktualisiert" if old else "Gesendet", data, action)
                        changed = True

        # No delivery yet (e.g. quiet hours or unavailable destination) is retried
        # on the following scan; an unsent record is harmless.
        if event is None and not channels:
            del self.records[key]
            changed = True
        return changed

    def running_normally(self):
        """False while Home Assistant starts or shuts down and entities come and go."""
        state = getattr(self.hass, "state", None)
        return state is None or getattr(state, "value", state) == "RUNNING"

    def keep_unresolved(self, current):
        """What cannot be judged right now is neither removed nor sent again."""
        starting = time.monotonic() - self.started_at < STARTUP_GRACE
        known = {*self.settings["categories"], "vehicles", "sensorcheck", "finished", "energy", "outdoor", "service", "newdevice"}
        for k in self.records:
            category, _, eid = k.partition(":")
            if starting and k.startswith("energy:room_") and k not in current:
                current[k] = None
            if category in COMBINED and "." not in eid:
                restored_night = (category == "goodnight" and k in current
                                  and self.house.get("goodnight_at", 0) < self.started_wall)
                if starting and (category == "away" or restored_night or (category != "goodnight" and k not in current)):
                    current[k] = None
            elif k not in current and category in known and "." in eid \
                    and eid not in self.settings["exclude_entities"]:
                state = self.hass.states.get(eid)
                if (state is None and starting) or (state is not None and state.state in UNKNOWN):
                    current[k] = None

    async def scan(self, _now=None):
        if self.stopping or self.lock.locked() or not self.running_normally():
            return
        if not self.ready:
            # The grace period counts from the first scan of a fully started Home Assistant.
            self.ready, self.started_at = True, time.monotonic()
        async with self.lock:
            if self.stopping:
                return
            await self._scan_locked()

    def info(self, state):
        """Collect registry facts used to separate relevant entities from noise."""
        entities = er.async_get(self.hass)
        entry = entities.async_get(state.entity_id)
        names = [state.entity_id, state.attributes.get("friendly_name")]
        siblings = frozenset()
        area_id = entry.area_id if entry else None
        if entry and entry.device_id:
            device = dr.async_get(self.hass).async_get(entry.device_id)
            if device:
                area_id = area_id or device.area_id
                names += [device.name, device.name_by_user, device.manufacturer, device.model]
            siblings = frozenset(e.entity_id for e in er.async_entries_for_device(entities, entry.device_id))
        members = state.attributes.get("entity_id")
        covered = False
        if isinstance(members, (list, tuple)) and members:
            states = [self.hass.states.get(m) for m in members]
            cls = state.attributes.get("device_class")
            covered = all(s is not None and (s.attributes.get("device_class") == cls or opening(s) and opening(state))
                          and s.entity_id not in self.settings["exclude_entities"] for s in states)
        area = ar.async_get(self.hass).async_get_area(area_id) if area_id else None
        return Info(entry.platform if entry else "", tuple(n for n in names if n), siblings,
                    area.name if area else "", area.id if area else "",
                    (area.picture or "") if area else "", covered)

    def value(self, entity_id):
        state = self.hass.states.get(entity_id) if entity_id else None
        return state if state is not None and state.state not in UNKNOWN else None

    def outdoor(self):
        """Weather condition and outdoor climate from the selected or first weather entity."""
        weather = self.value(self.settings["weather_entity"])
        if weather is None and not self.settings["weather_entity"]:
            weather = next((s for s in self.hass.states.async_all("weather") if s.state not in UNKNOWN), None)
        a = weather.attributes if weather else {}
        temperature = celsius(a.get("temperature"), a.get("temperature_unit"))
        humidity = percent(a.get("humidity"))
        sensor = self.value(self.settings["outdoor_temperature"])
        if sensor:
            own = celsius(sensor.state, sensor.attributes.get("unit_of_measurement"))
            temperature = own if own is not None else temperature
        sensor = self.value(self.settings["outdoor_humidity"])
        if sensor:
            own = percent(sensor.state)
            humidity = own if own is not None else humidity
        condition = weather.state if weather else ""
        rain = self.value(self.settings["rain_entity"])
        if rain and (rain.state == "on" or (number(rain.state) or 0) > 0) and condition not in BAD_WEATHER:
            condition = "rainy"
        elif self.house.get("wind") and condition not in BAD_WEATHER:
            condition = "exceptional"
        return condition, Climate(temperature, humidity)

    def room(self, area_id):
        """Room climate: sensors assigned to the area, else one device measuring both values."""
        if not area_id:
            return Climate()
        area = ar.async_get(self.hass).async_get_area(area_id)
        def read(temperature_id, humidity_id):
            t, h = self.value(temperature_id), self.value(humidity_id)
            return Climate(celsius(t.state, t.attributes.get("unit_of_measurement")) if t else None,
                           percent(h.state) if h else None)
        climate = read(area.temperature_entity_id, area.humidity_entity_id) if area else Climate()
        if climate.temperature is not None:
            return climate
        entities = er.async_get(self.hass)
        devices = dr.async_get(self.hass)
        found = {}
        for device in dr.async_entries_for_area(devices, area_id):
            for entry in er.async_entries_for_device(entities, device.id):
                state = self.value(entry.entity_id)
                if entry.domain != "sensor" or entry.entity_category or state is None or entry.area_id not in (None, area_id):
                    continue
                cls = state.attributes.get("device_class")
                if cls in {"temperature", "humidity"}:
                    found.setdefault(device.id, {}).setdefault(cls, entry.entity_id)
        for pair in sorted(found.values(), key=str):
            if len(pair) == 2:
                return read(pair["temperature"], pair["humidity"])
        return Climate()

    def open_age(self, state, now):
        """Seconds since opening; the stored time survives a Home Assistant restart."""
        eid = state.entity_id
        if is_open(state):
            since = min(self.opened.get(eid, now.timestamp()), state.last_changed.timestamp())
            self.opened[eid] = since
            return max(0, now.timestamp() - since)
        if state.state not in UNKNOWN:
            self.opened.pop(eid, None)
        return None

    def evaluate(self, state, now, weather=None, left_open=None, rooms=None):
        """Classify a state and drop events (and pending ones) which are only noise."""
        age = self.open_age(state, now) if opening(state) else None
        if rooms is not None and ventilates(state) and state.state not in UNKNOWN:
            info = self.info(state)
            if info.area_id and not hidden_reason(opening(state), state.entity_id,
                                                  state.attributes.get("device_class"), info, self.settings):
                room = rooms.setdefault(info.area_id, {"name": info.area, "open": False, "picture":
                                                       info.picture if self.settings["area_pictures"] else ""})
                room["open"] = room["open"] or is_open(state)
        heat = self.heat_seconds(state)
        if not classify(state, self.settings, now, age=age, heat=heat):
            return {}
        info = self.info(state)
        # Leak and smoke detectors have their own, shorter waiting time.
        if self.settling(state.entity_id) and heat is None and state.attributes.get("device_class") not in {"water", "moisture", *DANGER}:
            # Nothing new is reported and nothing already reported is taken back.
            name = state.attributes.get("friendly_name") or state.entity_id
            listed = name if not info.area or info.area.lower() in name.lower() else f"{name} ({info.area})"
            if left_open is not None and listed in self.away_items:
                left_open.append(listed)
            return {k: None for k in self.records if k.partition(":")[2] == state.entity_id}
        advice = None
        if weather and self.settings["smart_ventilation"] and ventilates(state):
            condition, outdoor = weather
            if outdoor.temperature is not None or condition in BAD_WEATHER or self.rain_soon:
                room = self.room(info.area_id)
                frost = self.settings["frost_temperature"] if self.settings["frost_warning"] else None
                advice = lambda minutes: advise(minutes, condition, outdoor, room, self.rain_soon, frost,
                                                self.settings["rain_delay_minutes"])
        cls = state.attributes.get("device_class")
        result = {}
        for k, event in classify(state, self.settings, now, info.area, age, advice, heat).items():
            category = k.split(":", 1)[0]
            if hidden_reason(category, state.entity_id, cls, info, self.settings):
                continue
            if event:
                event = replace(event, area=info.area_id)
                if self.settings["area_pictures"] and category != "updates":
                    event = replace(event, picture=info.picture)
            result[k] = event
            if left_open is not None and category == opening(state) and is_open(state):
                name = state.attributes.get("friendly_name") or state.entity_id
                left_open.append(name if not info.area or info.area.lower() in name.lower() else f"{name} ({info.area})")
        category = opening(state)
        if (category in self.settings["categories"] and ventilates(state) and is_open(state)
                and age >= HEATING_MINUTES * 60 and self.heating(info.area_id)
                and not hidden_reason(category, state.entity_id, cls, info, self.settings)):
            k = category + ":" + state.entity_id
            if not (result.get(k) and result[k].urgent):
                name = state.attributes.get("friendly_name") or state.entity_id
                result[k] = Event(k, category, headline(category, name, info.area),
                                  f"{self.heating(info.area_id)} läuft • Fenster schließen empfohlen!", {}, "window_cold",
                                  info.picture if self.settings["area_pictures"] else "", True, area=info.area_id)
        return result

    async def ask(self, domain, service, entity_id, **data):
        """Call an action with response; empty when it is not supported."""
        try:
            result = await self.hass.services.async_call(
                domain, service, {"entity_id": entity_id, **data}, blocking=True, return_response=True)
            return (result or {}).get(entity_id) or {}
        except Exception as exc:
            _LOGGER.debug("%s.%s für %s nicht möglich: %s", domain, service, entity_id, exc)
            return {}

    async def update_forecast(self, now):
        """Rain within two hours; refresh every 15 min and when a ventilation grace period ends."""
        if not (self.settings["smart_ventilation"] and self.settings["rain_forecast"]):
            self.rain_soon = False
            return
        opened = [s for s in self.hass.states.async_all() if ventilates(s) and is_open(s)]
        if not opened:
            return
        timestamp = now.timestamp()
        delay = self.settings["rain_delay_minutes"] * 60
        # A forecast seen when a window was opened might no longer apply after airing.
        # Refresh once at the end of its minimum open time, not on every scan.
        grace_ended = any(self.forecast_at < min(self.opened.get(s.entity_id, timestamp),
                                                s.last_changed.timestamp()) + delay <= timestamp
                          for s in opened)
        if timestamp - self.forecast_at < 900 and not grace_ended:
            return
        self.forecast_at = timestamp
        entity_id = self.settings["weather_entity"] or next(
            (s.entity_id for s in self.hass.states.async_all("weather") if s.state not in UNKNOWN), "")
        self.rain_soon = False
        if not entity_id:
            return
        answer = await self.ask("weather", "get_forecasts", entity_id, type="hourly")
        limit = now + timedelta(hours=2)
        for item in answer.get("forecast", []):
            when = dt_util.parse_datetime(str(item.get("datetime")))
            if when is not None and when.tzinfo and now - timedelta(hours=1) < when <= limit \
                    and item.get("condition") in BAD_WEATHER:
                self.rain_soon = True

    async def trash_names(self, today):
        """Collections of today; the calendar is asked once per day and hour."""
        stamp = today.strftime("%Y-%m-%d %H")
        if self.trash.get("stamp") != stamp:
            start = today.replace(hour=0, minute=0, second=0, microsecond=0)
            names = []
            for calendar in self.settings["trash_calendars"]:
                answer = await self.ask("calendar", "get_events", calendar,
                                        start_date_time=start.isoformat(),
                                        end_date_time=(start + timedelta(days=1)).isoformat())
                found = [e.get("summary") for e in answer.get("events", [])]
                state = self.value(calendar)
                if not found and state is not None and state.state == "on":
                    found = [state.attributes.get("message")]
                names += [n for n in found if n and n not in names]
            if not names and any(self.value(c) is None for c in self.settings["trash_calendars"]):
                return names
            self.trash = {"stamp": stamp, "names": names}
        return self.trash["names"]

    async def house_events(self, current, now, weather, silent):
        """Mode, weather, season, trash and vehicles."""
        s, stamp = self.settings, now.timestamp()
        state = self.value(s["mode_entity"])
        mode = extras.mode_name(state.state) if state else ""
        if mode and mode != self.house.get("mode"):
            if self.house.get("mode") and self.house.get("mode_entity") == s["mode_entity"]:
                self.house["mode_at"] = stamp
            self.house.update(mode=mode, mode_entity=s["mode_entity"])
        if s["mode_entity"] and self.house.get("mode") and stamp - self.house.get("mode_at", 0) < extras.MODE_SECONDS:
            event = extras.mode_event(self.house["mode"])
            current[event.key] = event

        source = self.hass.states.get(s["weather_entity"]) if s["weather_entity"] else next(
            iter(self.hass.states.async_all("weather")), None)
        if s["wind_limit"]:
            a = source.attributes if source is not None and source.state not in UNKNOWN else {}
            wind = extras.wind_kmh(a.get("wind_speed"), a.get("wind_speed_unit"))
            sensor = self.value(s["wind_entity"])
            if sensor:
                own = extras.wind_kmh(sensor.state, sensor.attributes.get("unit_of_measurement"))
                wind = max(v for v in (own, wind, 0) if v is not None)
            if wind is not None:
                # Falls clearly below the limit before the warning ends.
                limit = s["wind_limit"] * (0.8 if self.house.get("wind") else 1)
                self.house["wind"] = wind > limit
            if self.house.get("wind"):
                current["weather:wind"] = extras.wind_event()
        else:
            self.house.pop("wind", None)

        temperature, limit = weather[1].temperature, s["winter_temperature"]
        if limit and temperature is not None:
            if temperature < limit:
                self.house.pop("warm_since", None)
                cold = self.house.setdefault("cold_since", stamp)
                if not self.house.get("winter_at") and stamp - cold >= extras.WINTER_HOURS * 3600:
                    self.house["winter_at"] = stamp
            else:
                self.house.pop("cold_since", None)
                if stamp - self.house.setdefault("warm_since", stamp) >= 86400:
                    self.house.pop("winter_at", None)
        if limit and 0 <= stamp - self.house.get("winter_at", 0) < 86400:
            current["weather:winter"] = extras.winter_event(limit)

        sun = self.hass.states.get("sun.sun")
        for entity_id in s["pollen_entities"]:
            state = self.hass.states.get(entity_id)
            k = "weather:" + entity_id
            if state is None or state.state in UNKNOWN:
                current[k] = None
            elif sun is None or sun.state == "above_horizon":
                event = extras.pollen_event(state, s["pollen_limit"])
                if event:
                    current[k] = event
                    silent.add(k)

        if s["trash_calendars"]:
            local = dt_util.now()
            clock = local.time().replace(tzinfo=None)
            if clock_time.fromisoformat(s["trash_start"]) <= clock < clock_time.fromisoformat(s["trash_end"]):
                names = await self.trash_names(local)
                if names:
                    current["reminder:trash"] = extras.trash_event(names)

        for entity_id in s["vehicle_entities"]:
            state = self.hass.states.get(entity_id)
            k = "vehicles:" + entity_id
            if state is None or state.state in UNKNOWN:
                current[k] = None
                continue
            event = extras.vehicle_event(state, s["vehicle_minutes"])
            if event:
                since = min(self.opened.get(k, stamp), state.last_changed.timestamp())
                self.opened[k] = since
                current[k] = event if stamp - since >= s["vehicle_minutes"] * 60 else None
            else:
                self.opened.pop(k, None)

    def cooling_events(self, current, weather, rooms):
        """Suggest opening a window when the air outside cools a warm room."""
        condition, outdoor = weather
        clock = dt_util.now().time()
        if (not self.settings["open_advice"] or not clock_time(6) <= clock < clock_time(22)
                or condition in BAD_WEATHER or self.rain_soon or self.nobody_home()):
            return
        for area_id, room in rooms.items():
            if room["open"]:
                continue
            event = replace(extras.cooling_event(area_id, room["name"], room["picture"]), area=area_id)
            if opening_helps(self.room(area_id), outdoor, event.key in self.records):
                current[event.key] = event

    def nobody_home(self):
        """True only when every tracked person is known to be away."""
        people = [s for s in self.hass.states.async_all("person") if s.attributes.get("device_trackers")]
        return bool(people) and all(s.state not in UNKNOWN | {"home"} for s in people)

    def track_processes(self, current, now):
        """Turn the end of a selected process into its own message."""
        selected = [e for e in self.settings["process_entities"]
                    if e not in self.settings["exclude_entities"] and not e.startswith("update.")]
        selected += [e for e in self.settings["power_entities"] if e not in self.settings["exclude_entities"]]
        if not self.settings["notify_finished"]:
            selected = []
        for store in (self.running, self.finished):
            for eid in set(store) - set(selected):
                del store[eid]
        for eid in selected:
            event = current.get("processes:" + eid)
            state = self.hass.states.get(eid)
            if eid in self.running and (state is None or state.state in UNKNOWN):
                self.running[eid]["last"] = now  # the idle time starts again once it is back
            if event is not None:
                self.finished.pop(eid, None)
                run = self.running.setdefault(eid, {"since": now})
                run.update({"last": now, "title": event.title, "image": event.image, "picture": event.picture, "area": event.area,
                            "end": event.live.get("when", 0) if state and state.state != "paused" else 0})
            elif eid in self.running and state is not None and state.state not in UNKNOWN \
                    and state.state.lower() not in PAUSED:
                run = self.running[eid]
                timer = eid.startswith("timer.")
                if not timer and now - run["last"] < IDLE_SECONDS:
                    continue
                del self.running[eid]
                # A cancelled timer and very short runs are not worth a message.
                if now >= run["end"] - 5 and run["end"] if timer else now - run["since"] >= RUN_MIN_SECONDS + IDLE_SECONDS:
                    self.finished[eid] = {**run, "at": now}
        for eid, run in list(self.finished.items()):
            if now - run["at"] > FINISHED_SECONDS:
                del self.finished[eid]
                continue
            message, image = finished_text(run["image"])
            k = "finished:" + eid
            current[k] = Event(k, "finished", run["title"], message, {}, image, run["picture"], area=run.get("area", ""))

    def preview(self, everything=False):
        """Which entities are monitored, and which are hidden for what reason."""
        monitored, hidden = {}, []
        for state in self.hass.states.async_all():
            category = candidate(state, self.settings)
            if not category or category not in self.settings["categories"]:
                continue
            name = state.attributes.get("friendly_name") or state.entity_id
            if state.entity_id in self.settings["exclude_entities"]:
                reason = "Manuell ausgeschlossen"
            elif not everything and not self.allowed(state.entity_id):
                reason = "Nicht ausgewählt"
            elif self.ignored(category + ":" + state.entity_id):
                reason = "Per Knopf abgeschaltet"
            else:
                reason = hidden_reason(category, state.entity_id, state.attributes.get("device_class"),
                                       self.info(state), self.settings)
            if reason:
                hidden.append({"entity_id": state.entity_id, "name": name, "reason": reason})
            else:
                monitored.setdefault(category, []).append({"entity_id": state.entity_id, "name": name})
        for items in (*monitored.values(), hidden):
            items.sort(key=lambda item: item["name"].lower())
        return {"monitored": monitored, "hidden": hidden}

    async def _scan_locked(self):
        current = {}
        silent = set()
        before = repr((self.opened, sorted(self.running), sorted(self.finished), self.away_items,
                       sorted(self.house.items()), sorted(self.manual), self.power, sorted(self.muted),
                       self.seen, self.gone, self.damp, self.learned,
                       self.lit, self.since))
        if self.settings["enabled"]:
            now = dt_util.utcnow()
            weather = self.outdoor()
            await self.update_forecast(now)
            left_open = []
            rooms = {}
            chosen = {*self.settings["offline_entities"], *self.settings["process_entities"],
                      *self.settings["warning_entities"]}
            for state in self.hass.states.async_all():
                if state.entity_id in self.settings["exclude_entities"] or not self.allowed(state.entity_id):
                    continue
                if state.entity_id.split(".", 1)[0] in WATCHED or state.entity_id in chosen:
                    current.update(self.evaluate(state, now, weather, left_open, rooms))
            self.track_power(now.timestamp())
            self.track_processes(current, now.timestamp())
            await self.house_events(current, now, weather, silent)
            self.cooling_events(current, weather, rooms)
            await self.frost_events(current, now, weather)
            self.goodnight_event(current, now.timestamp(), left_open, silent)
            self.wake_alarm_event(now)
            self.sensor_events(current, now.timestamp())
            self.mold_events(current, now.timestamp(), rooms)
            await self.trash_eve(current)
            await self.morning_events(current, now, weather, left_open)
            self.energy_events(current, now.timestamp(), silent)
            self.outdoor_events(current, now, weather)
            self.suggestion_events(current)
            self.detector_events(current)
            if self.settings["away_check"] and left_open and self.nobody_home():
                event = away_event(sorted(left_open, key=str.lower))
                current[event.key] = event
                if set(left_open) <= set(self.away_items):
                    silent.add(event.key)
                self.away_items = sorted(left_open)
            else:
                self.away_items = []
            self.keep_unresolved(current)
            for k, until in list(self.manual_until.items()):
                if now.timestamp() >= until:
                    self.manual_until.pop(k)
                    self.manual.pop(k, None)
            for k, e in self.manual.items():
                current[k] = Event(**e)
        changed = before != repr((self.opened, sorted(self.running), sorted(self.finished), self.away_items,
                       sorted(self.house.items()), sorted(self.manual), self.power, sorted(self.muted),
                       self.seen, self.gone, self.damp, self.learned,
                       self.lit, self.since))
        for k in set(current) | set(self.records):
            event = current.get(k)
            preserve = k in current and event is None
            old = self.records.get(k)
            if event and event.category in {"windows", "doors"} and old and old["channels"]:
                # One recommendation per opening, plus a later weather warning.
                if old["event"].get("urgent") or not event.urgent:
                    event = Event(**old["event"])
            changed |= await self.reconcile(k, event, preserve=preserve, silent=silent)
        changed |= await self.run_stages()
        changed |= self.release_waiting(current)
        changed |= await self.update_window_lights(current, dt_util.utcnow().timestamp())
        if changed:
            await self.save()

    def sample(self, kind):
        event = SAMPLES[kind]
        if kind == "doorbell" and not self.samples_silent:
            event = replace(event, camera=self.settings.get("doorbell_camera", ""))
        # Text and speech stay those of a real message; only the title carries the mark.
        return replace(event, key="manual:test_" + kind, title=TEST_MARK + event.title)

    async def test(self, kind, room=""):
        """Send a safe sample or explicitly test only a selected output."""
        if kind != "all":
            return await self.menu_test(kind, room)
        # Existing bulk example mode remains phone-only, no speaker or screen actions.
        self.samples_silent = True
        try:
            for name in SAMPLES:
                await self.manual_clear("test_" + name)
                await self.manual_send(self.sample(name), 10)
        finally:
            self.samples_silent = False

    async def menu_test(self, kind, room=""):
        """Return a report without touching real sensor states or sirens."""
        if kind in DIRECT_TESTS:
            return await self.output_test(kind, room)
        event = self.sample(kind)
        report = self.test_report(event)
        await self.manual_clear("test_" + kind)
        await self.manual_send(event, 10)
        return report

    def queue_output_test(self, coroutine):
        task = self.hass.async_create_task(coroutine)
        if task is not None:
            self.signal_tasks.add(task)
            task.add_done_callback(self.signal_tasks.discard)

    async def output_test(self, kind, room):
        if not self.settings["enabled"]:
            return "Adaptive Notification ist ausgeschaltet."
        if kind.startswith("sound_"):
            category = kind.removeprefix("sound_")
            if category not in AUDIO_CATEGORIES:
                return "Unbekannter Ton."
            audio = self.settings.get(category + "_audio_file")
            speakers = self.guest_targets(self.speakers_for(category))
            if not audio or not speakers:
                return "Kein gespeicherter Ton oder kein verfügbarer Lautsprecher eingerichtet."
            event = self.sample(category)
            self.queue_output_test(self.announce(event, audio_override=audio, speaker_override=speakers))
            return ("Tontest beauftragt: " + (self.settings.get(category + "_audio_name") or audio)
                    + "\nLautsprecher: " + ", ".join(speakers)
                    + "\nEs können Wartezeiten durch laufende Ansagen entstehen. Keine echte Alarmmeldung oder Sirene.")
        if kind.startswith("display_"):
            selected = [r for r in self.display_routes() if not room or r["name"] == room]
            if not selected:
                return "Keine solche Displaygruppe eingerichtet."
            mode = "presence" if kind == "display_presence" else "music"
            if not self.display_allowed(mode):
                return "Displaytest nach Betriebsmodus/Ruhezeit/Gastmodus derzeit nicht erlaubt."
            active = [r for r in selected if any(r[k] for k in ("browser_ids","screen_switches","android_actions","legacy_actions","kiosk_actions"))
                      or mode == "music" and self.settings["display_music_ios_push"] and r["ios_actions"]]
            if not active:
                return "Keine Displaygeräte in den ausgewählten Raumgruppen eingerichtet."
            for r in active:
                self.queue_output_test(self.display_wake(r, mode, title="[TEST] Audio-Popup", message="Test – keine Musikwiedergabe",
                                                        player=next(iter(r["music_players"]), "")))
            return "Displaytest beauftragt: " + ", ".join(r["name"] for r in active) + ". Echte Alarme haben Vorrang."
        if kind == "window_light":
            lamps = self.guest_targets(self.window_lamps())
            if not lamps:
                return "Kein Fensterlicht eingerichtet oder Gastmodus aktiv."
            # Red, temporary signal through the existing safe light-restore path.
            # Do not change real window latches or a sensor state.
            event = self.sample("alarm")
            self.queue_output_test(self.send_signal(event, lamps, False))
            return "Kurzer roter Lichttest beauftragt; Wiederherstellung über die eingestellte Lichtlogik. Kein Fensterzustand wird verändert."
        if kind == "call_history":
            from .call_history import transition, display
            history, active, ringing = transition([], None, "idle", "ringing", {"from_name": "Testkontakt"}, "1")
            history, active, _ = transition(history, active, "ringing", "idle", {}, "2")
            return "Simulierter Anruf: " + display(history[-1]) + ". Echte Anrufliste und Helfer bleiben unverändert."
        return "Unbekannter Test."

    def test_report(self, event):
        """The same conditions as in reconcile and signal_event, in words."""
        def names(entity_ids):
            states = [(e, self.hass.states.get(e)) for e in entity_ids]
            return ", ".join(s.name if s else f"{e} (nicht gefunden)" for e, s in states)

        lines = [f"**{event.title}**", event.message, ""]
        blocked = None
        if not self.settings["enabled"]:
            blocked = "Adaptive Notification ist ausgeschaltet."
        elif self.unwanted(event):
            blocked = "Diese Art ist in den Einstellungen abgeschaltet."
        elif self.quiet(event.category):
            blocked = "Gerade ist Ruhezeit."
        elif self.absent(event.category):
            blocked = "Diese Art kommt nur, wenn du zu Hause bist."
        if blocked:
            return "\n\n".join([lines[0], event.message, f"Nichts gesendet: {blocked}"])

        s = self.settings
        phones = [a.split("mobile_app_")[-1] for a in s.get("actions", [])]
        if phone_disabled(event.category, s):
            result = ["Handy: für diese Art ausgeschaltet"]
        else:
            result = [f"Handy: {', '.join(phones) or 'keines gewählt'}"]
        nobody = self.nobody_home()
        silent = self.silent_lamps(audio_kind(event)) if event.category in s["speak_categories"] else []
        for label, chosen, devices, categories in (
                ("Ansage", self.voice_configured(audio_kind(event)), self.speakers_for(audio_kind(event)),
                 s["speak_categories"]),
                ("Stiller Alarm (Licht)", True, silent, s["speak_categories"]) if silent else
                ("Licht", bool(s["signal_lights"]), self.guest_targets(s["signal_lights"]), s["light_categories"])):
            if not chosen:
                reason = "nicht eingerichtet (Meine Geräte)"
            elif event.category not in categories:
                reason = "für diese Art nicht ausgewählt"
            elif nobody and event.category not in CRITICAL:
                reason = "niemand zu Hause"
            elif label == "Ansage" and not self.sound_time(audio_kind(event)):
                reason = "außerhalb der eingestellten Alarm-Zeit"
            else:
                reason = names(devices) or (
                    "im Gastmodus stumm oder nicht verfügbar" if self.guest_mode_active()
                    else "gerade niemand in einem Raum mit Lautsprecher erkannt"
                    if label == "Ansage" and presence_mode(s["announce_presence"]) == "strict"
                    else "keine verfügbaren Geräte")
            result.append(f"{label}: {reason}")
        kind = audio_kind(event)
        if self.settings.get(kind + "_audio_enabled") and self.settings.get(kind + "_audio_file"):
            result.append("Ton: " + (self.settings.get(kind + "_audio_name") or self.settings[kind + "_audio_file"]))
        kind = sound_kind(event)
        if event.category == "calls" and not self.call_output_allowed():
            result.append("Telefon: Uhrzeit, Hausmodus, Pause oder Gastmodus verhindern derzeit eine Ansage.")
        if self.settings["display_enabled"]:
            rooms = [r["name"] for r in self.display_routes() if kind in r["categories"]]
            result.append("Displays: " + (", ".join(rooms) if rooms else "für diese Meldung nicht ausgewählt"))
        supported = self.tts_supports()
        for label, wanted, option in (("Stimme", s["tts_voice"], "voice"), ("Geschwindigkeit", s["tts_speed"] != 100, "speed")):
            if s["tts_entity"] and wanted and option not in supported:
                result.append(f"{label}: kann dieser TTS-Dienst nicht einstellen")
        return "\n\n".join([lines[0], event.message, *result])

    async def manual_send(self, event, minutes=0):
        async with self.lock:
            self.manual[event.key] = asdict(event)
            self.manual_until.pop(event.key, None)
            if minutes:
                self.manual_until[event.key] = time.time() + minutes * 60
            await self.reconcile(event.key, event)
            await self.save()

    async def acknowledge_alarm_switch(self):
        # A local button is deliberately limited to intrusion alarms.
        # Fire, gas and water warnings cannot be silenced by a light switch.
        keys = [k for k, rec in self.records.items()
                if rec["event"]["category"] == "alarm" and rec["event"].get("image") != "smoke"
                and not rec.get("condition_cleared")]
        for key in keys:
            await self.acknowledge(key)
            if self.settings["ack_shared"]:
                for profile in self.hass.data.get(DOMAIN, {}).values():
                    if profile is not self:
                        self.hass.async_create_task(profile.acknowledge(key))

    async def acknowledge(self, event_id, expected_incident=None):
        """Acknowledge the delivery, never the alarm system; sirens of our own steps go off."""
        async with self.lock:
            key = event_id if event_id in self.records else "manual:" + event_id
            rec = self.records.get(key)
            if (not rec or rec.get("condition_cleared") or rec["event"]["category"] not in CRITICAL
                    or expected_incident is not None and rec.get("incident") != expected_incident):
                return
            rec["ack"] = True
            rec["ack_at"] = dt_util.utcnow().isoformat()
            await self.acknowledged_stages()
            self.log("Quittiert", rec["event"], "acknowledge")
            await self.save()

    async def manual_clear(self, event_id):
        k = "manual:" + event_id
        async with self.lock:
            self.manual.pop(k, None)
            self.manual_until.pop(k, None)
            await self.reconcile(k, None)
            await self.save()

    async def clear_all(self):
        async with self.lock:
            self.manual.clear()
            self.manual_until.clear()
            self.finished.clear()
            self.muted.clear()
            for k in list(self.records):
                await self.reconcile(k, None)
            await self.save()
