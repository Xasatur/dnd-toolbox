# BattleVision mit Owlbear Rodeo testen

Diese Anleitung richtet BattleVision auf einem lokalen Computer ein. Sie ist für Projektmitglieder gedacht, die die Owlbear-Extension zum ersten Mal ausprobieren.

## Was BattleVision macht

BattleVision liest auf Knopfdruck eine Karte aus einer geöffneten Owlbear-Szene. Die Extension überträgt das Kartenbild, das Owlbear-Raster, Token-Namen und -Positionen sowie vorhandene Owlbear-Wände an die lokale DM Toolbox.

Die Bildanalyse schlägt Kartenfelder vor, die wegen ihrer Kantenstruktur mögliche Hindernisse enthalten. Diese Vorschläge sind keine automatische Wand- oder Geländeerkennung. Die DM prüft die orange markierten Felder und bestätigt die tatsächlichen Hindernisse. Danach kann sie einen Angreifer, Ziele und eine Reichweite wählen. Die Extension färbt die Ziel-Token grün, wenn sie innerhalb der Reichweite und nicht blockiert sind, und rot, wenn sie blockiert oder zu weit entfernt sind.

Die Extension arbeitet als Assistenz. Sie trifft keine Kampfentscheidung und verhindert keinen Angriff. Sie ermittelt auch nicht, ob eine Kreatur Hidden ist.

## Voraussetzungen

- Windows, macOS oder Linux
- Python 3.10 oder neuer
- Node.js 18 oder neuer, inklusive npm
- Owlbear Rodeo im Browser
- Eine lokale Kopie dieses Repositorys

Die Toolbox und der Extension-Server müssen auf demselben Computer laufen wie der Owlbear-Browser. 127.0.0.1 verweist immer auf den eigenen Computer. Eine Person kann daher nicht einfach die lokale Extension-URL einer anderen Person verwenden.

## 1. Repository und Toolbox starten

Öffne ein Terminal im Projektordner.

Unter Windows PowerShell:

    python -m venv .venv
    .\.venv\Scripts\Activate.ps1
    python -m pip install -r requirements.txt
    python -m pip install --no-deps -e .
    if (!(Test-Path .env)) { Copy-Item .env.example .env }
    python run.py

Unter macOS oder Linux:

    python3 -m venv .venv
    source .venv/bin/activate
    python -m pip install -r requirements.txt
    python -m pip install --no-deps -e .
    test -f .env || cp .env.example .env
    python run.py

Lass dieses Terminal geöffnet. Standardmässig startet die Toolbox-API auf http://127.0.0.1:8000 und die DM Toolbox auf http://localhost:8501. Öffne die DM Toolbox einmal, um sicherzustellen, dass sie läuft.

## 2. Owlbear-Extension starten

Öffne ein zweites Terminal im Projektordner:

    cd integrations/owlbear
    npm.cmd ci
    npm.cmd run dev

npm.cmd ci ist nur beim ersten Einrichten oder nach Änderungen an package-lock.json nötig. Lass auch dieses Terminal geöffnet. Vite stellt die lokale Extension unter Port 5173 bereit.

## 3. Extension im Owlbear-Profil hinzufügen

1. Öffne Owlbear Rodeo im selben Browser und auf demselben Computer.
2. Öffne dein Owlbear-Profil und wähle Add Extension.
3. Füge als Installationsadresse ein:

       http://127.0.0.1:5173/manifest.json

4. Füge die Extension deinem Profil hinzu.
5. Öffne einen Raum. Aktiviere DM Toolbox Sync in den Raum-Einstellungen oder beim Erstellen des Raums.
6. Öffne eine Szene mit einem quadratischen Raster.
7. Öffne die Extension über ihr Symbol oben links.

Die Extension muss einmal im Owlbear-Profil hinzugefügt und danach im Raum aktiviert werden. Das Hinzufügen allein aktiviert sie noch nicht in einem Raum. Owlbear beschreibt diesen Ablauf ebenfalls in der [offiziellen Installationsanleitung](https://docs.owlbear.rodeo/extensions/tutorial-hello-world/install-your-extension/).

## 4. Szene vorbereiten

- Lege das Kartenbild als Bild in die Owlbear-Ebene MAP.
- Verwende ein quadratisches Raster, das auf der Karte ausgerichtet ist.
- Lege Kreaturen-Token auf die Ebene CHARACTER.
- Gib Token im Owlbear-Texteditor ein Label, zum Beispiel Sariel oder Goblin 1. BattleVision zeigt dieses Label in der Auswahl an.
- Am einfachsten ist ein Raum mit genau einem Kartenbild. Wenn mehrere Karten auf der Ebene MAP liegen, wähle im Popover die gewünschte Karte aus.

## 5. Erste Analyse ausführen

1. Starte zuerst die DM Toolbox und danach den Extension-Server.
2. Öffne das Owlbear-Popover.
3. Prüfe die API-Adresse. Der Standard ist http://127.0.0.1:8000. Falls deine lokale .env einen anderen TOOLBOX_API_PORT festlegt, trage diesen Port hier ein.
4. Drücke Connect, upload map and suggest blockers. Bei genau einer Karte verbindet sich die Extension mit der Toolbox, überträgt die Karte und schlägt Hindernisfelder vor. Bei mehreren Karten wählst du zuerst eine Karte aus.
5. Prüfe die orange markierten Felder auf der Owlbear-Karte. Nutze Select all candidates als Ausgangspunkt, falls das passt, und entferne dann falsche Vorschläge. Drücke Confirm checked blockers. Die orange Felder verschwinden.
6. Wähle unter Check targets den Angreifer, markiere ein oder mehrere Ziele und stelle deren Reichweite in Fuss ein. Drücke Show target rings on map.
7. Bewege ein Token in Owlbear. Solange das Popover offen bleibt, aktualisiert BattleVision dessen Position und zeichnet die Zielringe neu.

Die Reichweite wird anhand des quadratischen Rasters berechnet. Bei einem normalen 5e-Raster zählt auch die Diagonale als ein Feld. Die Reichweite pro Feld kommt aus der in Owlbear eingestellten Skalierung.

## Was die Ergebnisse bedeuten

- Orange Felder sind Bildanalyse-Vorschläge. Sie sind weder bestätigte Wände noch automatisch erkannte Objekte.
- Bestätigte Felder blockieren die Sichtlinie im BattleVision-Modell, bis eine neue Karte übertragen wird oder die lokale API neu startet.
- Grüne Ringe bedeuten: innerhalb der eingestellten Reichweite und kein bestätigter oder expliziter Owlbear-Wandblocker auf der Sichtlinie.
- Rote Ringe bedeuten: ausserhalb der Reichweite oder durch einen bestätigten Blocker beziehungsweise eine Owlbear-Wand blockiert. Die Statusliste benennt den jeweiligen Grund.
- Ein Ergebnis ändert keine HP, Initiative, Zustände oder Aktionen.
- Die optionale, eingeklappte Funktion Sync token positions to a combat encounter schreibt erst nach einer separaten Bestätigung Positionen und, falls vorhanden, Initiative in das gewählte Encounter.

## Wenn es nicht klappt

| Anzeige oder Problem | Prüfen |
| --- | --- |
| Toolbox-Verbindung schlägt fehl | Läuft python run.py? Stimmt der Port im Feld Toolbox API mit TOOLBOX_API_PORT in deiner lokalen .env überein? |
| Owlbear wartet auf eine Szene | Ist die Extension im aktuellen Raum aktiviert und eine Szene geöffnet? |
| Keine Karte gefunden | Liegt ein Kartenbild auf der Owlbear-Ebene MAP? |
| Keine Tokens in der Auswahl | Liegen die Token auf CHARACTER und haben sie ein Textlabel? |
| Bildanalyse meldet CORS oder kann das Bild nicht lesen | Der Browser kann das Kartenbild nicht vom Owlbear-Bildserver abrufen oder die API blockiert die Extension-Origin. Prüfe, ob die Karte normal in Owlbear angezeigt wird. Die lokale API erlaubt standardmässig localhost:5173; bei einem geänderten Vite-Host prüfe TOOLBOX_CORS_ORIGINS in .env. |
| Änderungen am Code erscheinen nicht | Lass Vite laufen, führe in integrations/owlbear npm.cmd run build aus und schliesse und öffne das Owlbear-Popover erneut. |

## Daten und Grenzen

Die lokale API hält nur die zuletzt übertragene Owlbear-Szene im Arbeitsspeicher. Kartenbild und bestätigte Hindernisfelder werden nicht in die Encounter-Datenbank geschrieben. Ein Neustart der API oder das Übertragen einer anderen Karte entfernt die vorherige Hindernisbestätigung.

Die Extension benötigt ein quadratisches Raster. Sie erkennt keine Kreaturen anhand ihrer Illustration und klassifiziert keine Häuser, Barrikaden, Bäume oder andere Geländearten semantisch. Kantenreiche Teppiche, Holzmaserung und Dekoration können ebenfalls Vorschläge auslösen. Die DM entscheidet, welche Zellen wirklich blockieren.

Die App bindet ihre lokale API standardmässig nur an den eigenen Computer und hat keine Benutzerkonten. Teile weder die API öffentlich noch öffne den Port für ein gemeinsames Netzwerk.

Weitere Details stehen in der [technischen Erklärung](TECHNICAL_OVERVIEW.md) und in den [Extension-Entwicklungsnotizen](../../integrations/owlbear/README.md).
