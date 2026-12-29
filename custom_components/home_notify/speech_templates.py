"""Editable speech templates with a deliberately small, safe placeholder syntax."""
from string import Formatter

GREETING_DEFAULTS = {
    "voice_morning_date": "Guten Morgen! Es ist {wochentag}, der {tag}. {monat}.",
    "voice_morning_temp": "Draußen haben wir {beschreibung} {temperatur} Grad.",
    "voice_morning_forecast": "Im Laufe des Tages erwarten wir bis zu {hoechsttemperatur} Grad{wetterzusatz}.",
    "voice_morning_weather": "Im Laufe des Tages rechnen wir mit {wetter}.",
    "voice_morning_bins": "Und heute nicht vergessen: {muell} {verb} geleert.",
    "voice_morning_collection": "Und heute nicht vergessen: Abholung von {muell}.",
    "voice_morning_end": "Ich wünsche dir einen schönen Tag!",
    "voice_night_start": "Gute Nacht!",
    "voice_night_alarm": "Dein Wecker ist auf {uhrzeit} Uhr gestellt.",
    "voice_night_windows": "Bitte schließe noch {fenster} vor dem Schlafengehen.",
    "voice_night_devices": "Bitte prüfe noch: {geraete}.",
}
GREETING_FIELDS = {
    "voice_morning_date": ("wochentag", "tag", "monat"),
    "voice_morning_temp": ("beschreibung", "temperatur"),
    "voice_morning_forecast": ("hoechsttemperatur", "wetter", "wetterzusatz"),
    "voice_morning_weather": ("wetter",),
    "voice_morning_bins": ("muell", "verb"),
    "voice_morning_collection": ("muell",),
    "voice_morning_end": (),
    "voice_night_start": (),
    "voice_night_alarm": ("uhrzeit",),
    "voice_night_windows": ("fenster",),
    "voice_night_devices": ("geraete",),
}
# Optional situation-specific overrides precede general category overrides.
VARIANTS = {
    "voice_variant_water": "Wasseralarm",
    "voice_variant_smoke": "Rauchalarm",
    "voice_variant_gas": "Gasalarm",
    "voice_variant_co": "Kohlenmonoxid-Alarm",
    "voice_variant_alarm": "Alarmanlage",
    "voice_variant_doorbell": "Klingel",
    "voice_variant_rain_forecast": "Regen zieht auf",
    "voice_variant_bad_weather": "Regen / ungünstiges Wetter",
    "voice_variant_window_close": "Fenster oder Tür schließen",
    "voice_variant_open_duration": "Fenster oder Tür zu lange offen",
    "voice_variant_finished": "Vorgang fertig",
    "voice_variant_battery": "Batterie schwach",
    "voice_variant_action": "Sonstige Handlungsempfehlung",
    "voice_variant_duration": "Sonstiger Zeithinweis",
}
CATEGORIES = {
    "windows": "Fenster", "doors": "Türen", "away": "Niemand zu Hause",
    "water": "Wasser", "alarm": "Alarm", "doorbell": "Klingel",
    "updates": "Updates", "battery": "Batterie", "offline": "Offline",
    "warnings": "Warnsensoren", "processes": "Vorgänge", "finished": "Fertig",
    "weather": "Wetter", "cooling": "Lüften / Kühlung", "humidity": "Luftfeuchte",
    "energy": "Energie", "outdoor": "Garten / Freizeit", "reminder": "Erinnerungen / Müll",
    "morning": "Morgenansage (komplett)", "goodnight": "Gute-Nacht-Ansage (komplett)",
    "vehicles": "Fahrzeuge", "modes": "Hausmodus", "suggest": "Vorschläge",
    "sensorcheck": "Sensorprüfung", "service": "Wartung", "newdevice": "Neue Geräte",
    "manual": "Manuelle Nachrichten",
}
CATEGORY_FIELDS = {"voice_category_" + category: title for category, title in CATEGORIES.items()}
GENERAL_FIELDS = ("standard", "titel", "meldung", "raum", "ort", "geraet", "objekt", "grund", "hinweis")
TEMPLATE_DEFAULTS = {
    **GREETING_DEFAULTS,
    **{key: "" for key in VARIANTS},
    **{key: "" for key in CATEGORY_FIELDS},
    "voice_category_other": "",
}


def allowed_fields(key):
    return GREETING_FIELDS.get(key, GENERAL_FIELDS)


def valid_template(key, value):
    """No Jinja, expressions, property access, conversion, or format specifiers."""
    try:
        for _, name, spec, conversion in Formatter().parse(value):
            if name is not None and (name not in allowed_fields(key) or spec or conversion):
                return False
    except (ValueError, TypeError):
        return False
    return True


def render(key, settings=None, *, fallback=None, **values):
    default = TEMPLATE_DEFAULTS.get(key, "") if fallback is None else fallback
    template = (settings or {}).get(key) or default
    if not valid_template(key, template):
        template = default
    try:
        text = template.format_map(values)
    except (KeyError, ValueError, TypeError):
        text = default.format_map(values)
    return " ".join(text.split())
