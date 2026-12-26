import pytest

from custom_components.home_notify.speech import spoken


@pytest.mark.parametrize("title,message,said", [
    ("Büro → Dachfenster", "Regen zieht auf • Fenster schließen empfohlen!",
     "Achtung! Das Dachfenster im Büro ist noch offen. Gleich regnet es."),
    ("Büro → Dachfenster", "Wetter ungünstig • Fenster schließen empfohlen!", "Achtung! Das Dachfenster im Büro ist noch offen."),
    ("Keller → Wassersensor", "Wasser erkannt • Sofort prüfen!", "Achtung! Wasseralarm im Keller."),
    ("Flur → Rauchmelder", "Rauch erkannt • Sofort prüfen!", "Achtung! Feueralarm im Flur."),
    ("Küche → Gasmelder", "Gas erkannt • Sofort prüfen!", "Achtung! Gasalarm in der Küche."),
    ("Keller → CO-Melder", "Kohlenmonoxid erkannt • Sofort prüfen!", "Achtung! Kohlenmonoxid-Alarm im Keller."),
    ("Waschküche → Waschmaschine", "Fertig • Wäsche ausräumen!", "Die Waschmaschine ist fertig."),
    ("Flur OG → Licht", "Seit über 2 Std. an • Ausschalten empfohlen!",
     "Das Licht im Flur OG ist seit 2 Stunden an."),
    ("Bad → Fenster", "Länger als 10 Min. geöffnet • Fenster schließen empfohlen!",
     "Achtung! Das Fenster im Bad ist seit 10 Minuten offen."),
    ("Bad → Luftfeuchte", "Seit 3 Std. über 65 % • Lüften empfohlen!", "Bitte im Bad lüften."),
    ("Flur → Rauchmelder", "Nur noch 12 % • Batterie bald wechseln!",
     "Der Rauchmelder im Flur braucht eine neue Batterie."),
    ("Dachfenster → Fenster", "Regen • Fenster schließen empfohlen!", "Achtung! Das Dachfenster ist noch offen. Es regnet."),
    ("Zuhause → Niemand da", "Noch offen: Haustür • Bitte prüfen!", "Noch offen: Haustür. Bitte prüfen."),
])
def test_sentences(title, message, said):
    assert spoken(title, message) == said
