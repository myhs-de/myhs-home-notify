"""Independent notification outputs with backwards-compatible topic preferences."""

# Keep the old combined identifiers exclusively as migration aliases.
LEGACY = {
    "danger": ("water", "alarm"),
    "openings": ("windows", "doors", "away"),
    "finished": ("process_running", "process_done"),
    "climate": ("cooling", "weather", "humidity"),
    "tech": ("battery", "updates", "offline", "warnings", "sensorcheck", "service", "newdevice"),
    "reminder": ("trash", "morning", "goodnight", "vehicles", "modes", "suggest"),
}
TOPIC_GROUPS = {
    "daily": ("wake_alarm", "morning", "goodnight", "trash", "modes", "vehicles", "suggest"),
    "safety": ("water", "alarm", "doorbell", "calls"),
    "home": ("windows", "doors", "away", "cooling", "weather", "humidity"),
    "devices": ("process_running", "process_done", "energy", "outdoor"),
    "maintenance": ("battery", "updates", "offline", "warnings", "sensorcheck", "service", "newdevice", "manual"),
}
# topic -> (phone categories, audio categories, light categories)
TOPICS = {
    t: (({"process_running": "processes", "process_done": "finished", "trash": "reminder"}.get(t, t),),) * 3
    for group in TOPIC_GROUPS.values() for t in group
}
# Open-window light is the separate steady, room-specific indication.
TOPICS["windows"] = (("windows",), ("windows",), ())
OUTPUTS = ("topic_phone", "topic_speak", "topic_light")


def topic_of(category):
    return next((name for name, (phone, _, _) in TOPICS.items() if category in phone), None)


def expanded_phone_off(settings):
    """Expand former groups without turning on any previously muted outputs."""
    return list(dict.fromkeys(t for name in settings.get("phone_off", [])
                              for t in LEGACY.get(name, (name,))))


def phone_disabled(category, settings):
    return topic_of(category) in expanded_phone_off(settings)


def shown(topic, settings, detectable):
    _, speak, light = TOPICS[topic]
    watched = [c for c in TOPICS[topic][0] if c in detectable]
    return {"topic_phone": topic not in expanded_phone_off(settings)
            and (not watched or any(c in settings["categories"] for c in watched)),
            "topic_speak": any(c in settings["speak_categories"] for c in speak),
            "topic_light": settings["window_light"] if topic == "windows"
            else any(c in settings["light_categories"] for c in light)}


def changes(topic, settings, wanted, detectable):
    """Change only the chosen category, never its former group siblings."""
    before, result = shown(topic, settings, detectable), {}
    phone, speak, light = TOPICS[topic]
    if wanted["topic_phone"] != before["topic_phone"]:
        off = [t for t in expanded_phone_off(settings) if t != topic]
        result["phone_off"] = off if wanted["topic_phone"] else [*off, topic]
    for switch, name, categories in (("topic_speak", "speak_categories", speak),
                                     ("topic_light", "light_categories", light)):
        if wanted[switch] != before[switch]:
            rest = [c for c in settings[name] if c not in categories and not (topic == "windows" and c == "windows")]
            result[name] = [*rest, *categories] if wanted[switch] else rest
    if topic == "windows" and wanted["topic_light"] != before["topic_light"]:
        result["window_light"] = wanted["topic_light"]
    if any(wanted[s] and not before[s] for s in OUTPUTS):
        missing = [c for c in phone if c in detectable and c not in settings["categories"]]
        if missing:
            result["categories"] = [*settings["categories"], *missing]
    return result
