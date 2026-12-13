# AI-Plotting – Vom Foto zur Stiftzeichnung

Wiedererkennbare KI-Porträts für einen selbstgebauten Stiftplotter.

Einzelprojekt von Bao Nam Nguyen im Modul *AI D5.1.2: Advances in Intelligent Systems* (Prof. Dennis Müller),
Studiengang Data Science, AI and Infrastructures (DAISY), Hochschule Düsseldorf. Vorgestellt auf der KI-CON 2027.

![Foto, Entwurf und Porträt mit Stiftheben](plotlet-studio/docs/auswertung/portraet-mit-stiftheben.png)

## Projektidee

Ein Besucher macht ein Selfie, und wenige Minuten später zeichnet ein kleiner Stiftplotter
([plotlet](https://github.com/LingDong-/plotlet)) ein Porträt auf eine Postkarte. Die Herausforderung: Ein Stift kennt
nur „Linie oder keine Linie“, hat eine feste Breite und braucht für jeden Strich Zeit. Das Porträt muss trotzdem
**erkennbar dieselbe Person** zeigen und in wenigen Minuten fertig sein.

Statt ein generatives Modell Pixel malen zu lassen, verbindet das Projekt mehrere spezialisierte Netze mit klassischen,
steuerbaren Verfahren:

1. **Gesicht und Zonen:** YuNet (Gesichtsdetektion), DeepLabV3 (Person freistellen), SegFormer (19 Gesichtszonen).
2. **Linien:** *Informative Drawings* (Linienzeichnung), Skelettierung zu Strichen, Schraffur entlang eines
   Richtungsfelds (Jobard–Lefer), Stippling für Flächen.
3. **Optionale Verbesserungsschleife:** Simulated Annealing rastert den Entwurf in echter Stiftbreite, vergleicht ihn mit
   dem Foto (Ton auf zwei Skalen, Augen/Mund gewichtet, Strafen für zu dunkle Stellen und verschmelzende Striche) und
   hält ein Plotzeit-Budget ein.
4. **Optional CLIPasso:** Nachbau von Vinker et al. (2022) als Porträt-Stil, wahlweise frei oder aus dem Entwurf.
5. **Plotreihenfolge:** Nearest Neighbour + 2-opt + Or-opt, damit der Stift möglichst wenig leer fährt.

**Forschungsfrage:** Wie gut bleibt eine Person in einer Stiftzeichnung erkennbar, und welche Verfahrensbausteine
tragen dazu bei? Gemessen wird mit einem unabhängigen Gesichtserkennungsnetz (SFace), ergänzt um Identifikationsrate,
Landmarken-Fehler und CLIP-Ähnlichkeit, auf 48 KI-generierten Testgesichtern mit vorab festgelegten Hypothesen
([Studienplan](plotlet-studio/studie/README.md)).

**Ergebnis** ([alle Zahlen](plotlet-studio/studie/ERGEBNISSE.md), 696 Zeichnungen): Das Porträt mit Stiftheben ordnet
SFace in 52 % der Fälle der richtigen von 48 Personen zu (Zufall 2 %). Mit der CLIPasso-Verfeinerung aus dem Entwurf
steigt das auf 71 %, die Ähnlichkeit um +0,061 (95-%-KI 0,042 bis 0,080, besser bei 38 von 48 Gesichtern), bei rund
1 Minute Rechenzeit auf der GPU. Die lokale Suche hält die Ähnlichkeit und spart Plotzeit. Eine frei erzeugte
CLIPasso-Skizze gefällt dem Netz CLIP, ist für SFace aber schlechter erkennbar.

## Voraussetzungen

| Was | Wofür |
|---|---|
| Python 3.10–3.12 | lokaler Webserver und KI-Server |
| Chrome oder Edge | Web Serial / Web Bluetooth zum Plotter |
| NVIDIA-Grafikkarte mit CUDA (empfohlen) | KI-Funktionen; Porträt läuft auch auf der CPU, CLIPasso nur mit GPU |
| plotlet-Stiftplotter (Arduino Nano oder ESP32) | zum Zeichnen; ohne Plotter läuft der Simulator |
| ca. 4 GB Speicher für Pakete, 1–5 GB für Modelle | Modelle werden beim ersten Gebrauch geladen |

Python-Abhängigkeiten: [`plotlet-studio/ki/requirements.txt`](plotlet-studio/ki/requirements.txt) und PyTorch
(`torch`, `torchvision`). Die Web-App selbst hat keine Abhängigkeiten und keinen Build-Schritt.

## Installation und Start

### Windows

```bat
cd plotlet-studio
start.bat        :: nur die Web-App (Plotter steuern, Zeichnen, Simulator)
start-ki.bat     :: Web-App + KI-Server; richtet beim ersten Start ki\.venv ein
```

Danach öffnet sich `http://localhost:8000` im Browser.

### macOS / Linux

```bash
cd plotlet-studio
python3 -m venv ki/.venv
source ki/.venv/bin/activate
pip install torch torchvision                # mit NVIDIA-GPU: passende CUDA-Variante von pytorch.org
pip install -r ki/requirements.txt
python ki/server.py --open                   # Web-App + KI-Server auf http://localhost:8000
```

Nur die Web-App ohne KI: `python3 -m http.server 8000 --bind 127.0.0.1` im Ordner `plotlet-studio`.

## Nutzung

1. Plotter per USB anschließen und in der App verbinden (oder den Simulator verwenden).
2. Im Reiter **KI** das *Eine-Linie-Porträt* bzw. den **Selfie-Modus** wählen, Foto aufnehmen oder Datei laden.
3. Stil wählen (*Porträt mit Stiftheben*, optional *Verbesserungsschleife*, *CLIPasso*), Plotzeit-Limit setzen, plotten.

Ausführliche Bedienung, Tastenkürzel, Messe-Betrieb und Protokoll: [`plotlet-studio/README.md`](plotlet-studio/README.md).

### Tests und Auswertung reproduzieren

```bash
cd plotlet-studio
ki/.venv/Scripts/python -m unittest discover -s ki/tests    # Linux/macOS: ki/.venv/bin/python
ki/.venv/Scripts/python studie/studie.py                    # Studie (fortsetzbar, mehrere Stunden)
ki/.venv/Scripts/python studie/auswertung.py                # Tabellen und Abbildungen
```

## Struktur

| Pfad | Inhalt |
|---|---|
| `plotlet-studio/index.html`, `js/`, `css/` | Web-App: Bedienung, Selfie-Modus, Kamera, Simulator, Plotplanung |
| `plotlet-studio/firmware/` | Arduino-Firmware des Plotters |
| `plotlet-studio/ki/` | KI-Server (FastAPI) und Porträt-Pipeline (`oneline.py`, `refine.py`, `plotplan.py`, `clipasso.py`) |
| `plotlet-studio/ki/tests/` | automatische Tests |
| `plotlet-studio/cloud/` | optionale Upload-Website für den Messebetrieb (Docker) |
| `plotlet-studio/studie/` | Studienplan mit vorab formulierten Hypothesen, Durchführung und Auswertung |
| `plotlet-studio/docs/` | Konzept, Auswertung, Poster, Präsentation |
| `plotlet-studio/vergleich/`, `experimente/` | Stilvergleich, CLIPasso-Experiment |

## Daten und Datenschutz

Die 48 Testgesichter sind KI-generiert. Das zusätzliche Beispielbild zeigt die Astronautin Eileen Collins und stammt aus
dem gemeinfreien NASA-Bildbestand ([Bildnachweis bei scikit-image](https://scikit-image.org/docs/stable/api/skimage.data.html#skimage.data.astronaut)). Fotos von Besuchern werden nur mit Zustimmung verarbeitet, ohne Ortsdaten neu kodiert und
nach dem Plotten gelöscht, spätestens nach 24 Stunden (Details: Abschnitt *Messe-Betrieb* in
[`plotlet-studio/README.md`](plotlet-studio/README.md)). Sie landen nie im Repository.

## Lizenz

Eigener Code und eigene Dokumentation: [MIT-Lizenz](LICENSE).

Bestandteile Dritter behalten ihre Lizenz:
- Hershey-Fontdaten (`plotlet-studio/js/hershey.js`) und Hardware-Vorlage aus
  [plotlet](https://github.com/LingDong-/plotlet) von Lingdong Huang. Der [MIT-Lizenzhinweis](plotlet-studio/js/LICENSE-plotlet.txt) liegt den übernommenen Daten bei.
- Das HSD-Logo auf dem Poster und die zugehörigen Bilddateien sind von der MIT-Freigabe dieses Projekts ausgenommen.
  Für eine eigene Verwendung gelten die [Hinweise der Hochschule Düsseldorf](https://www.hs-duesseldorf.de/hochschule/verwaltung/kommunikation-marketing/cd).
- Vortrainierte Modelle werden **nicht** mitgeliefert, sondern beim ersten Gebrauch geladen. Es gelten die Lizenzen der
  jeweiligen Quellen: YuNet und SFace (OpenCV Zoo), DeepLabV3 (torchvision), SegFormer face-parsing (Hugging Face,
  jonathandinu), Informative Drawings (Chan et al. 2022), CLIP (OpenAI / open_clip), Stable Diffusion Turbo
  (Stability AI).

## Quellen

- L. Huang: *plotlet* – Open-Source-Stiftplotter.
- C. Chan, F. Durand, P. Isola (2022): *Learning to generate line drawings that convey geometry and semantics*. CVPR.
- Y. Vinker et al. (2022): *CLIPasso: Semantically-Aware Object Sketching*. SIGGRAPH.
- B. Jobard, W. Lefer (1997): *Creating evenly-spaced streamlines of arbitrary density*.
- A. Secord (2002): *Weighted Voronoi Stippling*. NPAR.

Beim Programmieren wurde ein KI-Coding-Assistent eingesetzt. Architektur, Entscheidungen, Studienplan und Bewertung
stammen vom Autor und wurden mit Tests und Messungen geprüft.
