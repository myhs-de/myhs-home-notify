import pytest

from custom_components.home_notify.speech import spoken


@pytest.mark.parametrize("title,message,said", [
    ("Büro → Dachfenster", "Regen zieht auf • Fenster schließen empfohlen!",
     "Dachfenster im Büro offen, gleich regnet es."),
    ("Büro → Dachfenster", "Wetter ungünstig • Fenster schließen empfohlen!", "Dachfenster im Büro noch offen."),
    ("Keller → Wassersensor", "Wasser erkannt • Sofort prüfen!", "Wasseralarm im Keller!"),
    ("Waschküche → Waschmaschine", "Fertig • Wäsche ausräumen!", "Waschmaschine fertig."),
    ("Flur OG → Licht", "Seit über 2 Std. an • Ausschalten empfohlen!",
     "Licht im Flur OG seit 2 Stunden an."),
    ("Bad → Fenster", "Länger als 10 Min. geöffnet • Fenster schließen empfohlen!",
     "Fenster im Bad seit 10 Minuten offen."),
    ("Bad → Luftfeuchte", "Seit 3 Std. über 65 % • Lüften empfohlen!", "Bitte im Bad lüften."),
    ("Flur → Rauchmelder", "Nur noch 12 % • Batterie bald wechseln!",
     "Batterie schwach: Rauchmelder im Flur."),
    ("Dachfenster → Fenster", "Regen • Fenster schließen empfohlen!", "Dachfenster offen, es regnet."),
    ("Zuhause → Niemand da", "Noch offen: Haustür • Bitte prüfen!", "Noch offen: Haustür. Bitte prüfen."),
])
def test_sentences(title, message, said):
    assert spoken(title, message) == said
