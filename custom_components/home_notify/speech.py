"""Turns the push text into a short status announcement, with the room inside the sentence."""
import re
from dataclasses import replace
from datetime import datetime

from .rules import CRITICAL
from .speech_templates import render

# Titles whose first part is a topic, not a room.
TOPICS = {"Energie", "Zuhause", "Adaptive Notification", "Home Notify", "Erinnerung", "Zentral", "Gebäude", "Router", "Fahrzeug", "Pool", "Sauna"}
# How German says "in this room"; the longest matching ending of the room name wins.
PLACES = {
    "im": ("zimmer", "bad", "flur", "büro", "keller", "raum", "bereich", "eingang", "garten", "hof", "speicher", "haus"),
    "in der": ("küche", "garage", "diele", "werkstatt", "kammer"),
    "auf der": ("terrasse",),
    "auf dem": ("balkon", "dachboden"),
}
BECAUSE = {
    "Regen": "es regnet", "Regen zieht auf": "gleich regnet es", "Frost draußen": "draußen ist Frost",
    "Raum kühlt aus": "der Raum kühlt aus", "Raumluft ausgewogen": "die Luft ist wieder gut",
    "Lüftungszeit erreicht": "genug gelüftet", "Wind zu stark": "der Wind ist zu stark",
    "Niemand zu Hause": "niemand ist zu Hause", "Läuft trotz Regen": "es regnet",
    "Draußen wärmer als drinnen": "draußen ist es wärmer", "Draußen kühler als drinnen": "draußen ist es kühler",
    "Draußen feuchter als drinnen": "draußen ist es feuchter", "Frost erwartet": "es wird Frost erwartet",
    "Wetter ungünstig": "",
}
VERBS = "schließen|öffnen|ausschalten|einfahren|prüfen|tauschen|rausstellen|schützen|einstellen|einstecken|halten|lüften"
UNITS = ((r"Min\.", "Minuten"), (r"Std\.", "Stunden"), (r"\s?°C", " Grad"), (r"\s?%", " Prozent"),
         (r"\bkW\b", "Kilowatt"), (r"\s·\s", ", "))


def readable(text):
    for pattern, word in UNITS:
        text = re.sub(pattern, word, text)
    return text.strip().rstrip("!.")


def location(place):
    if not place or place in TOPICS:
        return ""
    # "Flur OG" is still a hallway.
    name = re.sub(r"\s+(?:EG|OG|DG|KG|UG|\d+)$", "", place).lower()
    for word, endings in PLACES.items():
        if name.endswith(endings):
            return f"{word} {place}"
    # Rooms named after a person.
    return f"bei {place}"


def join(*words):
    return " ".join(w for w in words if w)


# Gender by the ending of a device name; unknown names go without article.
ARTICLES = {"das": ("fenster", "tor", "licht", "kabel"), "die": ("tür", "maschine", "markise", "heizung", "pumpe", "lampe"),
            "der": ("trockner", "spüler", "melder", "sensor", "ofen")}


def article(thing, accusative=False):
    for word, endings in ARTICLES.items():
        if thing.lower().endswith(endings):
            return f"{'den' if accusative and word == 'der' else word} {thing}"
    return thing


def upper(text):
    return text[:1].upper() + text[1:]


def spoken(title, message):
    """For example: "Achtung! Das Dachfenster im Büro ist noch offen. Es regnet." """
    place, _, thing = title.partition(" → ")
    if not thing:
        place, thing = "", place
    elif thing.lower() in place.lower():
        # Without a room the title reads "Dachfenster → Fenster".
        place, thing = "", place
    where = location(place)
    subject = join(thing, where)
    full = upper(join(article(thing), where))
    opening = thing.lower().endswith(("fenster", "tür", "tor"))
    topic = f"{place}: " if place in TOPICS - {"Zuhause", "Energie", "Adaptive Notification", "Home Notify", "Zentral", "Erinnerung"} else ""
    reason, _, advice = message.partition(" • ")
    reason = reason.strip()
    plain = reason.rstrip("!?.")
    text = readable(reason)
    advice = advice.strip().rstrip("!?.")
    done = readable(advice)
    action = re.fullmatch(rf"(.*?)\s*\b({VERBS})(?: empfohlen| sinnvoll)?", advice, re.I)
    noun, verb = (action.group(1), action.group(2).lower()) if action else ("", "")

    dangers = {"Wasser erkannt": "Wasseralarm", "Alarm ausgelöst": "Alarm", "Rauch erkannt": "Feueralarm", "Hitze erkannt": "Hitzealarm",
               "Gas erkannt": "Gasalarm", "Kohlenmonoxid erkannt": "Kohlenmonoxid-Alarm"}
    if plain in dangers:
        return f"Achtung! {join(dangers[plain], where)}."
    if plain == "Es hat geklingelt" or re.fullmatch(r"Es hat um \d{1,2}:\d{2} Uhr geklingelt", plain):
        return "Es klingelt."
    if plain == "Fertig":
        return f"{upper(article(thing))} ist fertig."
    for pattern, state in ((r"(?:Seit über|Länger als) (.*) geöffnet", "ist seit {} offen"),
                           (r"Läuft seit über (.*)", "läuft seit {}"),
                           (r"Länger als (.*) nicht (.*)", "ist seit {} nicht {}"),
                           (r"Seit über (.*)", "ist seit {}"),
                           (r"Raum seit über (.*) leer", "ist noch an, der Raum ist leer")):
        match = re.fullmatch(pattern, text)
        if match:
            sentence = f"{full} {state.format(*match.groups())}."
            return f"Achtung! {sentence}" if opening and "offen" in state else sentence
    battery = re.fullmatch(r"Nur noch (.*)", text)
    if battery:
        return f"{full} braucht eine neue Batterie."
    if action and noun != "Bitte":
        because = BECAUSE.get(plain)
        if because is None:
            because = "die Heizung läuft" if "Heizung" in plain and plain.endswith("läuft") else ""
        if verb == "lüften":
            return f"{join('Bitte', where, verb)}."
        # "Dachfenster" says more than "Fenster".
        target = thing if not noun or thing.lower().endswith(noun.lower()) else noun
        if verb == "schließen" and thing.lower().endswith(("fenster", "tür", "tor")):
            sentence = f"Achtung! {full} ist noch offen."
            return f"{sentence} {upper(because)}." if because else sentence
        first = join("Bitte", article(target, True) if target == thing else target, where, verb)
        return f"{first}, {because}." if because else f"{first}."
    sentences = f"{text}. {done}." if done else f"{text}."
    return topic + (f"{subject}: {sentences}" if where else sentences)


# Explicit wording for daily greetings: the generic short-status formatter must
# not discard the greeting, forecast or calendar information.
WEEKDAYS = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")
MONTHS = ("Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August",
          "September", "Oktober", "November", "Dezember")
DAY_WEATHER = {
    "sunny": "sonnigem Himmel", "clear-night": "klarem Himmel",
    "cloudy": "bewölktem Himmel", "partlycloudy": "leicht bewölktem Himmel",
    "rainy": "regnerischem Wetter", "pouring": "starkem Regen",
    "snowy": "Schneefall", "snowy-rainy": "Schneeregen", "fog": "Nebel",
    "windy": "windigem Wetter", "windy-variant": "windigem Wetter",
    "hail": "Hagel", "lightning": "Gewitter", "lightning-rainy": "Gewitter und Regen",
    "exceptional": "ungewöhnlichen Wetterbedingungen",
}


def degrees(value):
    rounded = round(value)
    return f"minus {abs(rounded)}" if rounded < 0 else str(rounded)


def temperature_word(value):
    if value < 0:
        return "frostige"
    if value < 10:
        return "kühle"
    if value < 15:
        return "frische"
    if value < 25:
        return "angenehme"
    if value < 30:
        return "warme"
    return "heiße"


def bin_name(name):
    """Add an article to familiar bin/calendar names without changing their meaning."""
    name = str(name).strip().rstrip(".!")
    lower = name.lower()
    if lower.startswith(("die ", "der ", "das ")):
        return lower[:3] + name[3:]
    if lower.endswith(("tonne", "sammlung", "abholung")):
        return "die " + name
    if lower.endswith(("sack", "müll", "abfall", "container")):
        return "der " + name
    if lower.endswith("papier"):
        return "das " + name
    return name


def morning_announcement(local, outdoor_temperature, high, forecast_condition, names, settings=None):
    """A natural German daily greeting, deliberately without open-window information."""
    sentences = [render("voice_morning_date", settings, wochentag=WEEKDAYS[local.weekday()],
                        tag=local.day, monat=MONTHS[local.month - 1])]
    if outdoor_temperature is not None:
        sentences.append(render("voice_morning_temp", settings, beschreibung=temperature_word(outdoor_temperature),
                                temperatur=degrees(outdoor_temperature)))
    weather = DAY_WEATHER.get(forecast_condition, "")
    if high is not None:
        sentences.append(render("voice_morning_forecast", settings, hoechsttemperatur=degrees(high),
                                wetter=weather, wetterzusatz=f" bei {weather}" if weather else ""))
    elif weather:
        sentences.append(render("voice_morning_weather", settings, wetter=weather))
    bins = [bin_name(name) for name in names if str(name).strip()]
    if bins:
        listed = ", ".join(bins[:-1]) + " und " + bins[-1] if len(bins) > 1 else bins[0]
        if len(bins) == 1 and not listed.startswith(("die ", "der ", "das ")):
            sentences.append(render("voice_morning_collection", settings, muell=listed))
        else:
            sentences.append(render("voice_morning_bins", settings, muell=listed, verb="werden" if len(bins) > 1 else "wird"))
    sentences.append(render("voice_morning_end", settings))
    return " ".join(filter(None, sentences))


def alarm_time(value, disabled_value, local):
    """Only a concrete future date and time can establish an active alarm."""
    if not value or value == disabled_value or not re.match(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}", value):
        return None
    try:
        alarm = datetime.fromisoformat(value)
        if alarm.tzinfo is None:
            alarm = alarm.replace(tzinfo=local.tzinfo)
        else:
            alarm = alarm.astimezone(local.tzinfo)
        if alarm <= local:
            return None
        return f"{alarm.hour}:{alarm.minute:02d}"
    except (ValueError, TypeError):
        return None


def window_description(name, area):
    """Describe a chosen window naturally, even if its sensor has a technical name."""
    thing = name
    if area:
        thing = re.sub(rf"(?<!\w){re.escape(area)}(?!\w)", " ", name, flags=re.I)
        thing = " ".join(thing.split()).strip(" -–:_|")
    if not thing.lower().endswith("fenster"):
        thing = "Fenster" if area else (name if "fenster" in name.lower() else "Fenster " + name)
    return join("das", thing, location(area))


def goodnight_announcement(wake_time, open_items="", windows=(), settings=None):
    sentences = [render("voice_night_start", settings)]
    if wake_time:
        sentences.append(render("voice_night_alarm", settings, uhrzeit=wake_time))
    if windows:
        listed = ", ".join(windows[:-1]) + " und " + windows[-1] if len(windows) > 1 else windows[0]
        sentences.append(render("voice_night_windows", settings, fenster=listed))
    if open_items:
        sentences.append(render("voice_night_devices", settings, geraete=open_items))
    return " ".join(filter(None, sentences))


def speech_variant(event):
    """Classify a situation for its optional custom sentence."""
    reason, _, advice = event.message.partition(" • ")
    reason = reason.rstrip("!?.")
    danger = {"Wasser erkannt": "water", "Rauch erkannt": "smoke", "Gas erkannt": "gas",
              "Kohlenmonoxid erkannt": "co", "Alarm ausgelöst": "alarm"}
    if reason in danger:
        return danger[reason]
    if event.category == "doorbell":
        return "doorbell"
    if event.category in {"windows", "doors"}:
        if reason == "Regen zieht auf":
            return "rain_forecast"
        if reason in {"Wetter ungünstig", "Regen"}:
            return "bad_weather"
        if "geöffnet" in reason:
            return "open_duration"
        if "schließen" in advice:
            return "window_close"
    if reason == "Fertig":
        return "finished"
    if event.category == "battery":
        return "battery"
    if re.match(r"(?:Seit über|Länger als|Läuft seit über|Raum seit über) ", reason):
        return "duration"
    if re.fullmatch(rf"(.*?)\s*\b({VERBS})(?: empfohlen| sinnvoll)?", advice.rstrip("!?.") , re.I):
        return "action"
    return ""


TEST_MARK = "[TEST] "


def event_speech(event, settings):
    """A test sounds like the real message. Only dangers are announced as a test."""
    if not event.title.startswith(TEST_MARK):
        return real_speech(event, settings)
    text = real_speech(replace(event, title=event.title.removeprefix(TEST_MARK)), settings)
    return "Testmeldung. " + text if event.category in CRITICAL else text


def real_speech(event, settings):
    """Every event may be edited by situation, category or a general fallback."""
    standard = event.speech or spoken(event.title, event.message)
    place, _, thing = event.title.partition(" → ")
    if not thing:
        place, thing = "", place
    elif thing.lower() in place.lower():
        place, thing = "", place
    reason, _, advice = event.message.partition(" • ")
    context = dict(standard=standard, titel=event.title, meldung=readable(event.message),
                   raum=place, ort=location(place), geraet=thing, objekt=article(thing),
                   grund=readable(reason), hinweis=readable(advice))
    variant = speech_variant(event) if event.category not in {"morning", "goodnight"} else ""
    keys = [f"voice_variant_{variant}", f"voice_category_{event.category}", "voice_category_other"]
    for key in keys:
        if settings.get(key):
            return render(key, settings, fallback="{standard}", **context)
    return standard
