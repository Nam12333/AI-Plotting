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

### Eine-Linie-Porträt und Selfie-Modus

Ein Porträt aus **einer einzigen Linie**, bei dem der Stift nie abhebt. Ablauf auf der GPU, etwa 1 s pro Variante:

1. Gesicht finden (YuNet), Kopf und Schultern ausschneiden, Hintergrund per Personen-Segmentierung (DeepLabV3) entfernen
2. **Gesichts-Segmentierung (SegFormer):** 19 Zonen wie Augen, Brauen, Lippen, Nase, Haut, Haare, Brille und Kleidung
3. **Konturen als ganze Striche:** Gesichtsform, Augen, Brauen, Lippen, Frisur und Silhouette aus den Zonen; Nase, Lachfalten und Haarsträhnen aus der KI-Linienkarte
4. **Schattierung** nur, wo sie hingehört (Augen voll, Haut nur in Schatten, Kleidung gar nicht): gewichtetes Stippling (Voronoi-Relaxation auf der GPU), zu kurzen Strichen verbunden
5. **Eine Linie:** Alle Striche werden mit möglichst kurzen Verbindungen aneinandergereiht. Geschlossene Konturen werden an der nächstgelegenen Stelle betreten; anschließend folgt 2-opt auf der Reihenfolge.

Stil *Punkte-Labyrinth* ist das klassische Verfahren (TSP-Art: Punkte nach Helligkeit, eine Rundreise durch alle).

Unter **KI → KI-Porträt → Stil** lässt sich auch **Porträt mit Stiftheben** wählen. Dabei zeichnet der Plotter Konturen und Schraffuren einzeln und hebt den Stift zwischen den Strichen. Die Auswahl gilt für Foto-Dateien, Kamera und Selfie-Modus. Der Modus verwendet die vorhandenen Porträtmodelle.

**Verbesserungsschleife (optional, Standard aus):** Mit dem Haken *Verbesserungsschleife* prüft die KI ihren eigenen Stiftheben-Entwurf und bessert ihn nach (`ki/refine.py`). Sie rastert die Zeichnung in echter Stiftbreite und vergleicht sie mit dem Foto: Tonwert auf zwei Unschärfe-Stufen, Strafe für zu dunkle Flächen und für Striche, die auf Stiftbreite verschmelzen. Augen und Mund zählen dabei am stärksten. Dann verschiebt, glättet, kürzt, verlängert oder entfernt sie einzelne Striche und ergänzt Schraffur. Behalten wird die beste Variante innerhalb der Plotzeit, danach wird die Strichreihenfolge neu optimiert. Augen, Mund und Brauen bleiben unverändert, im Gesicht wird nur leicht verschoben, neue Striche kommen nur in Haare und an den Hals. Die Plotzeit wird wie in der App geschätzt (`ki/plotplan.py`, ein Test vergleicht beide). Läuft auf der CPU, ohne zusätzliche Pakete.

| Parameter (`/api/oneline`, `oneline.make`) | Bedeutung | Standard |
|---|---|---|
| `refine` | Schleife einschalten (nur `style="penlift"`) | `false` |
| `refine_seconds` | Rechenzeit je Variante | 15 s |
| `refine_iters` | höchstens so viele Versuche | 3000 |
| `max_plot_min` | Plotzeit-Limit für das Porträt in Minuten (ein Gruß auf der Karte kommt dazu) | leer = nicht länger als der Entwurf |
| `plotter` | Einstellungen der App für die Zeitschätzung (Schritte/mm, ms/Schritt, Servozeit …, `box`) | Standardwerte der App |

Vergleich A (eine Linie) / B (Stiftheben) / C (B + Schleife) mit Messwerten und Bildern: [`vergleich/ERGEBNISSE.md`](vergleich/ERGEBNISSE.md), neu erzeugen mit `ki\.venv\Scripts\python vergleich\vergleich.py`. Tests: `ki\.venv\Scripts\python -m unittest discover -s ki/tests`. Ein separates Experiment mit CLIPasso (nur zum Vergleich, nicht Teil der App): [`experimente/CLIPASSO.md`](experimente/CLIPASSO.md).

**Selfie-Modus** (Knopf „🙂 Selfie-Modus“ oben oder im Reiter *KI*): eine Vollbild-Ansicht für den Messestand.
Die Person stellt sich vor die Kamera, beim Lächeln startet ein Countdown (oder *Foto jetzt* bzw. Leertaste). Die KI berechnet 3 Varianten mit der echten Plotzeit, die Person wählt eine, und der Plotter zeichnet sie mit Live-Fortschritt. Dazu kommt optional ein Gruß wie „KI-CON 2027“ auf der Karte. Statt direkt zu zeichnen, öffnet *🖼 Im Editor ansehen* die fertige Karte im Haupteditor; dort lässt sie sich prüfen, bearbeiten und über *Start* zeichnen. Esc beendet den Modus.

### Messe-Betrieb: KI zu Hause, Laptop am Stand, Upload-Website in der Cloud

| Gerät | Aufgabe | Start |
|---|---|---|
| **PC zu Hause** (Grafikkarte) | rechnet die KI | `start-ki-fern.bat` – zeigt den Zugangsschlüssel an (steht auch in `ki\zugang.txt`) |
| **Laptop am Stand** | Selfie-Modus, Webcam, Plotter per USB, **Reserve-KI** | `start-ki.bat` (richtet beim ersten Mal eine CPU-KI ein; `start.bat` reicht, wenn keine Reserve gewünscht ist) |
| **Google Cloud** | Upload-Website für Besucher-Handys | einmalig `cloud\deploy.ps1` |

**Verbindung Laptop → PC zu Hause:** [Tailscale](https://tailscale.com) auf beiden Geräten installieren und mit demselben Konto anmelden. Das ist ein privates, verschlüsseltes Netz nur für deine Geräte, ohne Portfreigabe am Router. Im Laptop unter *KI → KI-Server* eintragen:
- *Adresse:* `http://<PC-Name>:8000` (Name aus der Tailscale-App, z. B. `http://gaming-pc:8000`)
- *Zugangsschlüssel:* der Schlüssel aus dem Fenster von `start-ki-fern.bat`

Die Seite auf dem Laptop muss über `start.bat` (also `localhost`) laufen: Nur dann erlaubt der Browser USB (Web Serial) und die Kamera.

**Upload-Website:** `powershell -ExecutionPolicy Bypass -File cloud\deploy.ps1 -Project <Google-Cloud-Projekt>`. Das Skript gibt die Website-Adresse und den Betreiber-Schlüssel aus. Beides im Laptop unter *KI → Handy-Uploads* eintragen. Danach erscheint im Selfie-Modus rechts ein QR-Code zur Website, darunter die eingegangenen Fotos. Ein Antippen zeichnet das Porträt; das Handy des Besuchers zeigt dabei „Wird gezeichnet“ und dann „Fertig – am Stand abholen“.

**Datenschutz:** Besucher stimmen vor dem Upload zu. Fotos werden neu kodiert (ohne Ortsdaten), nach dem Plotten gelöscht, spätestens nach 24 Stunden (Dienst und Bucket-Regel). Der Eingang ist nur mit Betreiber-Schlüssel abrufbar, und Besucher können ihr Foto selbst zurückziehen.

**Notfall-Modus:** Antwortet der PC zu Hause nicht, z. B. wegen Internet am Stand oder Tailscale, rechnet automatisch die KI des Laptops weiter. Ohne Grafikkarte dauert das etwa 7–15 s pro Porträt; die Statusanzeige zeigt dann „⚠ Notfall-Modus“. Sobald der PC wieder erreichbar ist, wechselt die App zurück. Abschaltbar unter *KI → KI-Server → Reserve*.

### Am Messetag

1. PC zu Hause: `start-ki-fern.bat` läuft, Tailscale an.
2. Laptop: `start-ki.bat`, Kamera einschalten, Plotter per USB verbinden, Karte einlegen, Stift an den Startpunkt.
3. Im Reiter *KI* auf **✅ Systemcheck** klicken. Er prüft Browser, KI-Server, Reserve-KI, Kamera (auch auf schwarzes Bild), Plotter, Website und Kalibrierung und rechnet ein Probe-Porträt. Jedes Problem kommt mit einem Hinweis, was zu tun ist.
4. **📺 Beamer-Ansicht** öffnen, das Fenster auf den Beamer ziehen und F11 drücken. Es zeigt das Live-Kamerabild mit leuchtender Einblendung der noch kommenden Linien (mit Kalibrierung) oder eine animierte Karte, dazu Fortschritt, Nummer des Besuchers und QR-Code. Taste V wechselt die Ansicht.
5. **🙂 Selfie-Modus** starten.

### Digitale Kopie und Bewertung

- Wer ein Foto über die Website geschickt hat, sieht nach dem Plotten auf dem Handy die **digitale Kopie** (nur Linien, als Bild speicherbar) und kann 1–5 Sterne geben.
- Wer direkt am Stand fotografiert wurde, scannt auf dem Fertig-Bildschirm einen **QR-Code** zur digitalen Kopie. Bewerten kann man direkt am Bildschirm.
- *KI → Handy-Uploads → ⭐ Bewertungen herunterladen* liefert eine CSV-Datei für die Auswertung. Bewertungen sind anonym und bleiben erhalten; Fotos und Zeichnungen werden nach spätestens 24 Stunden gelöscht.

### Mensch + KI zeichnen

Ein Besucher kritzelt ein paar Striche auf die Karte im Plotter. Im Reiter *KI → Mensch + KI zeichnen* wählt man eine Idee (Katze, Monster, Rakete … oder eigener Text) und klickt **Karte ansehen & ergänzen**. Die Kamera sieht die Karte von oben (Kalibrierung aus „Zuschauen & korrigieren“), Stable Diffusion entwickelt die Skizze weiter, und es werden nur die *neuen* Linien berechnet. Vier Varianten stehen zur Wahl, von dezent (Schnurrhaare) bis wild (ganze Figur drumherum). Der Plotter zeichnet die gewählte Ergänzung passgenau auf dieselbe Karte.

### Auswertung

`docs/auswertung/AUSWERTUNG.md` enthält die Messung der Wiedererkennbarkeit: 48 KI-generierte Testgesichter, Gesichtserkennungsnetz SFace, Ablationsstudie mit 95-%-Konfidenzintervallen, Linienlänge, Plotzeit und Sprünge. Reproduzieren: `ki\.venv\Scripts\python docsuswertung\evaluate.py`.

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
| `ki/server.py` | FastAPI-Server: liefert die Web-App aus, `/api/status`, `/api/detect`, `/api/vectorize`, `/api/txt2img`, `/api/oneline`, `/api/face`, `/api/clipdraw`, `/api/task/<id>`, `/api/check` |
| `ki/vision.py` | Papiererkennung, Entzerrung, Linienkarten, Skelett → Polylinien, Soll/Ist-Vergleich mit Versatzschätzung |
| `ki/lineart.py` | Linien-KI (Gewichte aus `lllyasviel/Annotators`) |
| `ki/clipdraw.py` | CLIPDraw mit eigenem differenzierbarem Rasterizer |
| `ki/txt2img.py` | Bild-KI (Stable Diffusion Turbo) mit Stil-Vorlagen für Linienzeichnungen |
| `ki/oneline.py` | Eine-Linie-Porträt: Gesicht, Segmentierung, Stippling (GPU), TSP |
| `js/kiosk.js` | Selfie-Modus, Porträt-Karte, Eingang der Handy-Uploads, digitale Kopie, Bewertung |
| `js/check.js` | Systemcheck für die Generalprobe |
| `js/bridge.js`, `beamer.html` | Beamer-Ansicht (Live-Kamera mit AR-Einblendung), Verbindung per BroadcastChannel |
| `js/duet.js`, `ki/duet.py` | Mensch + KI zeichnen gemeinsam (Stable Diffusion Bild-zu-Bild, nur neue Linien) |
| `docs/auswertung/` | Auswertungsskript, Ergebnisse, Diagramme |
| `cloud/` | Upload-Website (FastAPI auf Cloud Run, Google Cloud Storage), `deploy.ps1` |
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
