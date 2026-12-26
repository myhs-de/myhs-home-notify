import pytest

from custom_components.home_notify.speech import spoken


@pytest.mark.parametrize("title,message,said", [
    ("Büro → Dachfenster", "Regen zieht auf • Fenster schließen empfohlen!",
     "Bitte Dachfenster im Büro schließen, gleich regnet es."),
    ("Büro → Dachfenster", "Wetter ungünstig • Fenster schließen empfohlen!", "Bitte Dachfenster im Büro schließen."),
    ("Keller → Wassersensor", "Wasser erkannt • Sofort prüfen!", "Achtung, Wasser im Keller! Bitte sofort nachsehen."),
    ("Waschküche → Waschmaschine", "Fertig • Wäsche ausräumen!", "Waschmaschine in der Waschküche ist fertig."),
    ("Flur OG → Licht", "Seit über 2 Std. an • Ausschalten empfohlen!",
     "Licht im Flur OG ist seit über 2 Stunden an. Bitte ausschalten."),
    ("Bad → Fenster", "Länger als 10 Min. geöffnet • Fenster schließen empfohlen!",
     "Fenster im Bad ist seit über 10 Minuten offen. Bitte schließen."),
    ("Bad → Luftfeuchte", "Seit 3 Std. über 65 % • Lüften empfohlen!", "Bitte im Bad lüften."),
    ("Flur → Rauchmelder", "Nur noch 12 % • Batterie bald wechseln!",
     "Rauchmelder im Flur: Batterie bald wechseln, noch 12 Prozent."),
    ("Dachfenster → Fenster", "Regen • Fenster schließen empfohlen!", "Bitte Dachfenster schließen, es regnet."),
    ("Zuhause → Niemand da", "Noch offen: Haustür • Bitte prüfen!", "Noch offen: Haustür. Bitte prüfen."),
])
def test_sentences(title, message, said):
    assert spoken(title, message) == said
