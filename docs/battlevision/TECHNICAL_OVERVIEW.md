# BattleVision: technische Erklärung

Dieses Dokument beschreibt die implementierte Architektur der Screenshot-Analyse und des aktuellen Owlbear-Workflows. Der Fokus liegt auf dem Code im Repository, nicht auf geplanten Funktionen.

## Überblick

~~~mermaid
flowchart LR
    subgraph O[Owlbear Rodeo im Browser]
        R[Szene: Raster, Karte, Token, Wände]
        X[DM Toolbox Extension]
        R -->|Owlbear SDK| X
    end

    X -->|Kartenbild und Szenengeometrie| A[Lokale FastAPI]
    A -->|Rasterfelder| V[OpenCV Bildanalyse]
    V -->|bis zu 40 Vorschläge| A
    A -->|orange Zellen| X
    X -->|Bestätigung durch DM| A
    X -->|Angreifer, Ziele, Positionen| G[Reichweite und Sichtlinie]
    G -->|lokale grüne/rote Ringe| X
    X -. optionale bestätigte Synchronisation .-> C[Encounter API]
~~~

Die Owlbear-Extension läuft in einem Popover innerhalb des Browsers. Python und FastAPI laufen lokal als Toolbox-API. Die Streamlit-Oberfläche ist ein eigener Teil der Toolbox und öffnet auf Port 8501. Für die Extension selbst genügen Owlbear und die API; die Kartenanalyse wird im Python-Backend ausgeführt.

## Bibliotheken

| Bibliothek | Rolle in BattleVision |
| --- | --- |
| OpenCV (opencv-python-headless) | Bilddekodierung, Farbraumwechsel, Gaussian Blur, Canny, Hough Circles, K-Means und Zeichnen von Overlays |
| NumPy | Bildmatrizen, Merkmalsvektoren, Mittelwerte, Quantile und geometrische Rasterdaten |
| Pillow | Validierung des PNG/JPEG-Dateiformats und Lesen der Bildabmessungen |
| FastAPI und Pydantic | Lokale JSON-API, Eingabevalidierung und Datenmodelle für Szenen, Positionen und bestätigte Hindernisse |
| Streamlit | Oberfläche für die separate Screenshot-Analyse und den bestehenden Combat Helper |
| Owlbear Rodeo SDK (@owlbear-rodeo/sdk) | Lesen von Owlbear-Szenen, Raster, Karten, Tokenlabels, Tokenpositionen und Wandsegmenten sowie Erstellen lokaler Overlay-Formen |
| Vite | Lokaler Entwicklungsserver und Build der Owlbear-Extension für das Popover |

Die Python-Versionen sind in requirements.txt festgelegt. Die JavaScript-Abhängigkeiten und ihre exakten Auflösungen stehen in integrations/owlbear/package-lock.json.

## Zwei BattleVision-Eingabewege

### Screenshot-Analyse

Die Streamlit-Seite BattleVision nimmt einen PNG- oder JPEG-Screenshot entgegen. Grid-Ursprung und Feldgrösse werden manuell kalibriert.

In src/battlevision/detector.py schlägt der klassische Hough Circle Transform annähernd kreisförmige Token vor:

1. OpenCV wandelt RGB in Graustufen um.
2. Ein Gaussian Blur mit Kernel (9, 9) glättet kleine Helligkeitsänderungen.
3. cv2.HoughCircles mit HOUGH_GRADIENT sucht Kreise in konfigurierbarem Radius und Abstand.
4. Die DM kann Labels, Kategorien und Mittelpunkte prüfen, korrigieren, löschen oder ergänzen.

Die Einstellungen für Kanten-Schwelle, Kreisabstand, Akkumulator-Schwelle sowie minimalen und maximalen Radius kommen aus der Oberfläche. Die Akkumulator-Schwelle beeinflusst, wie viele Kreise als Kandidaten akzeptiert werden. Lockerere Werte können mehr Treffer, aber auch mehr Fehlalarme erzeugen.

Dieser Detector erkennt keine Kreaturenidentität. Die Ausgabe enthält keine kalibrierte Wahrscheinlichkeit; der Confidence-Wert wird deshalb als nicht verfügbar gespeichert.

**Wie funktioniert die Kreissuche?** Ein Kreis lässt sich durch Mittelpunkt und Radius beschreiben. HoughCircles sucht in der Kantenstruktur nach Bildpunkten, die zu möglichen Kreisen passen, und lässt diese Hinweise für mögliche Mittelpunkte und Radien abstimmen. Häufen sich die Stimmen an einer Kombination, wird sie als Kreiskandidat ausgegeben. Das macht die Methode robust gegen teilweise undeutliche Kreisränder, aber andere runde Formen und Tokenrahmen können ebenfalls Treffer erzeugen. Darum bleiben die Vorschläge manuell korrigierbar.

### Owlbear-Live-Szene

In der Extension kommen Tokenpositionen und Namen aus dem Owlbear SDK. Die Extension muss keine Token aus dem Kartenbild erkennen und keine Screenshot-Auflösung oder Zoomstufe schätzen.

Beim Klick auf Connect, upload map and suggest blockers:

1. Die Extension liest aus Owlbear die quadratische Rastergrösse, Skalierung, Karte aus der MAP-Ebene, Charakter-Token und vorhandene WALL-Segmente.
2. Sie lädt das Kartenbild vom Owlbear-Bildserver, begrenzt die Analyse auf 50 Megapixel und kodiert das Bild für den API-Upload als JPEG mit höchstens 10 MB.
3. Sie sendet Kartenbild, Rasterursprung, Pixelgrösse pro Zelle, Fuss pro Zelle, Tokenlabels und -positionen sowie Wandsegmente an POST /api/battlevision/owlbear-scene.
4. Das Backend berechnet Bildmerkmale pro Rasterzelle. Die API hält diesen Szenensnapshot nur im Speicher.
5. Die Extension ruft POST /api/battlevision/owlbear-scene/obstacles/suggest auf und zeigt die visuellen Vorschläge zur Prüfung.

Solange das Popover geöffnet bleibt, reagiert die Extension auf Owlbear-Szenenänderungen. Sie liest Positionen erneut, wartet 350 ms nach der letzten Änderung und aktualisiert danach die Szenengeometrie über PATCH /api/battlevision/owlbear-scene. Sie lädt bei einer Tokenbewegung nicht erneut das Kartenbild.

## Hindernisvorschläge: Farbraum und Kanten

Die Live-Analyse ist in src/battlevision/terrain.py implementiert:

1. Die Karte wird anhand des Owlbear-Rasters in Zell-Crops geteilt. Ein Innenabstand von 12 % reduziert Einflüsse der sichtbaren Rasterlinien.
2. Jeder Crop wird nach CIELAB und Graustufen konvertiert.
3. Auf den geglätteten Graustufen (Gaussian Blur (3, 3)) erkennt Canny Kanten mit Schwellwerten 60 und 140.
4. Als Merkmale pro Zelle speichert der Code mittlere Lab-Werte und die Kanten-Dichte.
5. OpenCV K-Means bildet vier Farb-/Texturgruppen und berechnet eine Farbpalette. Die Screenshot-UI nutzt diese Gruppen für ein Analyse-Overlay. Der Owlbear-Vorschlagsschritt verwendet sie nicht zur Hindernisauswahl.
6. Die eigentlichen Hinderniskandidaten werden nur anhand der Kanten-Dichte gewählt: Zellen ab dem 80. Perzentil gelten als Vorschlag; zusätzlich gilt eine minimale Dichte von 0,08. Danach sortiert das Backend nach Kanten-Dichte, schliesst Zellen mit Token aus und begrenzt die Liste auf 40 Zellen.
7. Die DM wählt und bestätigt echte Blocker. Nur bestätigte Zellen werden in die Sichtlinienprüfung übernommen.

Die K-Means-Gruppen sind keine Objektklassen. Das System weiss nicht, ob eine Zelle eine Barrikade oder ein Haus zeigt. Textur, Kanten und Farben können dieselben Merkmale erzeugen.

### Was machen die Bildverarbeitungs-Verfahren?

- **Gaussian Blur (Gauß-Glättung):** Ersetzt Pixelwerte durch einen gewichteten Mittelwert ihrer Umgebung; nahe Pixel zählen stärker. Kleine Flecken und Bildrauschen werden dadurch geglättet. Das hilft Canny und der Kreissuche, erzeugt aber keine Information, die im Bild nicht vorhanden ist.
- **Canny-Kantendetektion:** Sucht starke Helligkeitsänderungen. Zunächst werden Bildrauschen und Gradienten geglättet bzw. berechnet; anschliessend werden dünne Kanten ausgewählt. Zwei Schwellwerte unterscheiden starke Kanten von schwächeren Kanten, die nur weitergeführt werden, wenn sie mit starken Kanten verbunden sind. BattleVision fasst die gefundenen Kanten als Dichte pro Rasterzelle zusammen.
- **CIELAB-Farbmerkmale:** Wandelt RGB-Farben in einen Raum mit einer Helligkeitskomponente und zwei Farbkomponenten um. Das liefert pro Zelle einen mittleren Farbwert, den K-Means zusammen mit der Kanten-Dichte gruppieren kann. Diese Werte helfen bei der Beschreibung und Visualisierung von Bildbereichen, benennen aber keine Objekte.
- **K-Means-Clustering:** Teilt Merkmalsvektoren in eine vorgegebene Zahl von Gruppen auf. Es beginnt mit Gruppenmittelpunkten und wiederholt zwei Schritte: jedes Merkmal wird dem nächsten Mittelpunkt zugeordnet; danach werden die Mittelpunkte aus den zugeordneten Merkmalen neu berechnet. Hier sind es vier Gruppen. K-Means ist unüberwacht: Es erhält keine Beispiele für „Haus“ oder „Barrikade“ und kann diese Bedeutungen daher nicht lernen.
- **Perzentil für Hindernisvorschläge:** Sortiert die gemessenen Kantendichten relativ zur jeweiligen Karte. Das 80. Perzentil ist der Wert, den 80 % der Zellen nicht überschreiten; Zellen im oberen Bereich werden als Kandidaten vorgeschlagen, zusätzlich muss die Dichte mindestens 0,08 betragen. Das passt sich grob an unterschiedlich detailreiche Karten an, kann aber auch Bäume, Steinmuster oder andere strukturierte Flächen vorschlagen. Darum bestätigt die DM die Zellen.

Diese klassische Bildverarbeitung ist nachvollziehbar und benötigt kein trainiertes Modell. Sie liefert Merkmale und Kandidaten; die DM gibt den visuellen Mustern ihre Bedeutung.

## Reichweite und Sichtlinie

Die Extension berechnet die Reichweite in integrations/owlbear/src/main.js mit der Chebyshev-Distanz auf dem quadratischen Raster:

    Distanz = max(|Δx|, |Δy|) × Fuss pro Zelle

Eine Sichtlinie gilt als blockiert, wenn mindestens eine der folgenden Bedingungen zutrifft:

- Das Verbindungssegment schneidet ein explizites Owlbear-Wandsegment. Der Schnitt wird geometrisch mit einem Segment-Schnitt-Test ermittelt.
- Das Segment durchquert eine von der DM bestätigte Hinderniszelle. Dafür läuft die Extension mit einem Supercover-Rastertraversal durch alle getroffenen Rasterzellen.

### Was bedeutet Supercover-Rastertraversal?

Man kann sich das Raster wie ein Schachbrett vorstellen und eine gerade Linie vom Mittelpunkt des Angreiferfeldes zum Mittelpunkt des Zielfeldes ziehen. Der Algorithmus zählt **jedes Feld, das diese Linie berührt**. Das ist der Unterschied zu einem einfachen Rastergang, der unter Umständen nur die Zellen entlang einer bevorzugten Pixel- oder Rasterrichtung auswählt.

BattleVision verwendet dafür einen DDA-artigen Rastergang (Digital Differential Analyzer): Er vergleicht, wann die Linie als Nächstes eine horizontale oder vertikale Zellgrenze erreicht, und geht entsprechend in die Nachbarzelle weiter. Erreicht die Linie eine Ecke genau gleichzeitig in beiden Richtungen, prüft der Code zusätzlich beide seitlich angrenzenden Zellen. Damit kann eine diagonale Linie nicht durch eine Ecke zwischen zwei bestätigten Blockerzellen hindurchrutschen.

Die Start- und Zielzelle werden bei der Hindernisprüfung ausgelassen; geprüft werden die Zellen dazwischen. Trifft die Linie eine bestätigte Hinderniszelle, ist die Sichtlinie blockiert. Das Verfahren erkennt selbst keine Hindernisse: Es prüft nur die Rasterzellen, die zuvor von der DM bestätigt wurden.

Das ist ein anschauliches Beispiel für angewandte Rastergeometrie im Projekt. Der Name klingt komplexer, als die Idee ist: Es handelt sich um einen präzisen geometrischen Algorithmus, nicht um ein trainiertes KI-Modell. Seine Stärke liegt darin, Rand- und Eckfälle auf einem diskreten Raster eindeutig und konservativ zu behandeln.

Zusätzlich prüft die Extension explizite Owlbear-Wandsegmente direkt per geometrischem Segment-Schnitt-Test. Ein Ring ist grün, wenn das Ziel in Reichweite und die Sichtlinie frei ist; andernfalls rot. Drei übereinanderliegende Owlbear-Kreisformen erzeugen den Halo und den Innenring. Die Formen liegen als lokale, private Owlbear-Overlays vor. Die Anzeige ist eine DM-Assistenz und blockiert keine Aktion.

Der Segment-Schnitt-Test vergleicht zwei Linienabschnitte mit ihren Endpunkten: die Sichtlinie zwischen Token und ein von Owlbear geliefertes Wandsegment. Wenn sich die Abschnitte geometrisch schneiden, gilt die Sichtlinie als blockiert. Die Reichweite verwendet die Chebyshev-Distanz: Auf einem quadratischen Raster zählt eine diagonale Bewegung gleich viel wie eine horizontale oder vertikale Bewegung. Dadurch entspricht ein Schritt in eine Nachbarzelle jeweils einem Rasterfeld.

## Datenhaltung und Schnittstellen

- Die Owlbear-Szenendaten werden über POST /api/battlevision/owlbear-scene gesendet.
- Hindernisvorschläge laufen über POST /api/battlevision/owlbear-scene/obstacles/suggest.
- Bestätigungen gehen an PATCH /api/battlevision/owlbear-scene/obstacles.
- Bewegte Tokenpositionen aktualisiert PATCH /api/battlevision/owlbear-scene.
- Der aktuelle Szenensnapshot, Bilddaten und bestätigte Zellen liegen nur im Prozessspeicher der API. Ein API-Neustart löscht sie.
- Die Kartenanalyse und Zielringe verändern nicht automatisch HP, Zustände, Ressourcen oder Initiative.
- Eine separate manuelle Aktion kann Tokenpositionen und Owlbear-Initiative in ein ausgewähltes Encounter schreiben. Die restlichen Kampfwerte bleiben unangetastet.

## Bezug zum CVAI-Kurs

| Kursthema | Implementierung |
| --- | --- |
| Image Processing | Dekodierung, Farbraumtransformation und Raster-Crops |
| Smoothing | Gaussian Blur vor der Kanten- oder Kreiserkennung |
| Color | RGB/Graustufen und CIELAB-Merkmale in der Zellanalyse |
| Edge Detection | Canny-Kantenkarte und Kanten-Dichte pro Zelle |
| Hough Transform | Hough Circle Transform im screenshot-basierten Token-Detector |
| Clustering | OpenCV K-Means gruppiert Zellmerkmale zur Analyse und Visualisierung |
| Geometrie und Tracking | Owlbear liefert aktuelle Positionen; Distanz-, Segment- und Rastertests berechnen die Sichtlinie. Das ist SDK-gestütztes Positions-Update, kein Computer-Vision-Objekttracking. |

## Nicht implementiert

- Kein trainiertes YOLO-Modell, CNN oder Vision Transformer
- Keine semantische Erkennung von Wänden, Häusern, Barrikaden, Terrain oder Kreaturen
- Keine automatische Hidden- oder Partial-Cover-Erkennung
- Kein videobasiertes CV-Tracking
- Noch kein gelabelter Benchmark-Datensatz und keine belastbaren Precision-, Recall- oder mAP-Ergebnisse

Der nächste akademische Evaluationsschritt sollte bekannte Hinderniszellen auf mehreren bisher ungesehenen Karten labeln und die visuellen Vorschläge gegen diese Referenz messen.

## Quellcode-Einstiegspunkte

- Screenshot-Circle-Detector: src/battlevision/detector.py
- Zellmerkmale, K-Means und Kantenkandidaten: src/battlevision/terrain.py
- Owlbear-API-Endpunkte und flüchtiger Snapshot: src/api/app.py
- Screenshot-BattleVision-UI: src/ui/battlevision.py
- Owlbear-SDK, Kartentransfer, Live-Updates, LOS und Overlays: integrations/owlbear/src/main.js
- Extension-Manifest und lokale Vite-Konfiguration: integrations/owlbear/public/manifest.json, integrations/owlbear/vite.config.js
