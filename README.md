# Home Notify

Deutschsprachige Custom Integration für Home Assistant. Sie nutzt die bereits
installierte Companion-App als Push-Kanal. Keine neue App, kein externer Dienst,
kein Zugriff auf Apple- oder Google-Konten.

**Status:** erste Version (Beta). Zielversion Home Assistant Core 2026.12.
Python-Syntax und isolierte Regeln/Lebenszyklus sind getestet; ein echter
Home-Assistant-/iPhone-End-to-End-Test steht noch aus. Bitte zunächst mit einem
Testprofil und unkritischen Entitäten ausprobieren.

## Installation

1. In HACS über das Drei-Punkte-Menü **Benutzerdefinierte Repositories** öffnen,
   `https://github.com/myhs-de/myhs-home-notify` mit dem Typ **Integration**
   hinzufügen und **Home Notify** herunterladen.
2. Home Assistant **neu starten**.
3. Einstellungen → Geräte & Dienste → Integration hinzufügen → **Home Notify**.
4. Eine Person auswählen, etwa `person.max`.
5. Passende Companion-App-Push-Aktion(en) auswählen und bestätigen. Die
   Integration schlägt anhand der Geräte-Tracker passende Aktionen vor.
   Sie sendet bewusst niemals an ungeprüfte Empfänger.
6. Kategorien, Schwellenwerte und optional Ruhezeit einstellen. Fertig.

### Manuelle Installation

Alternativ den vollständigen Ordner `custom_components/home_notify` nach
`/config/custom_components/home_notify` kopieren (z. B. File Editor, Samba
oder SSH) und mit Schritt 2 fortfahren. Mehr als eine Ebene
`home_notify/home_notify` ist falsch.

### Welche Push-Aktion?

Home Notify braucht `notify.mobile_app_...`, damit es die erweiterten
Companion-App-Daten (Tag, Gruppe, Live-Aktivität) übergeben kann.
Die Aktion ist nicht dasselbe wie die Entität `notify.iphone_max`!
Unter Entwicklerwerkzeuge → Aktionen nach `notify.mobile_app_` suchen.
Ist keine passende Aktion vorhanden, Companion-App-Registrierung und
Benachrichtigungsberechtigung prüfen und gegebenenfalls Home Assistant neu
starten. Home Notify nutzt nicht pauschal `notify.notify`.

Pro Person wird ein Profil angelegt; unter dessen **Konfigurieren**-Schaltfläche
können Geräte und Einstellungen jederzeit geändert werden. Beim Gerätewechsel
dort das neue Handy auswählen, nicht jede Automation ändern.
Weitere Personen werden über „Integration hinzufügen“ eingerichtet.
Die Person repräsentiert den zugeordneten HA-Benutzer; die App-Ziele werden
zentral einmalig bestätigt. Echte benutzerbasierte App-Push-Zustellung ohne
geeignetes Gerät gibt es nicht.

## Aufbau der Nachrichten

Jede Push-Nachricht hat denselben Aufbau: Titel, eine Zeile mit Grund und
Empfehlung, ein Bild und einen Ton.

| Titel | Nachricht |
| --- | --- |
| Badezimmer → Dachfenster | Länger als 10 Min. geöffnet • Fenster schließen empfohlen! |
| Flur → Bewegungsmelder | Nur noch 12 % • Batterie bald wechseln! |
| Keller → Wassersensor | Wasser erkannt • Sofort prüfen! |
| Router → Update | Version 2.1 verfügbar • Installiert: 2.0 |

- Der Raum kommt aus dem **Bereich** in Home Assistant. Ohne Bereich steht der
  Gerätename vorne, z. B. „Dachfenster → Fenster“.
- Zu jeder Kategorie wird ein passendes Bild mitgeliefert. In den Einstellungen
  kann stattdessen ein eigenes Bild für alle Nachrichten hinterlegt werden
  (`/local/bild.jpg` oder `https://…`, JPEG, PNG oder GIF).
- Unterwegs erscheint das Bild nur, wenn das Handy Home Assistant erreicht.
- Töne sind für normale und dringende Meldungen getrennt einstellbar. Die Dateien
  müssen in der iOS-App vorhanden sein.

## Nur relevante Entitäten

Die Option **Nur relevante Entitäten melden** ist standardmäßig aktiv und blendet aus:

- Fenster, Türen und Batterien von Fahrzeugen
- Fenstererkennung von Thermostaten (nur aus dem Temperaturabfall geschätzt)
- Türen von Waschmaschine, Trockner, Geschirrspüler, Backofen und Mikrowelle
- Batterien von Handys, Tablets, Laptops, Saugrobotern, Mährobotern und Stromspeichern
- Fenster- und Türgruppen, deren Mitglieder bereits einzeln gemeldet werden
- Timer, die nicht unter „Laufende Vorgänge“ ausgewählt sind

Wasser- und Alarmmeldungen werden nie ausgeblendet. Die Erkennung nutzt
Integration, Gerät und Namen und kann sich irren: Unter **Trotz Filter immer
melden** lassen sich Entitäten erzwingen, unter **Nicht überwachte Entitäten**
ausschließen.

## Automatische Regeln

| Kategorie | Auslöser | Ende |
| --- | --- | --- |
| Updates | `update.*` = on | nicht mehr verfügbar |
| Fenster | Fensterkontakt offen (Standard 10 Min.) | geschlossen |
| Türen | Tür-/Garagenkontakt offen (Standard 5 Min.) | geschlossen |
| Batterie | Batterie-Sensor ≤ 20 % oder Batterie-Warnkontakt an | oberhalb Schwelle / Kontakt aus |
| Wasser | Binärsensor mit Geräteklasse moisture/water an | trocken |
| Alarm | Alarmanlage triggered | Alarm beendet |
| Offline | explizit ausgewählte Entität unavailable (Standard 5 Min.) | wieder verfügbar |
| Weitere Warnungen | ausgewählte Sensoren mit on/problem/warning/alert/alarm/triggered | nicht mehr aktiv |
| Vorgänge | Updateinstallation; ausgewählte HA-Timer; ausgewählte Prozessentitäten mit aktiven Zuständen | inaktiv |

Die Integration erkennt relevante **neue Entitäten** automatisch; individuelle
Offline-, Warn- und Prozesssensoren (z. B. NAS, E-Auto, Waschmaschine,
Geschirrspüler, Backup, Wetter) müssen einmalig ausgewählt werden, da ihre
Zustände je Hersteller unterschiedlich sind. Numerische Wetterwerte werden
nicht automatisch als Warnung interpretiert; hierfür einen passenden
Binärsensor auswählen. Eine generische Entität mit Zustand „on“ gilt als
laufend, weshalb Schalter nur bewusst als Vorgang ausgewählt werden sollten.

Standardmäßig aktiv: Updates, Fenster, Türen, Batterie, Wasser, Alarm und
Vorgänge. Offline-/Zusatzwarnungen sind zunächst deaktiviert, um nicht zu
viele Meldungen zu verursachen. Home Notify gleicht Zustände alle 30 Sekunden
ab; Wasser- und Alarmänderungen zusätzlich ereignisgesteuert.
Bei einem kurzzeitigen Ausfall wird ein bereits aktives Ereignis möglichst
nicht fälschlich als erledigt behandelt. Keine Ersatzlösung für eine
zertifizierte Brand-, Wasser-, Einbruch- oder sonstige Sicherheitswarnanlage.

## Nachrichtenprinzip

- Eine Nachricht pro Ereignis **und** pro ausgewähltem Empfängergerät.
- Keine Sammelnachrichten, keine Aktionsbuttons, keine Emojis.
- Tags werden profileigen und ereignisbezogen erzeugt. Neue Daten desselben
  Ereignisses überschreiben dieselbe Nachricht.
- Bei Auflösung sendet Home Notify `clear_notification` an die ursprünglichen
  Geräte. Ein Gerät, dessen Push-Aktion nicht mehr erreichbar ist, kann nicht
  nachträglich zuverlässig bereinigt werden.
- Ereignisse und erfolgreich **angeforderte** Push-Vorgänge werden gespeichert.
  Das ist kein Zustell- oder Leseprotokoll des iPhones.
- Optionale Erinnerungen (Standard: aus) benutzen denselben Tag.
- Ruhezeit unterdrückt neue/aktualisierte nicht dringende Meldungen.
  Wasser/Alarm sind davon ausgenommen, aber keine iOS-Critical-Alerts.
  Löschanfragen bleiben möglich.
- Aktive Ereignisse werden nach Neustart abgeglichen; unveränderte bereits
  angeforderte Meldungen werden nicht erneut versendet.
- iOS kann das Ersetzen/Löschen und Hintergrundaktualisierungen begrenzen.
  Insbesondere muss die App ggf. kürzlich genutzt worden sein. Das kann diese
  Integration nicht umgehen.

## Live-Aktivitäten

Wenn im Profil aktiviert, gibt es für laufende Vorgänge zusätzlich eine
Live-Aktivität mit eigenem, stabilen Tag. Beides endet bei Auflösung. Unterstützt
werden Updateinstallationen sowie ausgewählte HA-Timer und laufende
Prozessentitäten. Die Integration liest geeignete Attribute wie
`progress`, `update_percentage`, `percentage` oder
`finishes_at` / `end_time` aus. Wenn der Hersteller diese Werte in
separaten Sensoren liefert, muss ein passender Template-Sensor mit solchen
Attributen erstellt werden, oder die Aktion home_notify.send wird mit
Fortschrittsdaten benutzt.

Live-Updates werden auf maximal eine Änderung pro Minute pro Aktivität
gedrosselt; Countdown-Timer werden vom Handy gerendert. iOS entscheidet, welche
Aktivität auf Sperrbildschirm/Dynamic Island angezeigt wird und wie lang.
Erfordert iOS 17.2+ und eine Companion-App-Version mit Live-Aktivitäten; bei
fehlender Unterstützung bleibt die normale Push-Nachricht.
Native iOS-Darstellung, kein eigenes App-Layout.

## Testen

Entwicklerwerkzeuge → Aktionen → YAML-Modus:

```yaml
action: home_notify.test
data:
  person: person.max
```

Entfernen:

```yaml
action: home_notify.clear
data:
  person: person.max
  event_id: test
```

Optionaler Test für eine eigene Nachricht:

```yaml
action: home_notify.send
data:
  person: person.max
  event_id: garage
  title: Garage → Tor
  message: Noch geöffnet • Tor schließen empfohlen!
  image: /local/garage.jpg  # optional
```

Derselbe Aufruf mit gleichem event_id aktualisiert die Nachricht.
Beim Schließen:

```yaml
action: home_notify.clear
data:
  person: person.max
  event_id: garage
```

Eigene Live-Aktivität:

```yaml
action: home_notify.send
data:
  person: person.max
  event_id: fahrzeug_laden
  title: Fahrzeug wird geladen
  message: Ladevorgang läuft.
  live: true
  progress: 64
  progress_max: 100
```

Am Ende `home_notify.clear` mit der gleichen Ereignis-ID aufrufen.
Optional: `when` (Unix-Sekunden) für einen Countdown.

## Status und Verwaltung

Pro Person wird ein Sensor „Home Notify <Person>“ erstellt. Sein Zustand ist
die Zahl aktiver, bereits angeforderter Ereignisse. In den Attributen stehen
Kurzinformationen und die letzten 20 Versand-/Löschanfragen. Das ist wie
andere HA-Sensoren im Home-Assistant-System sichtbar; es ist **keine private
Inbox mit nutzerspezifischer Zugriffskontrolle**. Die interne Historie ist auf
100 Einträge pro Profil begrenzt.

Über `home_notify.clear_all` können die verwalteten Meldungen einer Person
entfernt werden. Weiter aktive automatische Ereignisse können beim nächsten
Abgleich erneut erscheinen. Um sie dauerhaft auszuschalten, erst das Profil
oder die Kategorie deaktivieren. Vor Entfernen eines Profils am besten
„Profil aktiv“ ausschalten und den Abgleich abwarten; Löschversuche erfolgen
auch bei der Entfernung. iOS muss sie allerdings nicht unmittelbar umsetzen.

Vorhandene Update-Automationen (z. B. „Update Benachrichtigung Max“)
nach erfolgreichem Test deaktivieren, damit es keine doppelten Pushs gibt.
Die Integration überschreibt oder löscht bestehende Automationen nicht.

## Entwicklung und Prüfen

`python -m unittest discover -s tests -v` führt isolierte Tests aus.
Die Home-Assistant-Laufzeit ist hierfür nicht installiert; API-Aufrufe werden
in den Lebenszyklustests simuliert. Keine Aussage über echte Zustellung.

Dokumentation:
- https://companion.home-assistant.io/docs/notifications/notifications-basic/
- https://companion.home-assistant.io/docs/notifications/live-activities/
- https://contributors.home-assistant.io/core/integrations/options-flow/

Symbole der Bilder: [Material Design Icons](https://pictogrammers.com/library/mdi/) (Apache 2.0).
