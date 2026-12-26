"""Texts and rules around the house itself. No Home Assistant imports."""
from .rules import Event, headline, is_open, number

MODES = {
    "home": ("Anwesend", "Anwesenheit erkannt • Willkommen zu Hause!", "mode_home"),
    "away": ("Abwesend", "Haus verlassen • Überwachung aktiv", "mode_away"),
    "night": ("Nacht", "Nachtmodus aktiviert • Überwachung aktiv", "mode_night"),
    "sleep": ("Schlafen", "Gute Nacht • Überwachung aktiv", "mode_night"),
    "vacation": ("Urlaub", "Urlaubsmodus aktiviert • Überwachung und Zeitschaltung aktiv", "mode_vacation"),
    "disarmed": ("Unscharf", "Überwachung ausgeschaltet • Alarmanlage ist unscharf", "mode_home"),
}
MODE_STATES = {
    "armed_home": "home", "anwesend": "home", "zuhause": "home", "zu hause": "home", "home": "home",
    "armed_away": "away", "abwesend": "away", "away": "away", "not_home": "away",
    "armed_night": "night", "nacht": "night", "night": "night",
    "schlafen": "sleep", "sleep": "sleep",
    "armed_vacation": "vacation", "urlaub": "vacation", "vacation": "vacation", "ferien": "vacation",
    "disarmed": "disarmed",
}
MODE_SECONDS = 300
WINTER_HOURS = 5
KMH = {"km/h": 1, "m/s": 3.6, "mph": 1.609344, "kn": 1.852, "ft/s": 1.09728}

def mode_name(value):
    """Known mode, or empty for intermediate states such as arming."""
    return MODE_STATES.get(str(value).lower(), "")

def mode_event(mode):
    label, message, image = MODES[mode]
    return Event("modes:house", "modes", "Gebäude → " + label, message, {}, image)

def wind_event():
    return Event("weather:wind", "weather", "Außenbereich → Wind",
                 "Wind zu stark • Markisen und Jalousien prüfen!", {}, "wind", urgent=True)

def wind_kmh(value, unit):
    value = number(value)
    return None if value is None else value * KMH.get(str(unit or "km/h"), 1)

def pollen_event(state, limit):
    value = number(state.state)
    if value is None or value < limit:
        return None
    name = state.attributes.get("friendly_name") or state.entity_id
    return Event("weather:" + state.entity_id, "weather", "Außenbereich → " + name,
                 f"Pollenbelastung hoch (Stufe {value:g}) • Fenster geschlossen halten!", {}, "pollen")

def winter_event(limit):
    return Event("weather:winter", "weather", "Zentral → Heizung",
                 f"Seit {WINTER_HOURS} Std. unter {limit:g} °C • Winterbetrieb einstellen empfohlen!", {}, "winter")

def trash_event(names):
    return Event("reminder:trash", "reminder", "Erinnerung → Müllabfuhr",
                 f"Heute {', '.join(names) or 'Abholung'} • Tonne rausstellen!", {}, "trash")

def cooling_event(area_id, area, picture=""):
    return Event("cooling:" + area_id, "cooling", area + " → Fenster",
                 "Draußen kühler als drinnen • Fenster öffnen sinnvoll!", {}, "window_open", picture)

def vehicle_event(state, minutes, area=""):
    """An explicitly selected car which stayed open or unlocked."""
    if not (is_open(state) or state.state in {"unlocked", "open"}):
        return None
    name = state.attributes.get("friendly_name") or state.entity_id
    return Event("vehicles:" + state.entity_id, "vehicles", headline("vehicles", name, area),
                 f"Seit über {minutes:g} Min. nicht verriegelt • Fahrzeug prüfen!", {}, "vehicle", urgent=True)
