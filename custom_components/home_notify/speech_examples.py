"""Examples generated from the same formatter used for real announcements."""
from .speech import spoken
from .speech_templates import GREETING_DEFAULTS, VARIANTS, CATEGORY_FIELDS

SITUATIONS = {
    "water": ("Keller → Wassersensor", "Wasser erkannt • Sofort prüfen!"),
    "smoke": ("Flur → Rauchmelder", "Rauch erkannt • Sofort prüfen!"),
    "gas": ("Küche → Gasmelder", "Gas erkannt • Sofort prüfen!"),
    "co": ("Keller → CO-Melder", "Kohlenmonoxid erkannt • Sofort prüfen!"),
    "alarm": ("Zuhause → Alarmanlage", "Alarm ausgelöst • Sofort prüfen!"),
    "doorbell": ("Eingang → Klingel", "Es hat geklingelt • Bitte nachsehen!"),
    "rain_forecast": ("Bad → Fenster", "Regen zieht auf • Fenster schließen empfohlen!"),
    "bad_weather": ("Bad → Fenster", "Regen • Fenster schließen empfohlen!"),
    "window_close": ("Bad → Fenster", "Raumluft ausgewogen • Fenster schließen empfohlen!"),
    "open_duration": ("Bad → Fenster", "Länger als 10 Min. geöffnet • Fenster schließen empfohlen!"),
    "finished": ("Waschküche → Waschmaschine", "Fertig • Wäsche ausräumen!"),
    "battery": ("Flur → Bewegungsmelder", "Nur noch 12 % • Batterie bald wechseln!"),
    "action": ("Außenbereich → Markise", "Wind zu stark • Markise einfahren empfohlen!"),
    "duration": ("Flur → Licht", "Seit über 2 Std. an • Ausschalten empfohlen!"),
}
CATEGORY_SAMPLES = {
    "windows": SITUATIONS["rain_forecast"], "doors": ("Flur → Haustür", "Länger als 5 Min. geöffnet • Tür schließen empfohlen!"),
    "away": ("Zuhause → Niemand da", "Noch offen: Haustür • Bitte prüfen!"),
    "water": SITUATIONS["water"], "alarm": SITUATIONS["smoke"], "doorbell": SITUATIONS["doorbell"],
    "updates": ("Router → Update", "Version 2.1 verfügbar • Installiert: 2.0"),
    "battery": SITUATIONS["battery"], "offline": ("Keller → Sensor", "Nicht erreichbar • Gerät prüfen!"),
    "warnings": ("Keller → Warnsensor", "Warnung • Sofort prüfen!"),
    "processes": ("Waschküche → Waschmaschine", "Läuft seit über 10 Min."),
    "finished": SITUATIONS["finished"],
    "weather": ("Außenbereich → Frost", "Frost erwartet • Pflanzen und Außenwasser schützen!"),
    "cooling": ("Bad → Fenster", "Draußen kühler als drinnen • Fenster öffnen sinnvoll!"),
    "humidity": ("Bad → Luftfeuchte", "Seit 3 Std. über 65 % • Lüften empfohlen!"),
    "energy": SITUATIONS["duration"], "outdoor": SITUATIONS["action"],
    "reminder": ("Erinnerung → Müllabfuhr", "Heute Biotonne • Tonne rausstellen!"),
    "vehicles": ("Auto → Fahrzeug", "Seit über 30 Min. nicht verriegelt • Fahrzeug prüfen!"),
    "modes": ("Gebäude → Abwesend", "Haus verlassen • Überwachung aktiv"),
    "suggest": ("Adaptive Notification → Vorschlag", "Fenster oft stummgeschaltet • Künftig nicht mehr melden?"),
    "sensorcheck": ("Keller → Sensor", "Seit 3 Tagen keine Meldung • Sensor prüfen!"),
    "service": ("Küche → Filter", "Filter bald tauschen!"),
    "newdevice": ("Adaptive Notification → Neues Gerät", "Neuer Sensor erkannt • Gerät hinzufügen?"),
    "manual": ("Adaptive Notification → Test", "Verbindung funktioniert • Nichts zu tun!"),
    "other": ("Adaptive Notification → Hinweis", "Bitte nachsehen!"),
}


def speech_examples():
    examples = {**GREETING_DEFAULTS}
    examples.update({f"voice_variant_{k}": spoken(*v) for k, v in SITUATIONS.items()})
    examples.update({f"voice_category_{k}": spoken(*v) for k, v in CATEGORY_SAMPLES.items()})
    examples.update({
        "voice_category_morning": "Guten Morgen! Es ist Freitag, der 15. September. Draußen haben wir angenehme 15 Grad. Ich wünsche dir einen schönen Tag!",
        "voice_category_goodnight": "Gute Nacht! Dein Wecker ist auf 6:15 Uhr gestellt. Bitte schließe noch das Fenster im Bad vor dem Schlafengehen.",
    })
    return examples
