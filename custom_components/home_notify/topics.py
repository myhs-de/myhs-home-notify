"""The nine topics of the settings: each can use the phone, a spoken announcement and lamps."""

# topic -> (categories sent to the phone, categories spoken, categories lit)
TOPICS = {
    "danger": (("water", "alarm"),) * 3,
    "doorbell": (("doorbell",),) * 3,
    "openings": (("windows", "doors", "away"), ("windows", "doors", "away"), ("doors", "away")),
    "finished": (("finished", "processes"), ("finished",), ("finished",)),
    "climate": (("cooling", "weather", "humidity"),) * 3,
    "energy": (("energy",),) * 3,
    "outdoor": (("outdoor",),) * 3,
    "tech": (("battery", "updates", "offline", "warnings", "sensorcheck", "service", "newdevice"),) * 3,
    "reminder": (("reminder", "morning", "goodnight", "vehicles", "modes", "suggest"),) * 3,
}
OUTPUTS = ("topic_phone", "topic_speak", "topic_light")


def topic_of(category):
    return next((name for name, (phone, _, _) in TOPICS.items() if category in phone), None)


def shown(topic, settings, detectable):
    """The three switches as the page of a topic shows them."""
    _, speak, light = TOPICS[topic]
    lit = any(c in settings["light_categories"] for c in light)
    watched = [c for c in TOPICS[topic][0] if c in detectable]  # none watched = nothing arrives
    return {"topic_phone": topic not in settings["phone_off"]
            and (not watched or any(c in settings["categories"] for c in watched)),
            "topic_speak": any(c in settings["speak_categories"] for c in speak),
            # Windows do not flash; their sign is the red lamp in the room.
            "topic_light": settings["window_light"] if topic == "openings" else lit}


def changes(topic, settings, wanted, detectable):
    """Settings to store after saving the page. Untouched switches keep the stored detail."""
    before, result = shown(topic, settings, detectable), {}
    phone, speak, light = TOPICS[topic]
    if wanted["topic_phone"] != before["topic_phone"]:
        off = [t for t in settings["phone_off"] if t != topic]
        result["phone_off"] = off if wanted["topic_phone"] else [*off, topic]
    for switch, name, categories in (("topic_speak", "speak_categories", speak),
                                     ("topic_light", "light_categories", light)):
        if wanted[switch] != before[switch]:
            rest = [c for c in settings[name] if c not in categories and not (topic == "openings" and c == "windows")]
            result[name] = [*rest, *categories] if wanted[switch] else rest
    if topic == "openings" and wanted["topic_light"] != before["topic_light"]:
        result["window_light"] = wanted["topic_light"]
    # Something that shall be reported also has to be watched.
    if any(wanted[s] and not before[s] for s in OUTPUTS):
        missing = [c for c in phone if c in detectable and c not in settings["categories"]]
        if missing:
            result["categories"] = [*settings["categories"], *missing]
    return result
