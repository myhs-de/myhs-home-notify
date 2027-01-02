"""Pure event classification. No Home Assistant imports."""
from dataclasses import dataclass, field
from datetime import datetime
import hashlib
import math
import re

from .relevance import matches, process_image

UNKNOWN = {"unknown", "unavailable"}
RUNNING = {"on", "active", "running", "in_progress", "washing", "drying",
           "charging", "cleaning", "working", "installing", "backing_up",
           "playing", "opening", "closing", "run", "wash", "washing_clothes", "rinse", "spin",
           "spinning", "rinsing", "dry", "heating", "aktiv", "läuft", "in betrieb", "wäscht",
           "trocknet", "spült", "lädt", "reinigt", "schleudern", "spülen", "waschen", "trocknen"}
PAUSED = {"paused", "pause", "pausiert", "delayed", "delayed_start", "delayedstart"}
OPENINGS = {"window": "windows", "door": "doors", "opening": "doors", "garage_door": "doors",
            "garage": "doors"}
CRITICAL = {"water", "alarm"}
URGENT = CRITICAL | {"warnings"}
DANGER_SECONDS = 10  # smoke, gas and carbon monoxide must be reported quickly
DANGER = {"smoke": "Rauch erkannt", "gas": "Gas erkannt", "carbon_monoxide": "Kohlenmonoxid erkannt"}
LABELS = {"updates": "Update", "windows": "Fenster", "doors": "Tür", "battery": "Batterie",
          "water": "Wassermelder", "alarm": "Alarmanlage", "offline": "Gerät",
          "warnings": "Warnung", "processes": "Vorgang", "finished": "Vorgang", "vehicles": "Fahrzeug"}
SUFFIXES = {"updates": "update|firmware", "battery": "batterie|battery|batteriestand|ladezustand|battery level"}

@dataclass(frozen=True)
class Event:
    key: str
    category: str
    title: str
    message: str
    live: dict = field(default_factory=dict)
    image: str = ""  # bundled image name, path or URL; empty = image of the category
    picture: str = ""  # picture of the area
    urgent: bool = False
    url: str = ""
    area: str = ""  # area id, for recipients
    camera: str = ""  # live view below the message
    speech: str = ""  # optional natural sentence, independent of the push text
    speech_only: bool = False  # a friendly greeting, not a phone notification
    buttons: list = field(default_factory=list)  # own buttons of home_notify.send

def key(category, entity_id):
    return category + ":" + entity_id

def tag(profile, event_key, live=False):
    digest = hashlib.sha256(f"{profile}:{event_key}".encode()).hexdigest()[:32]
    return "hn_" + digest + ("_live" if live else "")

def headline(category, name, area="", label=""):
    """Uniform title: "Badezimmer → Dachfenster", without area "Dachfenster → Fenster"."""
    label = label or LABELS[category]
    if category in SUFFIXES:
        name = re.sub(rf"[\s:_-]+(?:{SUFFIXES[category]})$", "", name, flags=re.I) or name
    if not area or category == "updates":
        return f"{name} → {label}"
    thing = re.sub(rf"(?<!\w){re.escape(area)}(?!\w)", " ", name, flags=re.I)
    thing = " ".join(thing.split()).strip(" -–:_|")
    return f"{area} → {thing or label}"

def opening(state):
    """Category of a window, door or garage entity, otherwise empty."""
    domain = state.entity_id.split(".", 1)[0]
    cls = state.attributes.get("device_class")
    if domain == "binary_sensor" and cls != "garage" or domain == "cover" and cls in {"window", "door", "garage"}:
        return OPENINGS.get(cls, "")
    return ""

def ventilates(state):
    """Windows, and glazed doors people open for fresh air."""
    category = opening(state)
    return category == "windows" or category == "doors" and matches(
        (state.entity_id.split(".", 1)[-1], state.attributes.get("friendly_name")), (),
        ("schiebetuer", "schiebetur", "terrassentuer", "terrassentur", "balkontuer", "balkontur"))

def is_open(state):
    return state.state == ("open" if state.entity_id.startswith("cover.") else "on")

def candidate(state, settings):
    """Category this entity could report, independent of its current state."""
    domain = state.entity_id.split(".", 1)[0]
    cls = state.attributes.get("device_class")
    if domain == "update":
        return "updates"
    if domain == "alarm_control_panel" or domain == "binary_sensor" and cls in DANGER:
        return "alarm"
    if domain == "binary_sensor" and cls in {"moisture", "water"}:
        return "water"
    if domain in {"sensor", "binary_sensor"} and cls == "battery":
        return "battery"
    if opening(state):
        return opening(state)
    if domain == "timer" or state.entity_id in settings["process_entities"]:
        return "processes"
    if state.entity_id in settings["warning_entities"]:
        return "warnings"
    if state.entity_id in settings["offline_entities"]:
        return "offline"
    return ""

def away_event(names):
    """One message about everything left open once nobody is home."""
    shown = ", ".join(names[:4]) + (f" und {len(names) - 4} weitere" if len(names) > 4 else "")
    return Event("away:home", "away", "Zuhause → Niemand da", f"Noch offen: {shown} • Bitte prüfen!", urgent=True)

def number(value):
    try:
        v = float(value)
        return v if math.isfinite(v) else None
    except (ValueError, TypeError):
        return None

def is_running(value):
    return value is True or (isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0) or (
        isinstance(value, str) and value.lower() in RUNNING | {"true"})

def progress(attributes):
    for name in ("update_percentage", "progress_percentage", "percentage", "progress"):
        value = number(attributes.get(name))
        if value is not None and 0 <= value <= 100:
            return {"progress": round(value), "progress_max": 100}
    end = attributes.get("finishes_at") or attributes.get("end_time")
    if end:
        try:
            dt = datetime.fromisoformat(str(end).replace("Z", "+00:00"))
            if dt.tzinfo is not None:
                return {"chronometer": True, "when": int(dt.timestamp())}
        except (ValueError, TypeError):
            pass
    return {}

def classify(state, settings, now, area="", age=None, advice=None, heat=None):
    """Return {key: Event or None}; None means indeterminate, preserve active.

    advice(minutes) replaces the fixed window delay when weather data is available.
    heat: for so many seconds this sensor has been too hot."""
    eid = state.entity_id
    domain = eid.split(".", 1)[0]
    value = state.state
    a = state.attributes
    name = a.get("friendly_name") or eid
    cls = a.get("device_class")
    categories = settings["categories"]
    if age is None:
        age = max(0, (now - state.last_changed).total_seconds())
    found = {}
    def add(cat, msg, live=None, image="", label="", urgent=False):
        if cat in categories:
            k = key(cat, eid)
            found[k] = Event(k, cat, headline(cat, name, area, label), msg, live or {}, image, urgent=urgent)
    garage = cls in {"garage", "garage_door"}
    def open_text(cat):
        minutes = settings["window_minutes" if cat == "windows" else "door_minutes"]
        thing = "Fenster" if cat == "windows" else "Tor" if garage else "Tür"
        return f"Länger als {minutes:g} Min. geöffnet • {thing} schließen empfohlen!"
    def open_window(cat="windows"):
        tip = advice(age / 60) if advice else None
        if tip:
            message = tip.message if cat == "windows" else tip.message.replace("Fenster", "Tür")
            add(cat, message, image=tip.image, urgent=tip.urgent)
        elif not advice and age >= settings["window_minutes"] * 60:
            add(cat, open_text(cat))
        else:
            uncertain(cat)
    def uncertain(cat):
        if cat in categories:
            found[key(cat, eid)] = None

    if eid in settings["offline_entities"] and value == "unavailable" and age >= settings["offline_minutes"] * 60:
        add("offline", f"Länger als {settings['offline_minutes']:g} Min. nicht erreichbar • Gerät prüfen!")
    if value in UNKNOWN:
        if eid in settings["offline_entities"] and value == "unknown":
            uncertain("offline")
        if domain == "update":
            uncertain("updates")
            uncertain("processes")
        if cls in {"window", "door", "opening", "garage_door", "battery", "moisture", "water"}:
            for c in ("windows", "doors", "battery", "water"):
                uncertain(c)
        if domain == "alarm_control_panel" or cls in DANGER:
            uncertain("alarm")
        if eid in settings["warning_entities"]:
            uncertain("warnings")
        if eid in settings["process_entities"] or domain == "timer":
            uncertain("processes")
        return found

    if heat is not None:
        if heat >= DANGER_SECONDS:
            add("alarm", "Hitze erkannt • Sofort prüfen!", image="smoke", label="Temperatur")
        else:
            uncertain("alarm")
    if domain == "update":
        if value == "on":
            add("updates", f"Version {a.get('latest_version') or 'unbekannt'} verfügbar • "
                f"Installiert: {a.get('installed_version') or 'unbekannt'}")
        if is_running(a.get("in_progress")):
            p = progress(a)
            if not p and isinstance(a.get("in_progress"), (int, float)) and not isinstance(a.get("in_progress"), bool):
                p = progress({"progress": a["in_progress"]})
            add("processes", "Update wird installiert • Bitte nicht ausschalten!",
                {"notification_icon": "mdi:download", **p}, "updates")
    elif domain == "binary_sensor":
        if cls == "window" and value == "on":
            open_window()
        if cls in {"door", "opening", "garage_door"} and value == "on":
            if advice:
                open_window("doors")
            elif age >= settings["door_minutes"] * 60:
                add("doors", open_text("doors"), image="garage" if garage else "", label="Garagentor" if garage else "")
            else:
                uncertain("doors")
        if cls == "battery" and value == "on":
            add("battery", "Batterie schwach • Bald wechseln!")
        # A short flicker, e.g. while a sensor comes back from "unavailable", is no alarm.
        if cls in DANGER and value == "on":
            if age >= DANGER_SECONDS:
                add("alarm", DANGER[cls] + " • Sofort prüfen!", image="smoke")
            else:
                uncertain("alarm")
        if cls in {"moisture", "water"} and value == "on":
            if age >= settings["water_seconds"]:
                add("water", "Wasser erkannt • Sofort prüfen!")
            else:
                uncertain("water")
    elif domain == "cover" and cls in {"window", "door", "garage"}:
        cat = "windows" if cls == "window" else "doors"
        threshold = settings["door_minutes"]
        if value == "open" and cat == "windows":
            open_window()
        elif value == "open":
            if age >= threshold * 60:
                add(cat, open_text(cat), image="garage" if garage else "", label="Garagentor" if garage else "")
            else:
                uncertain(cat)
    elif domain == "sensor" and cls == "battery":
        level = number(value)
        if level is not None and level <= settings["battery_percent"]:
            add("battery", f"Nur noch {level:g} % • Batterie bald wechseln!")
    elif domain == "alarm_control_panel" and value == "triggered":
        add("alarm", "Alarm ausgelöst • Sofort prüfen!")

    if eid in settings["warning_entities"] and value in {"on", "problem", "warning", "alert", "alarm", "triggered"}:
        add("warnings", "Warnung aktiv • Bitte prüfen!")
    if domain == "timer" and value in {"active", "paused"}:
        live = {"notification_icon": "mdi:timer-outline", "chronometer": False}
        if value == "active":
            live.update(progress(a))
        add("processes", "Timer pausiert" if value == "paused" else "Timer läuft", live, "timer", "Timer")
    elif eid in settings["process_entities"] and domain != "update":
        if is_running(value) or is_running(a.get("in_progress")):
            p = progress(a)
            if value == "charging" and not p:
                p = progress({"progress": a.get("battery_level")})
            add("processes", "Vorgang läuft", {"notification_icon": "mdi:progress-clock", **p},
                process_image(eid, name))
    return found
