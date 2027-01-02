# Adaptive Notification

Deutschsprachige Benachrichtigungs-Integration für Home Assistant. Sie meldet nur,
was wirklich wichtig ist, immer im gleichen Aufbau mit Foto und Ton, und räumt
erledigte Meldungen selbst wieder weg. Sie nutzt die Companion-App als Push-Kanal:
keine neue App, kein zusätzlicher Dienst.

Früher hieß sie „Home Notify“. Der interne Name `home_notify` bleibt, damit Einstellungen,
Entitäten und Aktionen wie `home_notify.send` ohne Änderung weiterlaufen.

**Status:** Beta, ab Home Assistant 2026.10. Die Zustellung auf echten Geräten bitte
zuerst mit der Aktion **Testnachricht senden** prüfen.

## Installation

1. In HACS über das Drei-Punkte-Menü **Benutzerdefinierte Repositories** öffnen,
   `https://github.com/myhs-de/myhs-home-notify` mit dem Typ **Integration**
   hinzufügen und **Adaptive Notification** herunterladen.
2. Home Assistant **neu starten**.
3. Einstellungen → Geräte & Dienste → Integration hinzufügen → **Adaptive Notification**.
4. Eine Person auswählen, etwa `person.max`, und ihre Companion-App bestätigen.
5. Nach dem Neustart steht **Adaptive Notification** in der Seitenleiste (nur für Administratoren). Dort liegen alle Einstellungen auf einer Seite: Geräte, Meldungen, Ausprobieren, Erweitert. Dasselbe gibt es auch unter **Konfigurieren**:

| Menü | Inhalt |
|---|---|
| Meine Geräte | Handys, Lautsprecher, Lampen, Sprachausgabe, Klingel, Wetter, überwachte Geräte. Einmal wählen. |
| Meldungen | Neun Themen, jedes mit drei Schaltern: *Aufs Handy*, *Ansage*, *Licht* |
| Ruhezeit und Gastmodus | Ruhezeiten, Gastmodus-Schalter und ruhige Bereiche |
| Testen | Beispiel senden, *Was wird überwacht?* |
| Erweitert | Wartezeiten, Grenzwerte, Sensoren, Töne, Bilder |

Pro Person gibt es ein Profil. Manuell geht es auch: den Ordner
`custom_components/home_notify` nach `/config/custom_components/home_notify` kopieren
und Home Assistant neu starten.

### Welche Push-Aktion?

Adaptive Notification braucht `notify.mobile_app_...`, damit es die erweiterten
Companion-App-Daten (Tag, Gruppe, Live-Aktivität) übergeben kann.
Die Aktion ist nicht dasselbe wie die Entität `notify.iphone_max`!
Unter Entwicklerwerkzeuge → Aktionen nach `notify.mobile_app_` suchen.
Ist keine passende Aktion vorhanden, Companion-App-Registrierung und
Benachrichtigungsberechtigung prüfen und gegebenenfalls Home Assistant neu
starten. Adaptive Notification nutzt nicht pauschal `notify.notify`.

Pro Person wird ein Profil angelegt; unter dessen **Konfigurieren**-Schaltfläche
können Geräte und Einstellungen jederzeit geändert werden. Beim Gerätewechsel
dort das neue Handy auswählen, nicht jede Automation ändern.
Weitere Personen werden über „Integration hinzufügen“ eingerichtet.
Die Person repräsentiert den zugeordneten HA-Benutzer; die App-Ziele werden
zentral einmalig bestätigt. Echte benutzerbasierte App-Push-Zustellung ohne
geeignetes Gerät gibt es nicht.

## Nachrichten

| Titel | Nachricht |
| --- | --- |
| Badezimmer → Dachfenster | Wetter ungünstig • Fenster schließen empfohlen! |
| Büro → Fenster | Draußen kühler als drinnen • Fenster öffnen sinnvoll! |
| Waschküche → Waschmaschine | Fertig • Wäsche ausräumen! |
| Zuhause → Niemand da | Noch offen: Dachfenster, Garagentor • Bitte prüfen! |
| Keller → Wassersensor | Wasser erkannt • Sofort prüfen! |
| Flur → Bewegungsmelder | Nur noch 12 % • Batterie bald wechseln! |

Der Raum kommt aus dem **Bereich** in Home Assistant. Neue Daten ersetzen dieselbe
Nachricht, erledigte Meldungen werden entfernt.

### Automatisch

| Ereignis | Wann |
| --- | --- |
| Fenster, Schiebe-, Terrassen- und Balkontüren | nach Wetter und Raumklima, siehe unten |
| Türen, Garagentor | länger als 5 Minuten offen |
| Niemand zu Hause | sobald alle Personen weg sind und etwas offen ist |
| Batterie | unter 20 % |
| Wasser, Rauch, Gas, Alarmanlage | sofort, auch während der Ruhezeit |
| Updates | sobald verfügbar |

### Nach Auswahl in den Einstellungen

| Ereignis | Wann |
| --- | --- |
| Laufende Vorgänge | Start leise, am Ende „Fertig“; Timer nur, wenn sie abgelaufen sind |
| Hausmodus | bei Wechsel der Alarmanlage oder einer Auswahlliste, 5 Minuten sichtbar |
| Müllabfuhr | an Abholtagen von 7 bis 11 Uhr |
| Fahrzeug | Tür oder Schloss länger als 30 Minuten offen |
| Wind | über dem eingestellten Grenzwert |
| Pollen | ab Stufe 3, nur bei Tageslicht |
| Winterbetrieb | 5 Stunden unter der eingestellten Außentemperatur |
| Offline, weitere Warnsensoren | nach Auswahl der Entitäten |

## Intelligentes Lüften

Die Lüftungszeit richtet sich nach der Außentemperatur:

| Außen | frühestens | spätestens |
| --- | --- | --- |
| bis 0 °C | 5 Min. | 10 Min. |
| bis 8 °C | 7 Min. | 15 Min. |
| bis 15 °C | 10 Min. | 20 Min. |
| bis 22 °C | 12 Min. | 25 Min. |
| darüber | 15 Min. | 30 Min. |

- Regen, Gewitter, Schnee oder zu starker Wind melden sofort. Regen in den nächsten
  zwei Stunden wird angekündigt, wenn die Wetter-Integration stündliche Vorhersagen hat
  und das jeweilige Fenster seit mindestens 5 Minuten offen ist. Die Mindestzeit lässt
  sich unter *Erweitert → Fenster und Türen* ändern (0 = sofort). Bei bereits
  eingetretenem Regen oder Unwetter bleibt die sofortige Warnung erhalten.
- Temperatur und Feuchte im Raum werden automatisch verwendet: zuerst die Sensoren, die
  dem Bereich zugeordnet sind, sonst ein Gerät im Bereich, das beides misst.
- Solange die Außenluft einen warmen Raum sinnvoll kühlt, gibt es keine Zeitgrenze.
- Pro Öffnung kommt eine Empfehlung, danach höchstens noch eine Wetterwarnung.
- Ohne Wetterdaten gilt eine feste Zeit (Standard 10 Minuten).

## Die Seite in der Seitenleiste

- **Übersicht:** was gerade gemeldet ist, was zuletzt kam und ob die Alarmanlage überwacht wird. Wurde eine gewählte
  Entität umbenannt, steht sie hier rot und lässt sich an allen Stellen auf einmal ersetzen.
- **Ablauf & Test:** je Meldungsart ein Bild vom Auslöser bis zu Handy, Ansage und Licht, so wie es gerade gilt.
  Darunter die Testmeldungen.
- **Meldungen, Geräte, Einstellungen:** dieselben Angaben wie unter *Konfigurieren*.
- **Sichern & Einfügen:** die Einrichtung als Text. Eigene Töne und der Display-Code sind nicht dabei.

## Nur relevante Entitäten

Ausgeblendet werden Fenster, Türen und Batterien von Fahrzeugen, geschätzte
Fenstererkennung von Thermostaten, Türen von Haushaltsgeräten, Batterien von Handys,
Saugrobotern und Stromspeichern, Gruppen mit einzeln gemeldeten Mitgliedern und nicht
ausgewählte Timer. Wasser, Rauch und Alarm werden nie ausgeblendet.

Die Erkennung kann sich irren. **Konfigurieren → Vorschau** zeigt, was überwacht und was
warum ausgeblendet wird. Mit **Trotz Filter immer melden** und **Nicht überwachte
Entitäten** lässt sich das ändern.

## Knöpfe und Empfänger

- **Knöpfe** (Nachricht gedrückt halten): „Später erinnern“ (60 Minuten), „Heute stumm“,
  bei Wasser und Alarm „Quittieren“, bei einem Fahrzeug-Schloss (`lock.*`) „Jetzt verriegeln“.
  Verriegeln verlangt ein entsperrtes iPhone. Entriegeln gibt es nicht.
- **Nur zu Hause:** Fenster, Türen und „Fenster öffnen“ kommen nur an, wenn die Person daheim ist.
- **Fremde Zimmer:** unter *Empfänger* die Bereiche wählen, die nicht an diese
  Person gemeldet werden. Wasser und Alarm kommen immer.
- **Nachhaken:** Wasser und Alarm wiederholen sich alle 5 Minuten (höchstens 12-mal),
  bis „Quittieren“ gedrückt wird oder die Ursache weg ist.

## Klingel, Gute-Nacht-Check, Frost, Fertig per Strom

| Funktion | Einrichten |
| --- | --- |
| Klingel mit Kamerabild | *Haus* → Klingel und Kamera wählen |
| Gute-Nacht-Check | um 22:30 Uhr, beim Modus „Schlafen“ oder alternativ beim Einschalten eines eigenen Nachtmodus-Schalters; Weckeransage und Kontrolle offener Öffnungen sowie ausgewählter Geräte |
| Frostwarnung | abends einmal je Kälteperiode (ab 2 °C); offene Fenster bei Frost melden dringend |
| Fertig per Stromverbrauch | *Geräte* → Leistungssensor; unter 5 Watt für 5 Minuten gilt als fertig |

Macht die Waschmaschine längere Pausen, die Wartezeit erhöhen.

## Schlaue Helfer

| Funktion | Verhalten |
| --- | --- |
| Heizung bei offenem Fenster | nach 5 Minuten, wenn ein Thermostat im selben Bereich heizt |
| Stumme Sensoren | Wasser-, Rauch- und Gasmelder: 1 Stunde nicht erreichbar oder 3 Tage ohne Meldung |
| Schimmelschutz | Raum 6 Stunden über 65 % Feuchte; Außenbereiche zählen nicht |
| Morgenüberblick | 7 Uhr: Datum, Außentemperatur, Tageswetter und Müllabholung als natürliche Ansage; Offenes nur in der Handyübersicht |
| Müll am Vorabend | ab 19 Uhr |
| Lernen | nach „Heute stumm“ an 3 Tagen kommt der Vorschlag, die Meldung abzustellen |

Alles steht unter **Konfigurieren** (bei den Themen Fenster und Wetter, Haus, Geräte, Empfänger). Abgeschaltete Meldungen zeigt die
Vorschau; `home_notify.reset_learned` holt sie zurück. Meldet sich ein Sensor nur selten,
die Zahl der Tage erhöhen.

## Energie

| Was | Wann |
| --- | --- |
| Licht | 2 Stunden an, oder 30 Minuten in einem Raum ohne Bewegung |
| Weitere Geräte (ausgewählt) | 4 Stunden an |
| Niemand zu Hause | nach 5 Minuten |
| Klimaanlage oder Heizung bei offenem Fenster | nach 5 Minuten |

Beim Licht gibt es **eine Meldung pro Raum**, zum Beispiel „Flur → Licht“ und
„Seit über 2 Std. an • Ausschalten empfohlen!“. „Ausschalten“ schaltet die Lichter dieses Raums aus.
Lampen ohne Raum und andere Geräte werden einzeln gemeldet. LED- und Statuslampen und Lichtgruppen werden übersprungen.
Lichter, die absichtlich an bleiben, unter *Erweitert → Filter → Nie melden* eintragen.

## Garten, Freizeit, PV und Fahrzeug

Jede Funktion ist erst aktiv, wenn du dafür eine Entität auswählst.

| Was | Wann | Knopf |
| --- | --- | --- |
| PV-Überschuss | 10 Minuten über 1,5 kW, höchstens einmal am Tag | |
| Fahrzeug | abends nicht eingesteckt und Akku niedrig; Laden fertig | |
| Markise | draußen bei Regen | Einfahren |
| Beschattung | Sonne und Raum ab 25 °C | Schließen |
| Garagentor | offen (über *Offene Türen*) | Schließen |
| Bewässerung | läuft trotz Regen oder länger als 60 Minuten | Ausschalten |
| Sauna | bereit ab 80 °C; länger als 3 Stunden an | Ausschalten |
| Pool | pH außerhalb 7,0 bis 7,6; Temperatur unter deinem Grenzwert | |
| Lüftungsfilter | Sensor meldet Wechsel oder Restwert bis 10 | |

Mit *Rot, bis das Fenster zu ist* (unter *Erweitert → Licht*) bleibt das Rot nach einer Empfehlung zum Schließen auch dann, wenn die Empfehlung wegfällt. Präsenz und Ruhezeit gelten weiterhin.

## Nur ausgewählte Geräte

Unter *Meine Geräte → Überwachte Geräte* kannst du selbst festlegen, was überwacht wird. Es gibt je ein Feld für Fenster, Türen und Tore, Wassermelder, Rauch/Gas/Alarmanlage, Batterien, Updates, Lichter und Timer; jedes bietet nur passende Geräte an. Die Liste ist schon mit dem gefüllt, was heute überwacht wird; du entfernst, was du nicht willst. Neue Geräte werden dann ignoriert. Nur bei neuen Wasser-, Rauch- und Gasmeldern kommt einmal der Hinweis *Neuer Melder gefunden* mit den Knöpfen *Hinzufügen* und *Ignorieren*. **Solange du nicht hinzufügst, löst ein neuer Melder keinen Alarm aus.** Was du in anderen Einstellungen namentlich gewählt hast (z. B. Fahrzeuge oder Leistungssensoren), zählt immer.

## Gefahrenmelder

**Hitzealarm:** Wähle unter *Erweitert → Alarmstufen und Hitze* Temperaturfühler in Räumen. Ab 43 °C
(einstellbar), 10 Sekunden lang, gilt das wie Feuer, auch ohne Rauchmelder. Ohne Auswahl ist er aus.
Heizkessel, Solar und Dachboden werden auch ohne Gefahr heiß, sie gehören nicht in die Liste.

**Einbruch in Stufen:** Löst die Alarmanlage aus, wird es nach und nach lauter. So lässt sich ein
Fehlalarm beenden, bevor ihn die Straße hört. Der Countdown der Alarmanlage kommt davor.

| Nach | Was passiert |
| --- | --- |
| sofort | Handy und Displays |
| 20 Sekunden | Ton oder Ansage |
| 40 Sekunden | Licht |
| 90 Sekunden | Sirene innen (*Eigene Klingel- und Alarmtöne → Alarm auslösen*) |
| 150 Sekunden | Sirene außen, höchstens 3 Minuten lang |
| 5 Minuten | weitere Handys, zum Beispiel Nachbarn |
| 15 Minuten | alles wieder still, nur das Handy erinnert weiter |

*Quittieren* auf einem Handy oder Display und Unscharfschalten beenden Ton, Licht und Sirenen im ganzen
Haus. Ausgeschaltet wird nur eine Sirene, die der Einbruchalarm selbst eingeschaltet hat. Sirenen, die die
Alarmanlage steuert, bleiben davon unberührt. Feuer, Hitze, Gas und Wasser sind immer sofort laut.
Abschalten lassen sich die Stufen auf derselben Seite, dann ist auch der Einbruch sofort laut.

Wasser wird erst gemeldet, wenn der Melder 30 Sekunden durchgehend auslöst (einstellbar unter *Erweitert → Technik*), Rauch, Gas und Kohlenmonoxid nach 10 Sekunden. So löst ein kurzes Flackern, etwa nach *nicht verfügbar*, keinen Alarm aus.

Auch sonst gilt: Kommt ein Gerät nach einem Verbindungsabbruch zurück, muss sein Zustand 60 Sekunden halten, bevor daraus eine Meldung wird, und ein Gerät ohne Messwert gilt nicht als „fertig“.

## Testen

In den Einstellungen unter *Testen* stehen Beispiele für sämtliche Meldungsthemen
zur Verfügung (einschließlich Telefon/Live-Aktivität/Wecker/Feueralarm sowie
Geräte-, Klima-, Energie- und Wartungsthemen). Jede Testnachricht trägt [TEST].
Das Ergebnis zeigt die konfigurierten Ausgaben und Gründe für Unterdrückung.
Daneben gibt es direkte Tests für alle vier gespeicherten Töne, die Display-
Aufweckfunktion und das Audio-Popup (je Displaygruppe), ein kurzzeitiges rotes
Fensterlicht mit Wiederherstellung sowie eine simulierte Anruflistenauswertung.
Toneinzeltests verwenden die ausgewählten Lautsprecher und Lautstärke, ohne
Telefonmeldungen oder physische Sirenen auszulösen. Displaytests starten keine
Musikwiedergabe. Testdaten schreiben keine tatsächlichen Anruflisteneinträge und
simulieren keine realen Sensorzustände. Die echten Erkennungsketten sind weiterhin
mit der Geräteübersicht und den tatsächlichen Sensoren zu prüfen. Ausgaben werden
beauftragt; das Resultat ist keine Bestätigung der tatsächlichen Gerätewiedergabe.

### Morgen- und Gute-Nacht-Ansage

Unter *Einstellungen → Tagesablauf* stellst du die beiden Ansagen ein. Aktiviere
*Audio* bei der jeweiligen Ansage unter *Meldungen → Tagesablauf & Erinnerungen*, um sie zu hören. Du kannst separate
Lautsprecher für morgens und abends auswählen. Eine eigene Lautsprecherliste
ersetzt für diese Ansage die allgemeine Lautsprecher- und Präsenz-Auswahl; bei
leerer Liste gilt die normale Ausgabe. Gastbereiche werden weiterhin ausgefiltert.
Für jede Ansage gibt es einen eigenen Hinweiston-Schalter; die allgemeine
Einstellung unter *Einstellungen → Ansagen & Töne → Ansage* muss für einen Ton ebenfalls aktiv sein.

Die Morgenansage spricht Wochentag und Datum, aktuelle Außentemperatur mit
passender Beschreibung, Tageshöchsttemperatur, Wettervorhersage und die heutige
Müllabholung. Offene Fenster gehören nur noch in die Handyübersicht, nicht in
die Ansage. Fehlende Wetterdaten werden nicht erfunden.

### Zusammenspiel mit anderen Integrationen

Adaptive Notification läuft auch allein. Fällt eine der anderen Integrationen aus, gilt einfach wieder das normale Verhalten.

- **[Adaptive Sunrise](https://github.com/myhs-de/adaptive-sunrise) ab 3.10:** In den Einstellungen der Morgenansage
  kannst du dessen Entität *Ereignisse* wählen. Der Morgenüberblick kommt dann fünf Minuten nach
  der Weckzeit. Ohne Wecker gilt die feste Uhrzeit.
- **[Adaptive Audio](https://github.com/myhs-de/myhs-adaptive-audio) ab 0.1.6:** Die Entität *Alarm* ist bei Einbruch,
  Rauch, Gas und Kohlenmonoxid an, bis der Alarm vorbei oder quittiert ist. Adaptive Audio stoppt
  dann die Musik. Tests und Wasser schalten sie nicht ein.

Wähle für den Gute-Nacht-Check optional deinen Nachtmodus-Schalter (z. B.
`input_boolean.nachtmodus`). Dann wird der Check beim Einschalten ausgelöst,
nicht mehr zur eingestellten Uhrzeit. Ohne Schalter bleiben Uhrzeit und der
Hausmodus „Schlafen“ wie bisher. Als Wecker kannst du einen Datum-und-Uhrzeit-
Helfer wie `input_datetime.wecker_pascal` wählen. Der Ausschaltwert
`2000-01-01 00:00:00` ist voreingestellt und kann geändert werden. Ein Wecker
wird nur angekündigt, wenn sein gültiger Zeitpunkt in der Zukunft liegt.
Ohne gestellten Wecker lautet die Begrüßung einfach „Gute Nacht!“.
Wähle die Fenster, die du abends explizit schließen möchtest. Nur wenn eines dieser
Fenster noch offen ist, sagt die Ansage z. B. „Bitte schließe noch das Fenster im Bad vor dem
Schlafengehen.“ Weitere ausdrücklich ausgewählte Geräte werden
ebenfalls erwähnt. Auf dem Handy bleibt der bisherige Check aller überwachten
offenen Fenster und Türen zusätzlich erhalten. Ohne offene Punkte gibt es standardmäßig keine Handy-Meldung; diese lässt sich separat aktivieren.

## Licht und Ansage

Lautsprecher, Sprachausgabe und Lampen wählst du unter *Meine Geräte → Ausgabe*, die Feinheiten unter *Erweitert → Ansage* und *Erweitert → Licht*. Ob ein Thema spricht, leuchtet oder ans Handy gesendet wird, stellst du unter *Meldungen* je Kategorie ein. Für das Fensterrot gelten dieselben Lampen, außer du wählst unter *Erweitert → Licht* eigene.

Die Ansage läuft als *Announce* über die laufende Musik (z. B. bei Sonos) mit eigener Lautstärke; den TTS-Dienst wählst du bei *Sprachausgabe (TTS)*. *Stimme* und *Geschwindigkeit* wirken nur, wenn der Dienst das unterstützt (nach dem Speichern des Dienstes zeigt *Stimme* seine Auswahlliste). Die Lautstärke ist ein Minimum: Läuft die Musik lauter, ist die Ansage genauso laut. Alarme werden auf Lautsprechern und Lampen wiederholt, so oft wie die Push-Nachricht, bis du auf *Quittieren* tippst. Gesprochen wird nur auf den ausgewählten Lautsprechern, je nach *Ansage nach Präsenz* (siehe unten). Vor jeder Ansage kommt ein kurzer Hinweiston, beim Klingeln ein Gong (abschaltbar unter *Erweitert → Ansage*). Danach folgt ein Satz wie „Achtung! Das Dachfenster im Büro ist noch offen.“

#### Ansage nach Präsenz

| Auswahl | Jemand erkannt | Niemand erkannt |
|---|---|---|
| Immer alle Lautsprecher | alle | alle |
| Bevorzugt bei Präsenz (Standard) | nur dort, wo jemand ist | alle |
| Nur bei Präsenz | nur dort, wo jemand ist | keine Ansage |

- Lautsprecher und Präsenzmelder müssen einem Raum zugeordnet sein. Ein Raum gilt noch 3 Minuten nach der letzten Erkennung als belegt.
- Gefahren, Klingel und Wecker kommen immer auf allen Lautsprechern. Eigene Lautsprecher einer Meldungsart gelten ohne Präsenzprüfung.
- Offene Fenster und Türen sowie angelassene Lichter und Geräte werden nicht im betroffenen Raum angesagt. Ist jemand nur dort, wartet die Ansage. Sie kommt, sobald jemand in einem anderen Raum erkannt wird und die Ursache noch besteht. Bei *Bevorzugt bei Präsenz* kommt sie auch, wenn der Raum leer ist und nirgends jemand erkannt wird. Bei *Immer alle Lautsprecher* gilt diese Regel nicht.
- Die Nachricht aufs Handy bleibt davon unberührt.

#### Mehrere Personen

Haben mehrere Personen dieselbe Ansage eingeschaltet, kommt sie in jedem Raum nur einmal, auch wenn
die Profile dort verschiedene Lautsprecher benutzen. Räume, die nur ein Profil ausgewählt hat, werden
weiterhin bedient. Dasselbe gilt für Lichtsignale derselben Lampe. Jede Person bekommt ihre eigene
Nachricht aufs Handy.

#### Ersatz-Lautsprecher

Ist ein ausgewählter Lautsprecher nicht verfügbar, kommen Ansagen und Alarme auf einem anderen
Lautsprecher im selben Raum (abschaltbar mit *Ersatz-Lautsprecher im selben Raum*). Das gilt auch
für `home_notify.announce` und für einzelne Lautsprecher einer Gruppe. Der Ersatz muss demselben
Raum zugeordnet sein und Ansagen (*Announce*) unterstützen; Fernseher werden nicht benutzt. Ist im
Raum schon ein anderer ausgewählter Lautsprecher erreichbar, genügt dieser.
Bei einer neuen Meldung leuchten die Lampen in der passenden Farbe und gehen danach in den
alten Zustand zurück. Bei Wasser und Alarm blinken sie vorher dreimal.

| Art | Farbe |
| --- | --- |
| Alarm, Rauch | Rot |
| Wasser | Blau |
| Klingel | Türkis |
| Türen | Orange |
| Fenster | Rot (Lampe im selben Raum) |
| Fertig | Grün |
| Energie | Gelb |

Ist niemand zu Hause, bleiben Lampen und Lautsprecher still. Für sie gilt auch die Ruhezeit (außer bei Alarm, Wasser und Klingel).

### Neue Bedienoberfläche und Ausgabe je Meldungsart

Die vier Bereiche **Geräte**, **Meldungen**, **Testen** und **Einstellungen** sind separat
navigierbar. In Meldungen gibt es konkrete Gruppen mit je einem Schalter für Handy,
Audio und Licht – einschließlich Morgenansage und Gute Nacht. Bei Gute Nacht kommen
Handy-Meldungen standardmäßig nur bei offenen Punkten; in *Einstellungen → Tagesablauf →
Gute Nacht* kann auch eine Benachrichtigung ohne offene Punkte aktiviert werden.
Vorherige Stummschaltungen werden auf die neuen Einzelkategorien übertragen.

### Licht und Audio gemeinsam

Unter *Einstellungen → Lichtsignale* bleibt das Licht bei aktiviertem
„Lichtsignal an die Audio-Dauer anpassen“ bis zum Ende des Gongs, Textes oder
eigenen Tons an. Ohne Audio gilt die feste Signaldauer. Ansagen werden als Sonos
`announce: true` gesendet. Die Integration bereitet TTS nach Möglichkeit vor und
sendet die Wiedergabe gleichzeitig je Lautstärkegruppe. Die exakte Synchronität
einzelner Sonos AudioClips kann von der Hardware/Netzlaufzeit abweichen.

Unter *Lichtsignale → Lichtzustand wiederherstellen* kannst du zwischen vorherigem
Lichtzustand, Hue-Szene, Adaptive Lighting oder automatisch (Adaptive Lighting vor Hue)
wählen. Bei leeren Auswahllisten werden passende Hue-Szenenauswahlen und aktive
Adaptive-Lighting-Instanzen automatisch erkannt. Die Hue-Szenenauswahl muss demselben HA-Bereich zugeordnet sein wie die
Signallampen; optional werden zuletzt aktivierte, ausgewählte Szenen verwendet.
Eine Hue-Szene kann den ganzen Raum ändern. Bei fehlender gültiger Szene, vorher
ausgeschalteten Lampen oder einem nicht passenden Schalter wird der individuelle
Lichtzustand wiederhergestellt. Auch das rote Fensterlicht verwendet die gespeicherte
Wiederherstellung; bei überlappenden, teilweise beendeten roten Signalen wird der individuelle Zustand verwendet. Adaptive Lighting wird nur für die betroffenen,
vorher adaptiv gesteuerten Lampen freigegeben; Hauptschalter bleiben unverändert.

### Eigene Ansagetexte und Töne

Unter *Einstellungen → Ansagen & Töne* kannst du die Sätze der Tagesansagen, einzelne Situationen
und jede Meldungsart direkt bearbeiten. Die angezeigten Platzhalter werden automatisch
ersetzt. Leere Felder nutzen den Standardtext; Situationssätze haben Vorrang vor
Meldungsarten, danach folgt der allgemeine Rückfall.

Unter *Einstellungen → Ansagen & Töne → Eigene Klingel- und Alarmtöne* kannst du
für Klingel, Einbruchalarm, Feueralarm und Wecker vorhandene MP3- oder WAV-Dateien
**direkt aus der lokalen Home-Assistant-Medienbibliothek auswählen** (auch konfigurierte
NAS-Medienordner). Alternativ kannst du eine neue Datei hochladen. Adaptive Notification
begrenzt die Dateilänge nicht und misst die Dauer beim Speichern. Der HA-Dateiupload
und der Lautsprecher können eigene Größen-, Format- oder Wiedergabegrenzen haben.
Die Ankündigung läuft über `announce: true`; die Sonos-Hardware entscheidet über die
tatsächliche Clip-Wiedergabe. Bereits laufende AudioClips können nicht zuverlässig
durch eine Home-Notify-Quittierung abgebrochen werden; Quittierung beendet weitere
Alarmwiederholungen. Audio ersetzt Text und Gong; bei fehlgeschlagenem Medienaufruf
wird die konfigurierte Sprachansage versucht. Ohne aktiviertem Dateiton gilt die
normale Ansage. Dateien bleiben auch nach HACS-Updates im Medienordner erhalten.

Optional kann bei einem echten Alarm (Rauch, Gas, CO oder Alarmanlage) eine ausgewählte
Sirene, ein Schalter oder ein Helfer, z. B. `siren.feueralarm_zentral`, eingeschaltet
werden. Diese Option hat Vorrang vor der Alarmansage, funktioniert auch bei Abwesenheit
und wird nicht automatisch ausgeschaltet, außer bei Einbruch (siehe *Gefahrenmelder*). Beispielmeldungen lösen die Sirene nicht aus.
Gastbereiche bleiben stumm. Aktivierung unter *Meldungen → Sicherheit & Klingel → Rauch / Gas / Alarmanlage → Audio* erforderlich.
Die Integration ersetzt keine eigenständige Sicherheitsanlage.

### Gastmodus

Unter *Meldungen → Ruhezeit und Gastmodus* im Home-Notify-Menü wählst du einen
vorhandenen Home-Assistant-Helfer als Gastmodus-Schalter (z. B. `input_boolean.gastmodus`)
und die Bereiche, die während des Besuchs ruhig bleiben sollen. Solange der Schalter
eingeschaltet ist, gibt es in diesen Bereichen keine Ansagen, Hinweistöne, Gong- oder
Lichtsignale. **Ausnahme:** Echte Gefahrenmeldungen (Einbruch, Rauch, Gas, CO und Wasser)
sind zur Sicherheit der Gäste auch dort über die Lautsprecher zu hören; Lampen und eine
ausgewählte Sirene im Gastbereich bleiben aus. Auch das Fensterrot wird dort unterdrückt und eine
bereits rot leuchtende Lampe wieder in ihren alten Zustand gebracht. Andere Bereiche
und Push-Mitteilungen bleiben wie gewohnt aktiv. Sobald der Schalter aus ist, gelten
wieder die normalen Einstellungen. Die Lampen und Lautsprecher müssen ihren Bereichen
in Home Assistant zugeordnet sein. Die Einstellung gilt pro Home-Notify-Profil.

### Rot bei offenem Fenster

Die gewählte Lampe leuchtet ruhig rot, solange „Fenster schließen empfohlen“ für **ihren Raum** gilt
und dort jemand erkannt wird. Danach geht sie in den alten Zustand zurück.

- Der Raum braucht einen Präsenz- oder Bewegungsmelder; die Lampe bleibt 3 Minuten Nachlauf rot.
- Schaltest du die Lampe selbst, gilt dein Schalten.
- In der Ruhezeit (Standard 22 bis 7 Uhr) wird nichts rot.

## Bilder und Töne

- Zu jeder Meldung gehört ein Foto. Reihenfolge: Bild des Bereichs aus Home Assistant,
  eigenes Bild der Kategorie, eigenes Bild für alle, mitgeliefertes Foto.
- Eigene Bilder: `/local/bild.jpg` oder `https://…`, als JPEG, PNG oder GIF.
- Unterwegs erscheinen mitgelieferte Fotos nur, wenn das Handy Home Assistant erreicht.
- Tondateien müssen in der iOS-App vorhanden sein. Leer bedeutet Standardton.
- **Kritischer Hinweis** für Wasser und Alarm ertönt auch bei stummgeschaltetem iPhone und
  ist standardmäßig aus.

## Telefon (FRITZ!Box)

Unter **Meine Geräte → Telefon** den Anrufmonitor auswählen. Optional kann die
Integration die letzten 20 Anrufe lokal speichern (ein eigener Sensor mit dem
Attribut `calls`) und den letzten Eintrag in einen bestehenden Texthelfer schreiben.
Rufnummern werden standardmäßig **nicht** gespeichert; aktivierte Rufnummern und
Anrufernamen sind wie andere HA-Sensorwerte für HA-Benutzer sichtbar. Die Liste
unterscheidet Klingeln, Gespräche, verpasste und ausgehende Anrufe. Bei einem
Verbindungsabbruch werden keine Anrufe erfunden.

Unter **Meldungen → Sicherheit & Klingel → Telefon** Handy, Ansage und Licht
unabhängig wählen. Klingeln wird einmal gemeldet, beim Annehmen oder Auflegen
automatisch entfernt. Bekannte Namen werden angesagt, bei unbekannten Nummern
nach Möglichkeit die Region anhand der Vorwahl. Die Nummer selbst wird nicht
vorgelesen. Optionale Zeitfenster, Hausmodus, Pausenschalter und zusätzliche
Lautsprecher mit Türkontakt gelten für Telefonmeldungen. Pro Haushalt den
Texthelfer und gemeinsame Lautsprecher nur in einem Profil auswählen, damit
keine doppelten Ansagen/Eingaben entstehen. Alte Anrufansage und Anrufliste erst
nach erfolgreichem Test deaktivieren.

## Aktionen

```yaml
action: home_notify.send
data:
  person: person.max
  event_id: hitzeschutz
  title: Wohnbereich → Temperatur
  message: Hitzeschutz ausgelöst • Beschattung wird aktiviert
  image: window_heat      # mitgeliefertes Foto oder eigene Adresse
  duration: 30            # nach 30 Minuten entfernen, 0 = bleibt
  urgent: false
  url: /lovelace/0        # Ziel beim Antippen
```

| Aktion | Zweck |
| --- | --- |
| `home_notify.send` | eigene Nachricht senden oder mit gleicher `event_id` ersetzen |
| `home_notify.clear` | eigene Nachricht entfernen |
| `home_notify.announce` | gezielte Ansage über die TTS- und Lautsprecherlogik eines Profils |
| `home_notify.test` | Beispiele senden; `kind: all` zeigt alle |
| `home_notify.preview` | überwachte und ausgeblendete Entitäten abrufen |
| `home_notify.clear_all` | alle Meldungen des Profils entfernen |

Bei `send` und `clear` kann statt `person` ausdrücklich `all_profiles: true` gesetzt werden. Optional ordnet `category` eigene Meldungen einer Meldungsart zu (Standard `manual`). `announce` benötigt eine Person und einen Text; optional können Lautsprecher gewählt werden.

Mit `buttons` bekommt eine eigene Nachricht bis zu drei Knöpfe. Ein Druck löst in Home Assistant
das Ereignis `mobile_app_notification_action` mit der angegebenen `action` aus:

```yaml
  buttons:
    - action: PC_ANLASSEN   # Buchstaben, Ziffern und _, nicht mit HN_ beginnen
      title: Abbrechen
```

Mit `live: true` und `progress` oder `when` startet `home_notify.send` eine Live-Aktivität
(iOS 17.2 oder neuer).

## Gut zu wissen

- Nach einem Neustart läuft alles weiter: offene Meldungen, Stummschaltungen, Quittierungen,
  Laufzeiten und laufende Vorgänge bleiben erhalten. Während Home Assistant startet oder
  herunterfährt, wird nichts gesendet oder entfernt.
- Pro Profil gibt es einen Sensor mit den aktiven Meldungen und den letzten 20 Vorgängen.
  Er ist für alle Benutzer von Home Assistant sichtbar.
- „Gesendet“ heißt: an die Companion-App übergeben. Eine Lesebestätigung gibt es nicht.
- iOS kann das Ersetzen und Entfernen verzögern, wenn die App lange nicht benutzt wurde.
- Bestehende Automationen für dieselben Ereignisse bitte selbst deaktivieren, sonst kommen
  Meldungen doppelt.
- Kein Ersatz für zertifizierte Rauch-, Wasser- oder Einbruchmeldeanlagen.

## Entwicklung

`python -m unittest discover -s tests -v` führt die Tests ohne Home Assistant aus.
Die Tests mit echtem Home Assistant laufen mit `pip install -r requirements_test.txt` und `pytest`
(Python 3.14). GitHub führt bei jedem Push beides aus, dazu die Prüfungen von HACS und Home Assistant.

Fotos: [Unsplash](https://unsplash.com/license), Einzelnachweise in
`custom_components/home_notify/images/CREDITS.md`. Symbol:
[Material Design Icons](https://pictogrammers.com/library/mdi/) (Apache 2.0).

### Sound oder Text und Quittierung (0.26)

Unter **Einstellungen → Ansagen & Töne → Eigene Klingel- und Alarmtöne** können Klingel,
Einbruchalarm, Feuer/Rauch, Gas, Kohlenmonoxid, Wasser und Wecker separat auf eine
lokale MP3- oder WAV-Datei statt TTS eingestellt werden, jeweils mit eigenen
Lautsprechern (leer = Standardlautsprecher). Die Lautstärke jedes Alarms steht unter
**Einstellungen → Ansagen & Töne → Alarm-Lautstärken**. Voreingestellt sind Einbruch 60,
Feuer/Rauch, Gas und CO 70, Wasser 60, Klingel und Wecker 35 Prozent.
Die Werte sind Mindestwerte: Läuft auf einem Lautsprecher lautere Musik, kommt der
Alarm dort in der Lautstärke der Musik. Das gilt auch für Telefonansagen und die Aktion
`home_notify.announce`. Lautsprecher mit gleicher Lautstärke werden in einem
gemeinsamen Sonos-`announce`-Aufruf adressiert. Sonos kann bei separaten Geräten keine samplegenaue Synchronität
garantieren; Musik wird nach der Ansage automatisch wiederhergestellt.
Physische Sirenen und Rauchmelder bleiben unabhängig.

Unter **Einstellungen → Ansagen & Töne → Alarm-Zeiten** legst du je Alarm fest, von wann
bis wann er auf den Lautsprechern zu hören ist, auch über Mitternacht. Gleiche Zeiten
bedeuten *immer* (Voreinstellung). Außerhalb bleiben die Lautsprecher still. Stattdessen
blinken beim **stillen Alarm** die gewählten Lampen in der Farbe des Alarms und leuchten
danach weiter (Voreinstellung 30 Sekunden), anschließend kehren sie in den alten Zustand
zurück. Ohne eigene Auswahl gelten die Signallampen; Gastbereiche bleiben dunkel. Handy und
eine ausgewählte Sirene melden weiterhin. Eigene Alarmtöne aus Automationen
nutzen Zeitraum und Lautstärke mit `alarm:` in `home_notify.announce`:

```yaml
action: home_notify.announce
data:
  person: person.max
  speakers:
    - media_player.alle
  respect_quiet: false
  audio: media-source://media_source/local/feueralarm.mp3
  alarm: firealarm  # alarm, firealarm, gas, co, water, doorbell oder wake_alarm
```

Beim Blinken werden Lampen nur auf 1 % gedimmt und nie ganz ausgeschaltet, damit Räume
nicht ständig zwischen an und aus wechseln.

Für Entwarnungstöne `silent_light: false` ergänzen, sonst blinken außerhalb der Zeiten auch dabei die Lampen.

Der Wecker wird **nur** aktiv, wenn ein datumsgenauer `input_datetime`-Helfer
gewählt und der Meldungstyp Wecker entsprechend eingeschaltet wurde. Er
wird einmal pro Zeitstempel im folgenden Minutenfenster ausgelöst; vergangene
Wecker werden nicht nachgeholt. Die Weckfunktion ist optional und ändert
keine Heizungsautomation.

Bei einem kritischen Alarm bietet die Push-Nachricht die Aktion
**Quittieren**. Eine Quittierung pausiert nur weitere Home-Notify-Wiederholungen
des aktuellen Ereignisses. Die Meldung bleibt sichtbar, bis die Ursache
behoben ist; die Alarmanlage bleibt unverändert. Ein bereits ausgelöster
Sonos-Clip kann zu Ende laufen. Bei einer neuen Auslösung wird wieder gemeldet.
Für gemeinsam genutzte Ausgaben kann die Einbruch-Quittierung auf alle Profile
ausgedehnt werden. Optional können ein oder mehrere `event`-Lichtschalter mit
einem exakt konfigurierten Ereignistyp (z. B. `long_release`) oder
`input_button`-Helfer quittieren. Normale Lichtschaltvorgänge sind dafür
nicht vorgesehen. Die Schalter quittieren ausschließlich Einbruchalarme,
nicht Feuer-, Gas-, CO- oder Wasserwarnungen.

Eine Quittierung ohne Handy lässt sich außerdem gezielt aus einer Automation
rufen, z. B. `home_notify.acknowledge` mit `all_profiles: true` und dem
exakten `event_id` aus dem Statussensor. **Keine Unscharfschaltung.**
Die Aktion `home_notify.announce` kann Text oder eine vorhandene lokale
Medienquellen-Audiodatei an explizite Lautsprecher senden. Optional sind
Lautstärke, Hinweiston und Ruhezeitbeachtung einstellbar. Es werden keine
Musikquellen oder bestehenden Lautsprechergruppen geändert.

## Raumdisplays und MYHS Popup (0.26.1)

Unter **Meine Geräte → Displays & MYHS Popups** wird die automatische
Displaysteuerung je Profil aktiviert. Standardmäßig ist sie ausgeschaltet.
Ein Profil kann mehrere Raumgruppen enthalten. In jeder Gruppe werden
nur die zugehörigen Präsenzsensoren, Musikplayer und Displayziele ausgewählt.
Die normale Anwesenheits-, Heizungs-, Licht- und Alarmsteuerung bleibt unverändert.

### Unterstützte Geräte

| Gerät | Bildschirm | Inhalt |
|---|---|---|
| Android Companion App | `command_screen_on` (kein Entsperren) | Optional `command_webview` mit einem vollständigen lokalen Dashboardpfad |
| Fully Kiosk/kompatibles WallDisplay | Ausgewählter Screen-Schalter | Verbundener HA-Browser |
| iPad / WallDisplay (Push-Wakeup) | Explizit gewählter lautloser Wakeup-Push mit eigenem Tag, nach 2 Sekunden gezielt gelöscht | Verbundener HA-Browser |
| iOS Companion Kiosk (unterstützte App-Version) | `kiosk_hide_screensaver` | Verbundener HA-Browser |
| iPad/iOS, HA geöffnet | Optionaler In-App-Eco-Modus und Präsenz-Haltezeit | Direkte MYHS Popup-Navigation |
| iPad/iOS, gesperrt | Sichtbare normale oder bei Gefahren entsprechend konfigurierte Systembenachrichtigung; kein garantierter Remote-Wake/Unlock | Benutzer tippt die Meldung an |

Die Geräteaktionen sind optional und unabhängig. Bei Android können je
nach Gerät Berechtigungen nötig sein. Fully Kiosk benötigt seine
[Home-Assistant-Integration](https://www.home-assistant.io/integrations/fully_kiosk/).
Der [Android-Companion-Befehl](https://companion.home-assistant.io/docs/notifications/notification-commands/#screen-on)
entfernt keine Sperre. iPadOS lässt keine beliebige App durch einen
HA-Hintergrundbefehl starten oder entsperren. Für iPads im
[geführten Zugriff](https://support.apple.com/de-de/111795) die automatische
Displaysperre möglichst auf „Nie“ stellen, Home Assistant öffnen und
den geführten Zugriff per Dreifachklick starten. In der HA-App kann der
Kiosk-Bildschirmschoner verwendet werden; der
[Companion-Kiosk-Befehl](https://companion.home-assistant.io/docs/notifications/notification-commands/#kiosk-mode-commands)
weckt bei unterstützter App-Version die Oberfläche ohne sichtbaren Push,
solange die App im Vordergrund ist. Alternativ den Home-Notify-Eco-Modus
nutzen. Nicht beide Bildschirmschoner gleichzeitig aktivieren.

Der optionale Push-Wakeup sendet ausschließlich an die dafür gewählten
festen Raumdisplays einen lautlosen Wakeup-Push (iOS Critical-Volume 0)
mit einem separaten, eindeutigen Tag und nach zwei Sekunden
`clear_notification` mit demselben Tag. Echte Alarm- und andere
Benachrichtigungen werden dadurch niemals gelöscht. Die Critical-Alerts-
Berechtigung und gerätespezifische Einstellungen müssen passen.
Laut [Companion-Dokumentation](https://companion.home-assistant.io/docs/notifications/notifications-basic/#clearing)
kann iOS das Löschen verzögern oder verweigern, wenn die App nicht kürzlich
genutzt wurde. Kein garantierter Wakeup bei gesperrtem Gerät. Je Gerät
nur eine Hardware-Wake-Methode auswählen.

### Eigene MYHS Popups nutzen – ohne Browser Mod

1. Tablet mit HA-Dashboard öffnen, dort `/home-notify-display` aufrufen.
2. Angezeigte Display-ID kopieren, in der passenden Raumgruppe unter
   Adaptive Notification eintragen. An diesem Tablet **Dieses Display verbinden**
   drücken (bei Bedarf nach dem Speichern erneut verbinden). Nicht
   dasselbe Display mehreren Profilen oder Räumen zuschlagen.
3. Der automatisch geladene Frontend-Client erhält nur gezielt an seine
   Display-ID adressierte Navigationsereignisse. Beim Aufruf von
   `#audio` öffnet die vorhandene MYHS Popup Card das entsprechende
   Popup; keine zweite Popup-Engine und kein Browser Mod nötig.
4. Die tatsächlichen Hashes oder vollständigen lokalen Dashboardpfade
   auswählen. Hash allein lässt das aktuelle Dashboard bestehen.
   Vollständige Pfade sind besonders für einen iPad-Push sinnvoll.

Beispiel für ein vorhandenes Alarm-Popup (einmal pro Hash anlegen; bei
bestehendem Popup lediglich die Home-Notify-Karte ergänzen):

```yaml
type: custom:myhs-popup-card
hash: '#alarm'
cards:
  - type: custom:myhs-header-card
    title: Alarmanlage
    button: close
  - type: custom:home-notify-display-card
```

Analog `#meldung` für andere ausgewählte Meldungen. Für Musik das
vorhandene Audio-Popup nutzen. Optional kann die Karte
`custom:home-notify-display-setup` zur Einrichtung auf einem Dashboard
platziert werden. Für iOS-Push ohne vollständigen Pfad gibt es eine
eigene Anzeige unter `/home-notify-display`.

### Wann ein Display aufwacht

- Entfernt/neu erkannte Präsenz ist kein Auslöser; nur ein echter
  `off → on`-Wechsel eines ausgewählten Raumsensors weckt dessen Geräte.
  Ohne eingetragenen Standardpfad wird dabei keine Ansicht gewechselt.
- Musik: Nur ein neuer, nach vier Sekunden weiterhin gültiger
  Wiedergabestart am ausgewählten Player öffnet das Audio-Popup.
  Titelwechsel, kurzes Play/Pause, Wiederverbindung und bekannte
  Benachrichtigungsansagen werden nicht als neuer Start behandelt.
- Alarmo-Hausmodus: bestätigter Moduswechsel öffnet das Alarm-Popup,
  wenn diese Meldungsart gewählt wurde. Die tatsächliche Alarmauslösung
  zeigt die Alarmmeldung. Eine nicht quittierte kritische Meldung wird
  nicht durch Musik oder ein normales Popup verdrängt.
- Weitere Auslöser (Klingel, Telefon, Wasser, Feuer, Wecker, Wetter,
  Fenster, Gerätefehler usw.) sind **einzeln auswählbar**. Andere
  Benachrichtigungen wecken das Display nicht.
- Ruhezeit, Gastmodus und Abwesenheit können für normale Ereignisse
  berücksichtigt werden. Kritische Gefahren gehen vor. Manuelle
  Tastenauslösung bleibt möglich.
- Optionaler Eco-Modus: In der geöffneten App wird nach Inaktivität
  eine rein visuelle Abdunklung aktiviert. Bei Raumpräsenz, Bedienung
  oder einem gezielten Ereignis wird sie entfernt. Bei Präsenz bzw.
  aktuell offenem kritischem Alarm kann die Abdunklung ausgesetzt
  bleiben. Es wird nicht in die Betriebssystem-Sperre eingegriffen.

Weitere Raumgruppen (optionale Objektliste im Display-Menü; Beispiel
mit frei wählbaren, tatsächlich vorhandenen HA-Entitäten):

```yaml
- name: Wohnzimmer
  presence:
    - binary_sensor.wohnzimmer_praesenz
  music_players:
    - media_player.wohnzimmer
  screen_switches:
    - switch.wohnzimmer_display_screen
  browser_ids:
    - hn-aus-dem-display-menue
  music_path: '#audio'
  alarm_path: '#alarm'
  message_path: '#meldung'
  categories:
    - alarm
    - firealarm
    - modes
    - doorbell
```

Die Standardgruppe wird im visuellen Menü konfiguriert; weitere
Raumgruppen brauchen eindeutige Namen. Mobile-App-Aktionen können in
den Listen `android_actions`, `legacy_actions` (Push-Wakeup),
`kiosk_actions` (iOS-Kiosk) und `ios_actions` (sichtbare Meldungen) gewählt werden.
Die Trigger sind ereignisgesteuert; keine zusätzlichen periodischen
Geräteabfragen. Ein lokaler Inaktivitätstimer läuft nur im verbundenen UI.

### Alarm mit Code quittieren

Im Display-Menü einen separaten sechs- bis zwölfstelligen Code vergeben.
Die Karte zeigt die Quittierfunktion ausschließlich für einen aktuellen
Einbruchalarm. Der Code wird serverseitig über eine authentifizierte
WebSocket-Verbindung geprüft, nur als gesalzener PBKDF2-Hash
gespeichert und nach fünf Versuchen für fünf Minuten begrenzt. Ein
veraltetes Popup kann keinen neuen Alarm quittieren. Die eigentliche
Alarmanlage und physische Sirene werden nicht geändert. Die bisherigen
Push- und Tasterquittierungen bleiben unabhängig, sofern aktiviert.
Ein Display sollte ein eigenes eingeschränktes HA-Benutzerkonto erhalten.
Die Aktion `home_notify.acknowledge` ist für direkte Benutzeraufrufe
Administratoren vorbehalten; die PIN-Karte verwendet keine Dienstaktion
mit dem Code im Payload.

### Manuell aus Automationen auslösen

```yaml
action: home_notify.wake_display
data:
  person: person.example
  room: Wohnzimmer
  path: '#audio'
```

Ohne Pfad wird die optional eingestellte Standardansicht geöffnet; sonst
wacht nur das ausgewählte Gerät auf. Wer einen früheren stillen WallDisplay-
Wakeup-Push in einem Skript verwendet, kann ihn per optionalem
`legacy_action: notify.mobile_app_example_display` migrieren. Er dient
ausschließlich als Fallback, wenn in der gewählten Gruppe kein
Hardware-Wake-Ziel konfiguriert ist. Keine direkten Handy-Notify-Aufrufe
in der Automation mehr.
