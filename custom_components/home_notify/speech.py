"""Turns the short push text into sentences which sound natural when read aloud."""
import re

# What a message recommends, said as a request.
ADVICE = {
    "Ausschalten empfohlen": "Bitte ausschalten", "Sofort prüfen": "Bitte sofort nachsehen",
    "Bitte prüfen": "Bitte kurz nachsehen", "Jetzt nachsehen": "Bitte nachsehen",
    "Wäsche ausräumen": "Du kannst die Wäsche ausräumen", "Geschirr ausräumen": "Du kannst das Geschirr ausräumen",
    "Alles erledigt": "Alles erledigt", "Viel Spaß": "Viel Spaß", "Kabel kann ab": "Das Kabel kann ab",
    "Stecker kann abgezogen werden": "Der Stecker kann abgezogen werden",
    "Jetzt Geräte starten": "Jetzt lohnt es sich, Geräte zu starten", "Bald wechseln": "Bitte bald wechseln",
    "Batterie bald wechseln": "Bitte bald die Batterie wechseln", "Bitte nachsehen": "Bitte nachsehen",
}
OBJECTS = {"Fenster": "das Fenster", "Tür": "die Tür", "Tor": "das Tor", "Markise": "die Markise",
           "Markisen und Jalousien": "Markisen und Jalousien", "Beschattung": "die Beschattung",
           "Filter": "den Filter", "Bewässerung": "die Bewässerung", "Tonne": "die Tonne",
           "Sensor": "den Sensor", "Gerät": "das Gerät", "Wasser": "das Wasser",
           "Fahrzeug": "das Fahrzeug", "Pflanzen und Außenwasser": "Pflanzen und Außenwasser",
           "Abdeckung und Heizung": "Abdeckung und Heizung", "Winterbetrieb": "den Winterbetrieb"}
REASONS = {
    "Wetter ungünstig": "Das Wetter ist ungünstig", "Regen": "Es regnet", "Regen zieht auf": "Gleich regnet es",
    "Frost draußen": "Draußen ist Frost", "Frost erwartet": "Es wird Frost erwartet",
    "Raum kühlt aus": "Der Raum kühlt aus", "Raumluft ausgewogen": "Die Luft ist wieder gut",
    "Lüftungszeit erreicht": "Es wurde genug gelüftet", "Wind zu stark": "Der Wind ist zu stark",
    "Niemand zu Hause": "Niemand ist zu Hause", "Läuft trotz Regen": "Die Anlage läuft, obwohl es regnet",
    "Draußen wärmer als drinnen": "Draußen ist es wärmer als drinnen",
    "Draußen kühler als drinnen": "Draußen ist es kühler als drinnen",
    "Draußen feuchter als drinnen": "Draußen ist es feuchter als drinnen",
    "Wasser erkannt": "Achtung, es wurde Wasser erkannt", "Alarm ausgelöst": "Achtung, der Alarm wurde ausgelöst",
    "Temperatur erreicht": "Die Temperatur ist erreicht", "Wechsel fällig": "Ein Wechsel ist fällig",
}
UNITS = ((r"Min\.", "Minuten"), (r"Std\.", "Stunden"), (r"\s?°C", " Grad"), (r"\s?%", " Prozent"),
         (r"\bkW\b", "Kilowatt"), (r"\s·\s", ", "))
VERBS = "schließen|öffnen|ausschalten|einfahren|prüfen|tauschen|rausstellen|schützen|einstellen|einstecken|halten|lüften"


def readable(text):
    for pattern, word in UNITS:
        text = re.sub(pattern, word, text)
    return text.strip().rstrip("!.")


def request(advice, thing):
    advice = advice.strip().rstrip("!?.")
    if advice in ADVICE:
        return ADVICE[advice]
    match = re.fullmatch(rf"(.*?)\s*\b({VERBS})(?: empfohlen| sinnvoll)?", advice, re.I)
    if not match:
        return readable(advice)
    noun, verb = match.group(1), match.group(2).lower()
    said = OBJECTS.get(noun, noun)
    # "Dachfenster" says more than "Fenster".
    if noun == "Fenster" and thing.lower().endswith("fenster"):
        said = "das " + thing
    return " ".join(x for x in ("Bitte", readable(said), verb) if x)


def named(thing):
    """The device with its article where German grammar makes that certain."""
    low = thing.lower()
    for ending, article in (("fenster", "Das"), ("tür", "Die"), ("tor", "Das"), ("licht", "Das")):
        if low.endswith(ending):
            return f"{article} {thing}"
    return thing


def reason_sentence(reason, thing):
    plain = reason.strip().rstrip("!?.")
    if plain in REASONS:
        return REASONS[plain]
    text = readable(reason)
    device = named(thing)
    if text == "Fertig":
        return f"{device} ist fertig"
    if text == "Nicht erreichbar":
        return f"{device} ist nicht erreichbar"
    for pattern, sentence in (
            (r"(?:Seit über|Länger als) (.*) geöffnet", "{0} ist seit über {1} offen"),
            (r"(?:Seit über|Länger als) (.*)", "{0} ist seit über {1}"),
            (r"Läuft seit über (.*)", "{0} läuft seit über {1}"),
            (r"Seit (.*? (?:Stunden|Tagen)) ((?:über|unter) .*)", "{0} liegt seit {1} {2}"),
            (r"Seit (.*) keine Meldung", "{0} hat sich seit {1} nicht gemeldet")):
        match = re.fullmatch(pattern, text)
        if match:
            return sentence.format(device, *match.groups())
    if text.startswith("Raum seit"):
        return "Der " + text.replace("Raum ", "Raum ist ", 1)
    match = re.fullmatch(r"Nur noch (.*)", text)
    if match:
        return f"Die Batterie hat nur noch {match.group(1)}"
    match = re.fullmatch(r"(Heute|Morgen) (.*)", text)
    if match:
        return f"{match.group(1)} wird {match.group(2)} abgeholt"
    return text


def spoken(title, message):
    """For example: "Büro. Das Wetter ist ungünstig. Bitte das Dachfenster schließen." """
    place, _, thing = title.partition(" → ")
    if not thing:
        place, thing = "", place
    reason, _, advice = message.partition(" • ")
    sentences = [reason_sentence(reason, thing)]
    if advice:
        sentences.append(request(advice, thing))
    # Name the device up front only if the sentences do not already do it.
    if thing and thing.lower() not in " ".join(sentences).lower():
        place = f"{place}, {thing}" if place else thing
    return " ".join(p + ("" if p.endswith(("!", "?", ".")) else ".") for p in [place, *sentences] if p)
