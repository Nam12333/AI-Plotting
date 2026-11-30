# Plotlet Studio

Web-Oberfläche für den [plotlet](https://github.com/LingDong-/plotlet)-Stiftplotter. Funktioniert mit der
Original-Firmware (`plotter_nano_arduino`, `plotter_esp_arduino`); an der Firmware muss nichts geändert werden.

## Starten

1. `start.bat` doppelklicken. Das Skript startet einen lokalen Server (Python nötig) und öffnet `http://localhost:8000`.
2. Im Browser **Chrome oder Edge** verwenden. Nur diese Browser unterstützen Web Serial bzw. Web Bluetooth.

Ohne Python: `npx serve .` oder ein beliebiger anderer statischer Webserver. Es gibt keinen Build-Schritt und keine Abhängigkeiten.

## Ablauf

1. **Stift an den Startpunkt stellen**: Zahnstange mittig, Stiftspitze an der Oberkante der Karte. Der Plotter hat keine Referenzfahrt, dieser Punkt ist (0,0).
2. **Inhalt hinzufügen**: SVG, Bild, Text oder Muster per Drag & Drop oder über den Reiter *Hinzufügen*.
3. **Anordnen**: Objekte auf der Karte verschieben, an den Ecken skalieren und am runden Griff drehen (Shift rastet ein).
4. **Verbinden**: *USB*, *Bluetooth* oder *Simulator* wählen und auf *Verbinden* klicken.
5. Optional **Rahmen abfahren**: Der Plotter fährt mit angehobenem Stift den Umriss der Zeichnung ab. So prüfst du die Lage auf der Karte.
6. **Start**. *Pause* hebt den Stift an. *Stopp* bricht ab, danach kann der Plot **ab dem letzten Befehl fortgesetzt** werden.

## Was gegenüber der Original-Software besser ist

| Bereich | Neu |
|---|---|
| Bedienung | Moderne Oberfläche (Hell/Dunkel), Drag & Drop, mehrere Objekte pro Karte, Verschieben/Skalieren/Drehen mit der Maus, Rückgängig/Wiederholen, automatische Sicherung im Browser |
| Import | Eigener SVG-Parser: alle Pfadbefehle inkl. Bögen, Transformationen, `<use>`, Formen. Optional verdecken gefüllte Flächen dahinterliegende Linien. Dazu `.hlr.svg`, JSON, **Bild → Schraffur** (1–4 Tonstufen), Hershey-Text **mit Umlauten**, Muster und ein Kalibrier-Quadrat (100 mm) |
| Optimierung | Schnelle Reihenfolge-Optimierung mit Rasterindex, Linien werden bei Bedarf umgedreht, kleine Lücken ohne Stiftheben, Vereinfachung, Zuschnitt auf den sicheren Bereich |
| Befehle | Kein Rundungsfehler, auch bei Y-Faktor ≠ 1 (Riemen-Umbau). Kollineare Bewegungen werden korrekt zusammengefasst; im Original konnte dabei durch 0 geteilt werden |
| Verbindung | Robuster Zeilenleser, Timeouts statt Hängenbleiben, Erkennung von Verbindungsabbrüchen, Wartezeit nach dem Reset des Nano, Bluetooth mit Retry |
| Auftrag | Pause/Stopp/Fortsetzen ab Befehl N, Live-Fortschritt auf der Karte, Restzeit mit Selbstkorrektur, Uhrzeit bei Fertigstellung, Bildschirm bleibt wach, Ton am Ende |
| Steuerung | Positionsanzeige, Verfahren in Schritten 10/50/100/500, Nullpunkt setzen, zum Nullpunkt fahren, Konsole mit Prüfung der Befehle |
| Export | Befehlsliste (.txt), SVG in mm, Polylinien (.json), Projektdatei |

## Portrait aus einem Foto

Im Reiter *Hinzufügen* auf **Foto → Portrait** klicken und ein Foto auswählen. Im Reiter *Objekt* stehen dann diese Stile zur Wahl:

| Stil | Wirkung |
|---|---|
| **Konturen + Schraffur** (Standard) | Umrisse von Gesicht, Augen und Haaren plus Schatten, wirkt wie eine Bleistiftzeichnung |
| **Nur Konturen** | klare Strichzeichnung, wenige Linien, schnell geplottet |
| **Schraffur** | Tonwerte über Kreuzschraffur |
| **Wellenlinien** | eine durchgehende Linie, sehr fotoähnlich aus der Entfernung, kaum Stift-Absetzen |
| **Spirale** | eine einzige Spirallinie von innen nach außen |

Regler: **Detail** (mehr oder weniger Konturen), **Glättung** (weniger Hautunreinheiten/Rauschen), **Kontrast**, **Helligkeit**, **ovale Maske**. Mit **„Foto als Vorlage einblenden“** liegt das Foto blass unter den Linien zum Vergleichen.

Für ein gutes Ergebnis: gleichmäßiges, helles Licht von vorne, ruhiger heller Hintergrund, Gesicht füllt das Bild. Harte Schatten erzeugen zusätzliche Konturen.

## KI mit Kamera (Reiter *KI*)

Die KI-Funktionen rechnen auf der Grafikkarte (NVIDIA mit CUDA, z. B. RTX 4070 Ti). Dafür **`start-ki.bat`** statt `start.bat` starten.
Beim ersten Start richtet das Skript eine eigene Python-Umgebung in `ki/.venv` ein (PyTorch mit CUDA usw., ca. 3–4 GB). Danach öffnet sich der Browser automatisch.
Die KI-Modelle werden beim ersten Gebrauch nach `ki/models` geladen: die Linien-KI mit etwa 17 MB, die Bild-KI mit etwa 2,5 GB, CLIP je nach Stufe mit 0,6–1,7 GB.

**Kamera**: Im Reiter *KI* unter *Kamera* einschalten. Die App fordert 4K mit 30 fps an. Das Kamerafenster schwebt über der Zeichenfläche; es lässt sich verschieben, in der Größe ändern und mit ⤢ vergrößern.

| Modus | Kamera | Was passiert |
|---|---|---|
| **Scannen (2D)** | senkrecht von oben | Die App erkennt das Blatt, entzerrt die Perspektive und wandelt Striche in **Mittellinien** um, sodass jede Linie genau einmal gezeichnet wird. Weitere Methoden: Umriss eines flachen Objekts, KI-Linienzeichnung, Kanten. Die Blatt-Ecken lassen sich im Kamerafenster nachziehen. |
| **Modell zeichnen** | seitlich | Eine KI (*Informative Drawings*, Chan et al. 2022) macht aus dem Foto eine Linienzeichnung wie von Hand, *realistisch* oder *grob*. Optional stellt sie das Objekt frei (GrabCut) und zeichnet den Umriss zusätzlich. Ein Bereich lässt sich im Kamerafenster wählen. |
| **Text → Zeichnung: Bild-KI** (empfohlen) | – | Stable Diffusion Turbo malt aus dem Text 4 Linienzeichnungs-Entwürfe in unter 1 s. Stile: Linienzeichnung, Doodle, Comic/Malbuch, Skizze. Ein Klick auf einen Entwurf wandelt ihn in Mittellinien für den Plotter um. Das Modell (`stabilityai/sd-turbo`, ca. 2,5 GB) wird beim ersten Mal geladen; Lizenzbedingungen stehen auf der Modellseite bei Hugging Face. |
| **Text → Zeichnung: CLIPDraw** (experimentell) | – (optional als Vorlage) | Bézier-Striche werden hunderte Male verschoben, bis CLIP den Text im Bild erkennt. Das Ergebnis ist bewusst abstrakt und kritzelig. Der Rasterizer ist eigener differenzierbarer PyTorch-Code, schwarz auf weiß mit fester Strichbreite. Mehr Striche (40+) und größere Modelle (bis ViT-L/14) helfen. |
| **Zuschauen & korrigieren** | von oben auf die Karte | Siehe unten |

### Zuschauen & korrigieren

1. **Kalibrieren**: Entweder *Karte erkennen* oder *Ecken setzen* und die vier orangen Punkte auf die Ecken des Arbeitsbereichs ziehen. Die dicke orange Kante ist die Start-Seite mit dem Nullpunkt; liegt sie falsch, *180° drehen*. Mit *Zeichnung einblenden* liegt die geplante Zeichnung (türkis) im Kamerabild und zeigt, ob alles passt.
2. **Prüfen**: *Jetzt prüfen* fotografiert die Karte, entzerrt das Foto und vergleicht es mit den Linien, die bereits gezeichnet sein sollten. Das Ergebnis zeigt den Anteil gezeichneter Linien und ein Prüfbild (grün = da, rot = fehlt, grau = verdeckt). Fehlende Stücke erscheinen auch rot auf der Karte. *Nachzeichnen* plottet nur diese Stücke.
3. **Automatisch beim Plotten**: Alle *N %* hält der Plot kurz an, wenn der Stift oben ist. Der Stift fährt zum Parken aus dem Bild, die Kamera prüft, fehlende Stücke werden sofort nachgezeichnet, dann geht es weiter. Am Ende folgt eine Abschlussprüfung mit höchstens zwei Korrekturdurchgängen.
4. **Schrittverlust**: Liegen die neuesten Linien gegenüber den älteren verschoben, erkennt die App den Versatz und gleicht ihn für alle weiteren Linien aus. Bei mehr als 6 mm pausiert der Auftrag. Ein gleichmäßiger Versatz der ganzen Zeichnung gilt dagegen als Kalibrierfehler und führt die Kalibrierung automatisch nach.

Sicherheitsregel: Findet die Kamera weniger als die Hälfte der sichtbaren Linien, ist eher Licht, Kalibrierung oder der Stift das Problem. Dann pausiert der Auftrag, und es wird **nichts** blind nachgezeichnet.

Tipps: gleichmäßiges Licht ohne harte Schatten, Kamera möglichst senkrecht, Autofokus an, dunkler Stift auf hellem Papier.

Der KI-Server kann auch auf einem anderen PC laufen: dort `start-ki.bat --host 0.0.0.0` starten und im Reiter *KI → KI-Server* die Adresse eintragen.

| Datei | Inhalt |
|---|---|
| `ki/server.py` | FastAPI-Server: liefert die Web-App aus, `/api/status`, `/api/detect`, `/api/vectorize`, `/api/txt2img`, `/api/clipdraw`, `/api/task/<id>`, `/api/check` |
| `ki/vision.py` | Papiererkennung, Entzerrung, Linienkarten, Skelett → Polylinien, Soll/Ist-Vergleich mit Versatzschätzung |
| `ki/lineart.py` | Linien-KI (Gewichte aus `lllyasviel/Annotators`) |
| `ki/clipdraw.py` | CLIPDraw mit eigenem differenzierbarem Rasterizer |
| `ki/txt2img.py` | Bild-KI (Stable Diffusion Turbo) mit Stil-Vorlagen für Linienzeichnungen |
| `js/camera.js` | Kamera, Kamerafenster, ziehbare Vierecke, Homographie |
| `js/ki.js` | Reiter *KI*, Prüfpunkte im Plot-Auftrag |

## Tastenkürzel

| Taste | Funktion |
|---|---|
| Strg+Z / Strg+Y | Rückgängig / Wiederholen |
| Entf | Objekt löschen |
| Pfeiltasten | Objekt um 1 mm verschieben (mit Shift 10 mm) |
| Strg+D | Duplizieren |
| Strg+S | Projekt speichern |
| F | Ansicht einpassen |
| Leertaste + Ziehen, rechte Maustaste | Ansicht verschieben |
| Mausrad | Zoomen |

## Einstellungen (Reiter *Maschine*)

- **Arbeitsbereich**: Standard 1600 × 1000 Schritte, wie in der plotlet-Anleitung angegeben.
- **Schritte pro mm**: Kalibrier-Muster plotten, nachmessen und den Wert anpassen. Dann stimmen alle mm-Angaben.
- **Stiftwinkel**: Standard 90° oben und 26° unten (passend zu `firmware/plotter_nano`). Kleinerer Winkel unten = fester andrücken.
- **Y-Faktor 0,66** beim GT2-Riemen-Umbau.
- **X/Y umkehren**, falls ein Motor andersherum verdrahtet ist.
- **Zeit pro Schritt**: Wert für die Zeitschätzung. Die Firmware braucht etwa 4 × 4 ms pro Schritt.

## Protokoll

Die Software sendet `l<dx>,<dy>` (relative Bewegung in Schritten) und `Z<winkel>` (Servo) und wartet nach jedem Befehl auf `OK`.
Bluetooth nutzt den Service `5817e2d6-…` und die Characteristic `5ed7832a-…` der ESP32-Firmware. Beide Werte lassen sich in den Einstellungen ändern.

## Lizenz

Die Hershey-Fontdaten (`js/hershey.js`) stammen aus plotlet von Lingdong Huang (MIT-Lizenz).
