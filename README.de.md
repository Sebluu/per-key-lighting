# Per-Key Lighting

**RGB-Tastaturbeleuchtung über OpenRGB steuern**

Farben und Helligkeit pro Taste einstellen, Profile am Bildschirm ansehen und die Beleuchtung live wechseln. Für die **CHERRY MX 10.0N RGB** gibt es eine eigene deutsche ISO-Tastaturansicht. Andere OpenRGB-Tastaturen lassen sich über ihre gemeldeten LEDs und verfügbaren Gerätemodi steuern. Editierbare Lichtprofile für The Witcher 3 und Crimson Desert sind enthalten. [English documentation](README.md)

Per-Key Lighting ist eine eigenständige Linux-App mit GTK 4 und libadwaita. Sie verbindet sich über das lokale SDK mit OpenRGB. OpenRGB stellt den Treiber bereit und kommuniziert mit der Tastatur.

## Screenshots

![Witcher-3-Profil in Per-Key Lighting](docs/screenshots/witcher-profile.webp)

![Crimson-Desert-Tasteneditor mit ausgewählter Grappling-Gruppe](docs/screenshots/crimson-key-editor.webp)

## Start auf Ubuntu

Die App verwendet Python und die GTK-Bibliotheken aus Ubuntu 24.04 oder neuer. Falls die Bibliotheken fehlen, einmalig installieren.

```bash
sudo apt install python3 python3-gi python3-gi-cairo gir1.2-gtk-4.0 gir1.2-adw-1
```

Das Projekt entpacken und im Projektordner starten.

```bash
/usr/bin/python3 app.py
```

Die Vorschau funktioniert sofort. Für die Tastaturverbindung das bereits eingerichtete OpenRGB Flatpak öffnen. Im Reiter **SDK Server** den Host **127.0.0.1** und Port **6742** einstellen und den Server starten. Alternativ die laufende OpenRGB-Instanz zuerst regulär beenden und dann diese einzelne Instanz starten.

```bash
flatpak run --branch=stable org.openrgb.OpenRGB --gui --server --server-host 127.0.0.1 --server-port 6742
```

In Per-Key Lighting **Tastatur erkennen** wählen. Falls OpenRGB das Modell noch nicht anzeigt, zuerst die Erkennung dort prüfen. Die bestehende udev-Konfiguration kann weiterverwendet werden. Beide Apps aus dem normalen Benutzerkonto starten.

## Bedienung

1. Ein Spielprofil oder **Eigenes Profil** wählen. Die Vorschau zeigt Gruppenfarben und Helligkeit. Über eine Taste fahren oder sie mit Maus oder Tastatur auswählen, um den Kontext anzuzeigen.
2. Gruppe, Text oder eine kräftige Grundfarbe wählen. **Tastenhelligkeit** skaliert alle drei RGB-Kanäle derselben Taste im gleichen Verhältnis. **Gruppenfarbe** setzt die individuelle Farbe zurück. **Speichern** speichert eine lokale Kopie eines mitgelieferten Profils. **Exportieren** gibt den aktuellen Entwurf als JSON aus.
3. Im Modus **Einzeltasten** steuert das Profil die einzelnen LEDs. Unbelegte Tasten werden dabei dunkel, sofern kein Verlauf aktiv ist. Nach der Erkennung zeigt die Modusliste zusätzlich die von OpenRGB gemeldeten Geräteeffekte. Dazu können etwa Wave, Breathing und Spectrum gehören. Die Bildschirmvorschau zeigt dafür die gewählte Grundfarbe. Die Animation selbst läuft auf der Tastatur. Effekte wie Spectrum bestimmen ihre Farben selbst. Die App rechnet die Helligkeit auf die vom Gerät gemeldeten Stufen um.
4. Zum Übertragen **Auf Tastatur anwenden** und anschließend **Übertragen** wählen. **App bei der GNOME-Anmeldung öffnen** startet nur das Fenster. Für die Hardware ist danach weiterhin eine ausdrückliche Bestätigung nötig.

## Stand der Spielprofile

| Gruppe | The Witcher 3 | Crimson Desert · Klassisch |
| --- | --- | --- |
| Bewegung und Ausweichen | WASD, Alt, Leertaste, Shift | WASD, Alt, Leertaste, Shift, C |
| Kampf, Grappling und Magie | 1/2 Schwerter, 3–7 Zeichen, Q Zeichen wirken | F fürs Grappling mit linker oder rechter Maustaste, Strg für Deckung, Tab für Axiom-Kraft, Q für präzise Axiom-Kontrolle |
| Interaktion und Reittier | E interagieren oder absteigen, X Pferd rufen oder anhalten | E und weitere Kontexttasten, H Reittier rufen, R zum Absteigen je nach Preset |
| Auswahl und Proviant | Tab Schnellzugriff, R/F und je nach Version T/Y für Verbrauchsplätze | F1 Gefährten, F2 Ausrüstung, F3 Proviant/Fähigkeiten, 1–4 für Element-Schnellauswahl bei entsprechender Einstellung |

Für F4 in Crimson Desert und F1–F4 in Witcher 3 liegt in den gesichteten Quellen keine verlässliche Standardaktion vor. Diese Tasten haben daher keinen Vorgabefarbcode. Das Crimson-Desert-Profil verwendet die dokumentierte klassische PC-Belegung, einschließlich älterer Tabellen, und kennzeichnet im Spiel zu prüfende Stellen. Für beide Spiele kann die Zuordnung von Y und Z von der Eingabeerkennung abhängen. Quellen und Kontext stehen im jeweiligen Profil unter **Quellen und Belegungshinweise**. Das Tool überträgt ausschließlich Beleuchtungseinstellungen.

## Eigene Effekte

Mit **+** unter **Farbeffekt** lässt sich etwa [Frostlicht](effects/winter.json) importieren. Ein Manifest der Version 1 hat diese Felder.

```json
{
  "schema": "cherry-glass.effect",
  "version": 1,
  "name": "Frostlicht",
  "groups": {"movement": "#7decfa", "grapple": "#a7afff"},
  "gradient": {"axis": "horizontal", "start": "#12233c", "end": "#3f2453"}
}
```

Mindestens `groups` oder `gradient` ist erforderlich. `axis` akzeptiert `horizontal` oder `vertical`. Der Verlauf füllt Tasten ohne Gruppe oder eigene Farbe. Eine eigene Tastenfarbe hat Vorrang vor den Gruppenfarben. Gültige Gruppen sind `movement`, `combat`, `grapple`, `interact`, `mount`, `wheel`, `food`, `magic` und `menu`. Beim Speichern oder Exportieren werden die resultierenden Farben in das Profil übernommen. Die Schnittstelle unterstützt statische Farbtransformationen und führt keine Skripte oder Befehle aus. Für animierte Effekte stehen die Gerätemodi zur Verfügung.

Profile nutzen `schema: "cherry-glass.profile"`, `version: 1` und `layout: "iso-de"`. Weitere Felder sind `name`, `brightness` (0–100), `mode`, optional `mode_color`, `group_colors`, `notes` und `sources`. `keys` ordnet der deutschen Tasten-ID einen Eintrag mit `group`, optional `action`, `color` und `level` (0–100) zu. Die beiden mitgelieferten Profile sind vollständige Beispiele. Lokale Profile und Effekte liegen unter `~/.config/cherry-glass/` beziehungsweise `$XDG_CONFIG_HOME/cherry-glass/`.

## Gerätespeicher und Wiederherstellung

OpenRGB kennzeichnet den CHERRY-Modus **Custom** und diverse Effekte als automatisch speichernd. Schon das Übertragen kann also vorhandene Beleuchtung im Gerätespeicher ersetzen. Wenn die aktuelle Beleuchtung wichtig ist, vorher ein verfügbares OpenRGB-Profil sichern und kontrollieren, ob es die gewünschten Farben enthält. Per-Key Lighting legt vor jedem Schreibversuch den zuletzt vom OpenRGB-Server gemeldeten Zustand als `last-openrgb-snapshot.json` ab. Das ist ein Diagnoseabbild des SDK-Zustands. Für eine Sicherung des vollständigen Gerätespeichers reicht es nicht aus. Ein bereits überschriebenes Witcher-Profil lässt sich nur wiederherstellen, wenn eine separate Kopie existiert oder es noch an anderer Stelle gespeichert ist.

Nur OpenRGB greift direkt auf die Hardware zu. Per-Key Lighting verwendet den SDK-Server über Loopback und serialisiert seine eigenen Vorgänge. Während der Übertragung bitte keine OpenRGB-Effektschleife, anderen RGB-Client oder erneute Gerätesuche starten. Das SDK kann konkurrierende Einstellungen anderer Clients nicht exklusiv sperren. Die App prüft Modell, Hersteller, Matrix und Modus vor der Übertragung. Die SDK-Rückmeldung bestätigt den Serverzustand. Die tatsächliche Darstellung muss am Gerät kontrolliert werden. EU- und US-Modellkennung werden erkannt. Die Tastenansicht und Koordinaten setzen eine physische ISO-DE-Tastatur voraus.


## Animierte Effekte

Nach der Erkennung bietet die **Effekt-Schnellauswahl** je nach Modell Regenbogen, Welle, Atmen, Wirbel oder Radial. Das **Tempo** lässt sich ändern, wenn der Gerätemodus es erlaubt. Über **Auf Tastatur anwenden** oder **Live** überträgst du die Einstellung. Danach läuft der Effekt in der Tastatur.

Unter **Farbeffekt** findest du die bewegten Muster Prism Rings, Neon Mirror und Kaleidoscope. **Vorschau starten** spielt sie im Fenster ab. Auf Tastaturen mit einem OpenRGB-**Direct**-Modus ohne automatische Speicherung kannst du das Muster auch auf der Tastatur starten. Es werden höchstens acht Bilder pro Sekunde gesendet. Beim Stoppen bleibt das letzte Bild sichtbar, bis du ein Profil anwendest. Bei der CHERRY MX 10.0N sind eigene Animationen auf die Vorschau beschränkt. Auf der Tastatur laufen ihre eingebauten Effekte. Über **Ähnlichen Geräteeffekt verwenden** gelangst du vom Muster direkt zum passenden Geräteeffekt.

Für eigene Muster kopiere [Prism Rings](effects/motion/prism-rings.json) und importiere deine bearbeitete JSON-Datei mit **+**. In `motion` stehen Form (`mirror`, `rings`, `kaleidoscope`), 2–8 Hex-Farben, Dichte (1–8) und Geschwindigkeit (0,05–0,5 Zyklen pro Sekunde).

## Weitere OpenRGB-Tastaturen

Meldet OpenRGB mehrere Tastaturen, kannst du nach der Erkennung ein Gerät auswählen. Für andere Modelle zeigt die App die von OpenRGB gemeldeten LEDs oder Beleuchtungszonen. Die Benennung hängt vom Treiber ab. Geräteprofile sind an die gemeldete LED-Zuordnung des Modells gebunden. Die mitgelieferten ISO-DE-Spielprofile sind für die CHERRY-Ansicht gedacht. Gerätespezifische Zonenfunktionen ohne entsprechenden SDK-Modus bleiben in OpenRGB zu bedienen. Die allgemeine Ansicht wurde mit simulierten Geräten geprüft.

## Prüfung und Quellen

```bash
/usr/bin/python3 -m unittest discover -s tests -v
/usr/bin/python3 tests/gui_smoke.py
```

Der zweite Test braucht eine grafische Sitzung und öffnet kurz das Fenster. Die Hardwaretests simulieren OpenRGB. Die LED-Reihenfolge ist aus der veröffentlichten OpenRGB-Matrix und der physischen ISO-Tastenanordnung abgeleitet. Für die MX 10.0N EU berücksichtigt die Zuordnung eine am Gerät beobachtete Verschiebung der Funktionsreihe. F10 und Pause sind aus der benachbarten Reihenfolge abgeleitet. ISO-Enter, die zusätzliche ISO-Taste und die langen Nummernblocktasten sind noch am Gerät zu prüfen.

- [OpenRGB SDK und Paketformate](https://github.com/CalcProgrammer1/OpenRGB/blob/master/Documentation/OpenRGBSDK.md)
- [CHERRY-Geräteerkennung in OpenRGB](https://github.com/CalcProgrammer1/OpenRGB/blob/master/Controllers/CherryKeyboardController/CherryKeyboardControllerDetect.cpp)
- [CHERRY-Matrix und automatische Speicherung in OpenRGB](https://github.com/CalcProgrammer1/OpenRGB/blob/master/Controllers/CherryKeyboardController/RGBController_CherryKeyboard.cpp)
- [cherryrgb-rs und dessen Erfahrungsberichte zur MX 10.0N](https://github.com/skraus-dev/cherryrgb-rs/issues/22)

## Symbole und Live-Übertragung

In der Tastenansicht zeigen Farbfelder und Symbole die Auswahl direkt an. Über **Symbol ändern** lässt sich im Profil ein kurzes Unicode-Symbol für die ausgewählte Gruppe speichern. Effektmanifeste unterstützen optional `icons` für Gruppensymbole. **Live** überträgt nach Bestätigung auch Profilwechsel. Beim Bearbeiten einer Farbe wartet die App kurz, bevor sie die Änderung sendet. Die Funktion ist beim nächsten App-Start wieder aus. Bei einem Verbindungsfehler schaltet sie sich ab.

Das Projekt wird unabhängig gepflegt. CHERRY bezeichnet das unterstützte Gerät, OpenRGB die Software für den Gerätezugriff und die Spielenamen die mitgelieferten Lichtprofile. Eine Verbindung zu den Herstellern oder Rechteinhabern besteht nicht.
