"""Pure event classification. No Home Assistant imports."""
from dataclasses import dataclass, field
from datetime import datetime
import hashlib
import math

UNKNOWN = {"unknown", "unavailable"}
RUNNING = {"on", "active", "running", "in_progress", "washing", "drying",
           "charging", "cleaning", "working", "installing", "backing_up",
           "playing", "opening", "closing"}
CRITICAL = {"water", "alarm"}

@dataclass(frozen=True)
class Event:
    key: str
    category: str
    title: str
    message: str
    live: dict = field(default_factory=dict)

def key(category, entity_id):
    return category + ":" + entity_id

def tag(profile, event_key, live=False):
    digest = hashlib.sha256(f"{profile}:{event_key}".encode()).hexdigest()[:32]
    return "hn_" + digest + ("_live" if live else "")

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

def classify(state, settings, now):
    """Return {key: Event or None}; None means indeterminate, preserve active."""
    eid = state.entity_id
    domain = eid.split(".", 1)[0]
    value = state.state
    a = state.attributes
    name = a.get("friendly_name") or eid
    cls = a.get("device_class")
    categories = settings["categories"]
    age = max(0, (now - state.last_changed).total_seconds())
    found = {}
    def add(cat, title, msg, live=None):
        if cat in categories:
            k = key(cat, eid)
            found[k] = Event(k, cat, title, msg, live or {})
    def uncertain(cat):
        if cat in categories:
            found[key(cat, eid)] = None

    if eid in settings["offline_entities"] and value == "unavailable" and age >= settings["offline_minutes"] * 60:
        add("offline", "Gerät nicht erreichbar", name)
    if value in UNKNOWN:
        if eid in settings["offline_entities"] and value == "unknown":
            uncertain("offline")
        if domain == "update":
            uncertain("updates")
            uncertain("processes")
        if cls in {"window", "door", "opening", "garage_door", "battery", "moisture", "water"}:
            for c in ("windows", "doors", "battery", "water"):
                uncertain(c)
        if domain == "alarm_control_panel":
            uncertain("alarm")
        if eid in settings["warning_entities"]:
            uncertain("warnings")
        if eid in settings["process_entities"] or domain == "timer":
            uncertain("processes")
        return found

    if domain == "update":
        if value == "on":
            add("updates", "Software-Update",
                f"{name}\nInstalliert: {a.get('installed_version') or 'Unbekannt'}\nVerfügbar: {a.get('latest_version') or 'Unbekannt'}")
        if is_running(a.get("in_progress")):
            p = progress(a)
            if not p and isinstance(a.get("in_progress"), (int, float)) and not isinstance(a.get("in_progress"), bool):
                p = progress({"progress": a["in_progress"]})
            add("processes", "Update wird installiert", name,
                {"notification_icon": "mdi:download", **p})
    elif domain == "binary_sensor":
        if cls == "window" and value == "on":
            if age >= settings["window_minutes"] * 60:
                add("windows", "Fenster geöffnet", name)
            else:
                uncertain("windows")
        if cls in {"door", "opening", "garage_door"} and value == "on":
            if age >= settings["door_minutes"] * 60:
                add("doors", "Tür geöffnet", name)
            else:
                uncertain("doors")
        if cls == "battery" and value == "on":
            add("battery", "Batteriestand niedrig", name)
        if cls in {"moisture", "water"} and value == "on":
            add("water", "Wasser erkannt", name)
    elif domain == "cover" and cls in {"window", "door", "garage"}:
        cat = "windows" if cls == "window" else "doors"
        threshold = settings["window_minutes" if cat == "windows" else "door_minutes"]
        if value == "open":
            if age >= threshold * 60:
                add(cat, "Fenster geöffnet" if cat == "windows" else "Tür geöffnet", name)
            else:
                uncertain(cat)
    elif domain == "sensor" and cls == "battery":
        level = number(value)
        if level is not None and level <= settings["battery_percent"]:
            add("battery", "Batteriestand niedrig", f"{name}\nBatteriestand: {level:g} %")
    elif domain == "alarm_control_panel" and value == "triggered":
        add("alarm", "Alarm ausgelöst", name)

    if eid in settings["warning_entities"] and value in {"on", "problem", "warning", "alert", "alarm", "triggered"}:
        add("warnings", "Warnung", name)
    if domain == "timer" and value in {"active", "paused"}:
        live = {"notification_icon": "mdi:timer-outline", "chronometer": False}
        if value == "active":
            live.update(progress(a))
        add("processes", "Timer pausiert" if value == "paused" else "Timer läuft", name + ("\nPausiert" if value == "paused" else ""), live)
    elif eid in settings["process_entities"] and domain != "update":
        if is_running(value) or is_running(a.get("in_progress")):
            p = progress(a)
            if value == "charging" and not p:
                p = progress({"progress": a.get("battery_level")})
            add("processes", "Vorgang läuft", name, {"notification_icon": "mdi:progress-clock", **p})
    return found
