from custom_components.home_notify.speech import spoken


def test_sentences():
    assert spoken("Büro → Dachfenster", "Wetter ungünstig • Fenster schließen empfohlen!") == \
        "Büro. Das Wetter ist ungünstig. Bitte das Dachfenster schließen."
    assert spoken("Küche → Wassermelder", "Wasser erkannt • Sofort prüfen!") == \
        "Küche, Wassermelder. Achtung, es wurde Wasser erkannt. Bitte sofort nachsehen."
    assert spoken("Flur → Waschmaschine", "Fertig • Wäsche ausräumen!") == \
        "Flur. Waschmaschine ist fertig. Du kannst die Wäsche ausräumen."
    assert spoken("Bad → Fenster", "Länger als 10 Min. geöffnet • Fenster schließen empfohlen!") == \
        "Bad. Das Fenster ist seit über 10 Minuten offen. Bitte das Fenster schließen."
    assert spoken("Garten → Bewässerung", "Läuft seit über 60 Min. • Ausschalten empfohlen!") == \
        "Garten. Bewässerung läuft seit über 60 Minuten. Bitte ausschalten."
