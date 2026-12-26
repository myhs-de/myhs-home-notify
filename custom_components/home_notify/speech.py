"""Turns the push text into a short status announcement, with the room inside the sentence."""
import re

# Titles whose first part is a topic, not a room.
TOPICS = {"Energie", "Zuhause", "Home Notify", "Erinnerung", "Zentral", "Gebäude", "Router", "Fahrzeug", "Pool", "Sauna"}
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


def spoken(title, message):
    """For example: "Bitte Dachfenster im Büro schließen, es regnet." """
    place, _, thing = title.partition(" → ")
    if not thing:
        place, thing = "", place
    elif thing.lower() in place.lower():
        # Without a room the title reads "Dachfenster → Fenster".
        place, thing = "", place
    where = location(place)
    subject = join(thing, where)
    topic = f"{place}: " if place in TOPICS - {"Zuhause", "Energie", "Home Notify", "Zentral", "Erinnerung"} else ""
    reason, _, advice = message.partition(" • ")
    reason = reason.strip()
    plain = reason.rstrip("!?.")
    text = readable(reason)
    advice = advice.strip().rstrip("!?.")
    done = readable(advice)
    action = re.fullmatch(rf"(.*?)\s*\b({VERBS})(?: empfohlen| sinnvoll)?", advice, re.I)
    noun, verb = (action.group(1), action.group(2).lower()) if action else ("", "")

    if plain in ("Wasser erkannt", "Alarm ausgelöst"):
        return f"{join(plain.split()[0] + 'alarm', where)}!"
    if plain == "Es hat geklingelt":
        return "Es klingelt."
    if plain == "Fertig":
        return f"{thing} fertig."
    for pattern, state in ((r"(?:Seit über|Länger als) (.*) geöffnet", "seit {} offen"),
                           (r"Läuft seit über (.*)", "läuft seit {}"),
                           (r"Länger als (.*) nicht (.*)", "seit {} nicht {}"),
                           (r"Seit über (.*)", "seit {}"),
                           (r"Raum seit über (.*) leer", "noch an, Raum leer")):
        match = re.fullmatch(pattern, text)
        if match:
            return f"{subject} {state.format(*match.groups())}."
    battery = re.fullmatch(r"Nur noch (.*)", text)
    if battery:
        return f"Batterie schwach: {subject}."
    if action and noun != "Bitte":
        because = BECAUSE.get(plain)
        if because is None:
            because = "die Heizung läuft" if "Heizung" in plain and plain.endswith("läuft") else ""
        if verb == "lüften":
            return f"{join('Bitte', where, verb)}."
        # "Dachfenster" says more than "Fenster".
        target = thing if not noun or thing.lower().endswith(noun.lower()) else noun
        if verb == "schließen" and thing.lower().endswith(("fenster", "tür", "tor")):
            return f"{subject} offen, {because}." if because else f"{subject} noch offen."
        first = join("Bitte", target, where, verb)
        return f"{first}, {because}." if because else f"{first}."
    sentences = f"{text}. {done}." if done else f"{text}."
    return topic + (f"{subject}: {sentences}" if where else sentences)
