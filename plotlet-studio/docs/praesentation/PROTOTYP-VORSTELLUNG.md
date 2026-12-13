# Prototyp-Vorstellung: Plotlet Studio – KI-Porträts für einen Stiftplotter

**Vorstellung im Praktikum:** spätestens 22.12.2026, in Präsenz
**Stand dieses Dokuments:** 13.12.2026
**Autor:** Bao Nam Nguyen (Einzelprojekt)  
**Modul:** AI D5.1.2: Advances in Intelligent Systems, Prof. Dennis Müller  
**Studiengang:** Data Science, AI and Infrastructures (DAISY), Hochschule Düsseldorf

Dieses Dokument ist die Grundlage für die interaktive Vorstellung im Praktikum und die Vorbereitung auf die KI-CON 2027.
**Teil A** (Abschnitte 0–9) beantwortet die fünf Leitfragen der Prototyp-Vorstellung (was funktioniert, Entscheidungen,
Alternativen, Probleme, nächste Schritte) mit Demo-Ablauf, Spickzettel und Diskussionsfragen. **Teil B** (Abschnitte
11–19) geht die acht Bewertungskriterien des Moduls einzeln durch: Methodenwahl, Kontext, Verständnis der
Implementierung, Mini-Paper, Poster, interaktive Präsentation, Fachgespräch und Projekt-Repository.

---

# Teil A: Prototyp-Vorstellung

## 0. Die Idee in drei Sätzen

Besucherinnen und Besucher der KI-CON machen am Stand ein Selfie. Eine KI-Pipeline wandelt das Foto in wenige,
plotterfreundliche Linien um, und ein selbstgebauter Stiftplotter zeichnet daraus live eine Postkarte zum Mitnehmen.
Die Kernfrage dahinter: **Wie bringt man ein Pixelbild so auf eine Handvoll Stiftstriche, dass die Person
wiedererkennbar bleibt, obwohl der Stift nur Linien mit fester Breite zeichnen kann und jede Minute Plotzeit zählt?**

---

## 1. Ablauf der Vorstellung (Vorschlag, ca. 15 min + Diskussion)

| Zeit | Inhalt | Material |
|---|---|---|
| 0:00 | Problem und Idee (Folie oder Poster-Entwurf) | Poster-Entwurf `docs/poster/poster.pdf` |
| 2:00 | **Live-Demo 1:** Selfie-Modus, Foto → 3 Varianten → Plotter zeichnet | Laptop, Webcam, Plotter, Postkarten |
| 6:00 | Während der Plotter läuft: Pipeline erklären (Abschnitt 3) | Beamer-Ansicht oder Poster |
| 9:00 | **Live-Demo 2:** „Porträt + CLIPasso-Verfeinerung“ mit Live-Skizze und Zielgrößen-Kurve | KI-PC mit Grafikkarte |
| 11:00 | Ergebnisse, Grenzen, nächste Schritte (Abschnitte 5–7) | dieses Dokument / Poster |
| 15:00 | Diskussion (Fragen in Abschnitt 9) | – |

**Plan B, falls Hardware streikt:** In der App unter *Verbinden* den **Simulator** wählen. Er zeigt den Plot mit
echter Zeitschätzung. Fertige Beispielergebnisse liegen in `vergleich/` und `experimente/`.

### Checkliste vor der Vorstellung
- [ ] `start-ki.bat` auf dem Laptop, im Reiter *KI* den **✅ Systemcheck** ausführen
- [ ] Plotter per USB verbinden, Karte einlegen, Stift an den Startpunkt (oben Mitte)
- [ ] **Servo bzw. Motoren nicht allein über USB versorgen** (siehe Abschnitt 6.1, USB-Abbruch)
- [ ] Kalibrier-Quadrat einmal plotten (Schrittverluste?)
- [ ] Ersatzstift und ein Stapel Postkarten
- [ ] Bei Demo 2: KI-PC mit Grafikkarte erreichbar (Tailscale), sonst nur Demo 1

---

## 2. Was funktioniert bereits?

### 2.1 Überblick

| Bereich | Stand | Was genau |
|---|---|---|
| **Hardware** | ✅ läuft | Nachbau des Open-Source-Plotters *plotlet*: Arduino Nano, 3 Schrittmotoren 28BYJ-48 mit ULN2003, Servo SG90 zum Stiftheben, 3D-Druckteile. Zeichenfläche ca. 152 × 95 mm (Postkarte). |
| **Firmware & Protokoll** | ✅ läuft | Original-Firmware unverändert. Textbefehle `l<dx>,<dy>` (Bewegung) und `Z<winkel>` (Stift), Quittung `OK`. |
| **Web-App** | ✅ läuft | Im Browser, ohne Installation: Import (SVG, Fotos, Text in Hershey-Schrift, Muster), Gestalten, Pfadoptimierung, Plotten über USB (Web Serial) oder Bluetooth, Simulator. Pause, Stopp und **Fortsetzen ab Befehl N**. |
| **KI-Porträt** | ✅ läuft | Foto → Gesicht finden → Hintergrund entfernen → Gesichtszonen → Konturen + Schraffur → Strichreihenfolge. Etwa 1 s pro Variante auf der Grafikkarte, 7–15 s auf dem Laptop-Prozessor (Notfall-Modus). |
| **Porträt-Stile** | ✅ läuft | *Eine Linie* (Stift hebt nie ab), *Porträt mit Stiftheben*, *Punkte-Labyrinth* (klassische TSP-Art). |
| **Verbesserungsschleife** | ✅ läuft, optional | Die KI prüft ihren eigenen Stiftheben-Entwurf in echter Stiftbreite und bessert ihn innerhalb eines Plotzeit-Limits nach (ca. 15 s auf der CPU). |
| **CLIPasso-Skizze** | 🧪 experimentell | Nachbau von CLIPasso ohne Original-Code. Zwei Stile: *Freie Skizze* und *Porträt + CLIPasso-Verfeinerung*. Braucht eine NVIDIA-Grafikkarte, etwa 1–2 min, Live-Anzeige der Skizze und der Zielgröße. |
| **Selfie-Modus** | ✅ läuft | Vollbild für den Messestand: Auslösen beim Lächeln, 3 Varianten mit echter Plotzeit, Live-Fortschritt, Gruß auf der Karte, digitale Kopie per QR-Code, 1–5-Sterne-Bewertung. |
| **Messe-Infrastruktur** | ✅ läuft | KI-PC zu Hause, Laptop am Stand (verbunden über Tailscale), automatische **Reserve-KI** auf dem Laptop, Upload-Website für Besucher-Handys (Google Cloud Run, Fotos nach spätestens 24 h gelöscht), Systemcheck. |
| **Kamera-Überwachung** | ✅ läuft | Kamera von oben vergleicht Soll und Ist, zeichnet fehlende Linien nach und erkennt Schrittverluste. |
| **Beamer-Ansicht** | ✅ läuft | Live-Kamerabild mit leuchtender Einblendung der noch kommenden Linien. |
| **Mensch + KI zeichnen** | 🧪 experimentell | Besucher kritzelt, Stable Diffusion ergänzt, der Plotter zeichnet nur die neuen Linien passgenau dazu. |
| **Auswertung** | ✅ vorhanden | Wiedererkennbarkeit mit Gesichtserkennung (48 KI-generierte Testgesichter, Ablationsstudie mit 95-%-Konfidenzintervallen), Vergleich der Porträt-Stile, CLIPasso-Experiment. 34 automatische Tests. |

### 2.2 Kennzahlen, die man in der Vorstellung nennen kann

| Messung | Ergebnis | Quelle |
|---|---|---|
| Wiedererkennbarkeit (Top-1 unter 48 Gesichtern, Zufall 2 %) | Punkte-Labyrinth **6 %** → mit Gesichtszonen 25 % → mit Flow-Schraffur **42 %** | `docs/auswertung/AUSWERTUNG.md` |
| Sichtbare Verbindungslinien („Sprünge“) pro Porträt | **21 → 5** (−76 %) durch Führen der Sprünge über vorhandene Linien | ebd. |
| Eine Linie vs. Stiftheben (7 Bilder) | Plotzeit 3,2 vs. 4,0 min, Hebungen 1 vs. 96, SFace-Ähnlichkeit 0,216 vs. 0,249 | `vergleich/ERGEBNISSE.md` |
| Verbesserungsschleife | Überlappung −16 %, Plotzeit −7 %, Ähnlichkeit unverändert (0,249 → 0,257, nicht belastbar) | ebd. |
| Porträt + CLIPasso-Verfeinerung | SFace **0,259 → 0,337** (+30 %, 6 von 7 Bildern besser), dafür doppelte Überlappung und +22 % Plotzeit | `experimente/CLIPASSO.md` |
| CLIPasso wie im Paper | SFace 0,154, also schlechter wiedererkennbar als unser Verfahren | ebd. |
| Rechenzeit Porträt | ~1 s je Variante (GPU), ~7 s für 3 Varianten (Laptop-CPU) | README, Auswertung |
| Rechenzeit CLIPasso | ~1–2 min (RTX 4070 Ti), auf der CPU 2–2,5 Stunden | Messung 01.12.2026 |

> **SFace** ist ein Gesichtserkennungsnetz. Wir vergleichen den Merkmalsvektor der Zeichnung mit dem des Fotos
> (Kosinus-Ähnlichkeit). Größer heißt „ähnlicher“. Die Absolutwerte sind niedrig, weil das Netz auf Fotos und nicht
> auf Strichzeichnungen trainiert ist. Aussagekräftig sind nur Vergleiche untereinander.

---

## 3. Wie der Ansatz funktioniert (zum Erklären während des Plots)

```
Selfie ──► 1 Gesicht finden (YuNet) ──► 2 Kopf & Schultern ausschneiden, Hintergrund weg (DeepLabV3)
       ──► 3 Gesichtszonen: Augen, Brauen, Mund, Haut, Haare … (SegFormer, 19 Zonen)
       ──► 4 Konturen als ganze Striche + KI-Linienkarte für Nase, Falten, Strähnen (Informative Drawings)
       ──► 5 Schraffur entlang der Bildstruktur (Flow Field, Abstand passend zur echten Stiftbreite)
       ──► 6 Strichreihenfolge optimieren (Nächster Nachbar + 2-opt), Plotzeit schätzen
       ──► optional: Verbesserungsschleife (CPU)  oder  CLIPasso-Verfeinerung (GPU)
       ──► Befehle l<dx>,<dy> / Z<winkel> ──► Plotter
```

**Warum nicht einfach ein Bildgenerator?** Ein generatives Modell liefert Pixel. Für den Plotter brauchen wir
Linien mit fester Breite, wenige Hebungen und eine kontrollierbare Plotzeit. Deshalb bauen wir die Zeichnung aus
erkannten Strukturen (Zonen, Konturen, Tonwerte) Strich für Strich auf. KI-Modelle setzen wir dort ein, wo sie etwas
**erkennen** (Gesicht, Zonen, Linien), nicht zum freien Erfinden.

---

## 4. Welche technischen Entscheidungen wurden getroffen und warum?

| # | Entscheidung | Begründung |
|---|---|---|
| 1 | **Web-App im Browser statt installiertes Programm** (Web Serial / Web Bluetooth) | Läuft auf jedem Laptop mit Chrome oder Edge ohne Installation. Gleicher Code für Bedienung, Simulator, Selfie-Modus und Beamer-Ansicht. |
| 2 | **Original-Firmware unverändert lassen** | Kompatibel mit dem Open-Source-Projekt. Alle Verbesserungen (Optimierung, Fortsetzen, Zeitschätzung) liegen in der App und lassen sich ohne Flashen testen. |
| 3 | **Immer nur ein Befehl unterwegs, Quittung `OK`, Fortsetzen ab Befehl N** | Der Nano hat kaum Puffer. So geht kein Befehl verloren, und nach einem Abbruch kann der Plot an derselben Stelle weiterlaufen (hat sich beim USB-Abbruch am 01.12. bewährt). |
| 4 | **KI auf einem eigenen Python-Server (FastAPI), getrennt von der App** | Die Modelle brauchen PyTorch und eine Grafikkarte. Die App bleibt schlank und funktioniert ohne KI weiter. |
| 5 | **GPU-PC zu Hause + Laptop am Stand + Reserve-KI** | Eine starke Grafikkarte passt nicht an den Stand. Tailscale verbindet ohne Portfreigabe. Fällt die Verbindung aus, rechnet der Laptop auf der CPU weiter (7–15 s statt 1 s). |
| 6 | **Porträt aus erkannten Strukturen statt aus einem End-to-End-Generator** | Kontrolle über Strichzahl, Stiftbreite und Plotzeit. Messbar: Jeder Baustein erhöht die Wiedererkennbarkeit signifikant (Ablationsstudie). |
| 7 | **Porträt mit Stiftheben zusätzlich zur Eine-Linie-Variante** | Eine Linie braucht sichtbare Verbindungsstriche quer durchs Gesicht. Mit Stiftheben bleibt das Gesicht sauberer, kostet aber Hebungen (je ~0,4 s). |
| 8 | **Plotzeit in Python exakt wie in der App schätzen** | Die KI kann so ein Zeitlimit einhalten. Ein automatischer Test vergleicht die Python-Fassung mit dem JavaScript der App. Im Browser geprüft: 1,821 min = 1,821 min. |
| 9 | **Verbesserungsschleife als ableitungsfreie Suche** (Simulated Annealing), nicht als differenzierbarer Rasterer | Entfernen und Kürzen von Strichen, Hebungen und Plotzeit sind sprunghafte Größen. Bewertet wird nur der geänderte Bildausschnitt: 130–220 Versuche pro Sekunde auf der CPU, keine neuen Pakete. |
| 10 | **CLIPasso selbst nachgebaut**, ohne Original-Code und ohne diffvg | Das Original steht unter CC BY-NC-SA (nur nichtkommerziell), und diffvg lässt sich unter Windows kaum kompilieren. Der eigene Rasterer ist reines PyTorch. |
| 11 | **Wiedererkennbarkeit mit einem unabhängigen Gesichtserkennungsnetz messen** (SFace), auf KI-generierten Testgesichtern | Objektiver als „sieht gut aus“. Keine echten Personen nötig (Datenschutz). Das Netz wird von keinem Verfahren optimiert, also kein Selbstbetrug. |
| 12 | **Datenschutz von Anfang an**: Zustimmung, Fotos neu kodiert, nach spätestens 24 h gelöscht, Rückzug möglich | Am Stand werden Gesichter fotografiert. Bewertungen bleiben anonym. |

---

## 5. Welche Alternativen wurden betrachtet?

| Alternative | Was sie leisten würde | Warum (noch) nicht / Status |
|---|---|---|
| **Bild-KI direkt** (Stable Diffusion: „line drawing of …“) | schöne Linienbilder | Pixel statt Striche, schlecht kontrollierbare Linienzahl, Person verändert sich. Wird für *Text → Zeichnung* und *Mensch + KI* genutzt, nicht fürs Porträt. |
| **Eine durchgehende Linie (TSP-Art)** | Stift hebt nie ab | Umgesetzt (Variante A). Wiedererkennbar, aber Verbindungsstriche quer durchs Bild. Mit Stiftheben ist das Gesicht sauberer. |
| **Differenzierbarer Weich-Rasterer** (DiffVG-Ansatz) für die Verbesserungsschleife | Gradienten für jede Strichänderung | Entfernen/Kürzen und Plotzeit sind nicht differenzierbar, auf der CPU zu langsam. Ableitungsfreie Suche gewählt. |
| **CLIPasso** (Vinker et al. 2022) | ausdrucksstarke Skizzen mit wenigen Strichen | Nachgebaut und gemessen. Wie im Paper: schlechter wiedererkennbar (0,154 statt 0,259). Gestartet aus unserem Entwurf: deutlich besser (0,337). Braucht GPU. |
| **APDrawingGAN / APDrawingGAN++** | künstlerische Porträt-Linienzeichnungen | Nur eingeschätzt: Code für Python 2.7 und MATLAB-Ausrichtung, Gewichte ohne angegebene Lizenz, trainiert auf nur 70–140 Zeichnungen. Liefert Pixel, die erst vektorisiert werden müssten. |
| **KI in der Cloud** | keine eigene GPU nötig | Kosten, Datenschutz (Gesichter in fremder Cloud), Abhängigkeit vom Messe-WLAN. Stattdessen eigener PC + Reserve auf dem Laptop. |
| **Natives Programm statt Browser** | direkter Hardware-Zugriff | Installation an jedem Rechner, kein Simulator im Browser. Web Serial reicht. |
| **Echte Fotos für die Auswertung** | realistischere Testbasis | Datenschutz. KI-generierte Gesichter sind reproduzierbar und frei. Echte Rückmeldungen holen wir uns über die Sterne-Bewertung auf der KI-CON. |

---

## 6. Welche Probleme oder Grenzen sind aufgetreten?

### 6.1 Hardware
- **USB-Verbindung bricht mitten im Plot ab** (beobachtet am 01.12.: „The device has been lost“). Wahrscheinliche
  Ursache: Spannungseinbruch, wenn Servo und Motoren am USB-Strom hängen. Der Nano startet neu. Die App fängt das ab
  (Fortsetzen ab Befehl N), die Ursache ist aber noch nicht behoben. → **Servo/Motoren getrennt versorgen**, kurzes
  Kabel, Anschluss direkt am Mainboard.
- **Schrittverluste** bei zu hohem Tempo verzerren die Zeichnung. Die Kamera-Überwachung erkennt und korrigiert
  Versatz, besser ist es aber, ihn zu vermeiden.
- **Plotzeit:** 3–5 min pro Postkarte. Am Stand schaffen wir damit nur etwa 10–15 Personen pro Stunde.

### 6.2 KI und Bildqualität
- **Licht und Bildausschnitt:** harte Schatten erzeugen falsche Konturen. Bei Nahaufnahmen füllt das Porträt nur
  einen kleinen Teil der Karte, weil der Zuschnitt die dreifache Gesichtshöhe nimmt (noch nicht behoben).
- **Die Verbesserungsschleife bringt wenig:** Sie räumt auf (weniger verschmolzene Striche, kürzere Plotzeit), macht
  das Porträt aber nicht messbar ähnlicher.
- **Lektion „Kennzahl ≠ Ziel“:** Frühe Fassungen der Schleife haben ihre eigene Bewertung stark „verbessert“ (bis zu
  −64 % Fehler) und dabei Gesichter verfälscht. Bei der Astronautin wurde die eigene Bewertung um rund 20 % besser,
  die unabhängige Gesichtserkennung fiel aber von 0,30 auf 0,07. Erst Schutzregeln (Augen, Mund, Brauen unverändert,
  keine neuen Striche im Gesicht) haben das behoben.
- **CLIPasso:** gute Ähnlichkeit nur mit Start aus unserem Entwurf. Doppelte Überlappung (Tinte verläuft), längere
  Plotzeit, und ohne Grafikkarte nicht nutzbar.

### 6.3 Messung
- Testgesichter sind **KI-generiert**, die Stichproben klein (48 bzw. 7 Bilder). SFace ist auf Fotos trainiert, nicht
  auf Zeichnungen.
- Kleine Unterschiede (±0,01–0,03 SFace) bei 7 Bildern liegen im Rauschen.
- Die CLIPasso-Zahlen stammen aus der Fassung vor dem schnellen Rasterer. Sie werden vor der finalen Abgabe neu gemessen.

---

## 7. Welche nächsten Schritte sind geplant?

| Priorität | Schritt | Bis |
|---|---|---|
| 1 | Stromversorgung von Servo/Motoren trennen, Dauertest mit 10 Plots am Stück | vor 22.12. |
| 2 | Poster-Entwurf im Praktikum vorstellen, Rückmeldungen einarbeiten | 22.12. |
| 3 | CLIPasso-Verfeinerung mit der finalen Fassung neu messen, PR #2 abschließen | vor 31.12. |
| 4 | Finales Poster (DIN A1) über Moodle abgeben | **31.12.2026, 23:59** |
| 5 | Zuschnitt für Nahaufnahmen korrigieren | vor der KI-CON |
| 6 | Generalprobe mit Systemcheck, Ablaufplan für den Stand (wer fotografiert, wer wechselt Karten) | vor der KI-CON |
| 7 | **Auf der KI-CON:** Sterne-Bewertungen der Besucher auswerten (echte Personen statt KI-Testgesichter) | KI-CON |
| 8 | Optional: Plotzeit senken (schnellere Achsen, weniger Hebungen), APDrawingGAN-Lizenz klären | danach |

---

## 8. Spickzettel: Fragen, die vermutlich kommen

**„Ist das nicht einfach ein Filter?“**
Nein. Ein Filter erzeugt Pixel. Wir erzeugen Striche mit fester Breite und einer Reihenfolge für den Stift, unter
einem Zeitlimit. KI-Modelle erkennen Gesicht, Zonen und Linien. Die Zeichnung setzen wir daraus Strich für Strich
zusammen.

**„Woher wisst ihr, dass es besser geworden ist?“**
Mit einem unabhängigen Gesichtserkennungsnetz (SFace) auf 48 Testgesichtern: Die Identifikationsrate steigt von 6 %
auf rund 40 % (Zufall 2 %). Konfidenzintervalle per Bootstrap.

**„Warum hebt der Stift so oft?“**
Jede Hebung kostet ~0,4 s, aber Verbindungslinien quer durchs Gesicht stören mehr. Deshalb gibt es beide Stile.

**„Was passiert mit meinem Foto?“**
Zustimmung vor dem Upload, neu kodiert ohne Ortsdaten, nach dem Plotten gelöscht, spätestens nach 24 h.

**„Läuft das ohne Internet?“**
Ja. Fällt die Verbindung zum KI-PC aus, rechnet der Laptop am Stand weiter, dann in 7–15 s statt 1 s.

---

## 9. Fragen an das Plenum (für die Diskussion)

1. Ist **SFace-Ähnlichkeit** ein sinnvolles Maß für „gutes Porträt“, oder brauchen wir zusätzlich eine kleine
   Nutzerstudie mit echten Menschen?
2. Was ist am Stand wichtiger: **kürzere Plotzeit** (mehr Besucher) oder **höhere Ähnlichkeit** (CLIPasso-Verfeinerung, +30 %, aber länger)?
3. Lohnt sich eine **Nutzerbewertung** direkt am Stand (Sterne), und wie vermeiden wir dabei Verzerrungen (Höflichkeit)?
4. Welche Darstellung der Pipeline ist auf dem Poster am verständlichsten?

---

---

# Teil B: Bewertungskriterien „Advances in Intelligent Systems“ – wie das Projekt sie erfüllt

Dieser Teil geht die acht Bewertungskriterien des Moduls einzeln durch. Zu jedem Punkt steht, was das Projekt dazu
liefert, wo es belegt ist und was noch fehlt. Am Ende jedes Abschnitts steht ein ✅/⬜-Stand.

---

## 11. Kriterium 1 – Begründete Wahl von Methoden und Technologien

### 11.1 Entscheidungskriterien
Alle Entscheidungen wurden an denselben Kriterien gemessen (in dieser Reihenfolge gewichtet):

| # | Kriterium | Warum wichtig |
|---|---|---|
| K1 | **Kontrolle über Striche** (feste Strichbreite, Anzahl, Reihenfolge) | Der Plotter kann nur Linien zeichnen; Pixel-Ausgaben müssten erst unzuverlässig vektorisiert werden. |
| K2 | **Wiedererkennbarkeit** (gemessen mit SFace, siehe Kriterium 4) | Kernziel des Projekts. |
| K3 | **Laufzeit am Stand** (Sekunden, auch auf der CPU als Reserve) | Besucher warten nicht minutenlang; der Laptop am Stand hat keine starke GPU. |
| K4 | **Plotzeit und Hebungen** | 3–5 min pro Karte begrenzen den Durchsatz. |
| K5 | **Datenschutz und Lizenz** | Gesichter von Besuchern; nur nutzbare Modelle und Lizenzen. |
| K6 | **Aufwand und Wartbarkeit** | Einzelprojekt, ein Semester. |

### 11.2 Entscheidungen im Einzelnen

| Baustein | Gewählt | Realistische Alternativen | Vor- und Nachteile | Ausschlaggebend |
|---|---|---|---|---|
| Gesichtsdetektion | **YuNet** (OpenCV, `cv2.FaceDetectorYN`) | MTCNN, RetinaFace, MediaPipe Face Detection, dlib-HOG | + winzig, schnell auf CPU, liefert 5 Gesichtspunkte (Augen, Nase, Mundwinkel), schon in OpenCV · − weniger genau bei Profilen | K3, K6 |
| Freistellen | **DeepLabV3-MobileNetV3** (torchvision) | U²-Net/rembg, MediaPipe Selfie Segmentation, Segment Anything | + ohne Zusatzpaket, schnell · − Ränder weich (wird geglättet und mit Schwelle versehen) | K3, K6 |
| Gesichtszonen | **SegFormer face-parsing** (19 Klassen, CelebAMask-HQ) | BiSeNet-Face-Parsing, MediaPipe Face Mesh (468 Punkte) | + Zonen auch für Haare, Kleidung, Brille → Schattierung je Zone steuerbar · − ca. 1 s auf CPU | K1, K2 |
| Linien | **Informative Drawings** [4] (17 MB) | Canny/XDoG, HED, PiDiNet, APDrawingGAN | + semantische Linien (Nase, Falten) statt Kantenrauschen · − Pixelkarte, muss skelettiert und vektorisiert werden | K1, K2 |
| Schattierung | **Stromlinien-Schraffur** (Jobard & Lefer [5]) | Stippling + TSP (TSP-Art [10]), feste Kreuzschraffur, Halbton | + folgt Haaren und Falten, Abstand nach Stiftbreite · Ablation: +0,05 Ähnlichkeit (signifikant) | K2 (gemessen) |
| Strichreihenfolge | **Nächster Nachbar + 2-opt + Or-opt** | exakte TSP-Löser (Concorde), LKH, OR-Tools | + < 1 s, kein Zusatzpaket · − nicht optimal (für Leerwege unkritisch) | K3, K6 |
| Leerwege | **Dijkstra über vorhandene Linien** | gerade Sprünge | + sichtbare Sprünge −76 %, Ähnlichkeit unverändert | K2, K4 (gemessen) |
| Verfeinerung 1 | **Ableitungsfreie lokale Suche** (Simulated Annealing) | differenzierbarer Rasterer (DiffVG-Ansatz) | + kann Striche entfernen/kürzen, Plotzeit als harte Grenze, CPU · − nur lokale Verbesserungen | K1, K3, K4 |
| Verfeinerung 2 | **CLIPasso, selbst nachgebaut** [6] | Original-Code (CC BY-NC-SA, braucht diffvg), CLIPDraw, Diffusionsmodelle | + eigene Lizenzlage, Windows-tauglich, Start aus unserem Entwurf möglich · − braucht GPU, 1–2 min | K5, K6, K2 |
| Bewertung | **SFace** [8] + YuNet-Erkennung + CLIP-L + Nutzerbewertung | ArcFace/FaceNet, LPIPS/SSIM, reine Nutzerstudie | + unabhängig von allen Verfahren (keins optimiert darauf), in OpenCV · − auf Fotos trainiert, nicht auf Zeichnungen | K2, K5 |
| Statistik | **Wilcoxon, Bootstrap-KI, Holm** | gepaarter t-Test | + keine Normalverteilung nötig, robust bei n = 48 · − etwas geringere Teststärke | wissenschaftliche Korrektheit |
| Bedienung | **Web-App im Browser** (Web Serial / Web Bluetooth) | Python-Desktop (pyserial), native App | + keine Installation, Simulator, Selfie-Modus und Beamer im selben Code · − nur Chrome/Edge | K6 |
| KI-Server | **FastAPI + PyTorch auf eigenem GPU-PC**, Reserve auf Laptop-CPU | Cloud-GPU, alles auf dem Laptop | + keine Kosten, Gesichter verlassen nicht das eigene Netz · − Abhängigkeit vom Heim-PC (abgefedert durch Reserve) | K3, K5 |
| Netz | **Tailscale** (WireGuard-VPN) | Portfreigabe, Cloud-Relay | + verschlüsselt, keine offenen Ports | K5 |
| Hardware | **plotlet-Nachbau** [7], Original-Firmware | eigener Plotter, AxiDraw | + günstig, offen · − 28BYJ-48-Motoren langsam, Spannungseinbrüche | Kosten, K6 |

### 11.3 Bewusst verworfen
- **Ein generatives Modell als Ganzes** (z. B. „line drawing of …“ mit Stable Diffusion): Es erzeugt Pixel statt Striche
  und verändert die Person. Stable Diffusion wird nur dort genutzt, wo Erfindung gewollt ist (*Text → Zeichnung*,
  *Mensch + KI zeichnen*).
- **APDrawingGAN**: Gewichte ohne angegebene Lizenz, Code für Python 2.7 und MATLAB, nur 70–140 Trainingspaare.

Stand: ✅ Entscheidungen dokumentiert und zum Teil durch Ablation belegt.

---

## 12. Kriterium 2 – Einordnung in einen größeren Kontext

### 12.1 Welches Problem, warum relevant?

- **Für Besucher und Lehre.** Am eigenen Selfie kann jeder beurteilen, ob die Zeichnung den vertrauten Gesichtsausdruck trifft. Drei Entwürfe machen die Auswahl am Stand nachvollziehbar. Im Unterricht lässt sich am selben Foto untersuchen, was etwa die Schraffur zur Wirkung der Augenpartie beiträgt.
- **Für die technische Entwicklung.** Beim Zeichnen mit fester Stiftbreite müssen Form und Stiftweg zusammenpassen. Gesichtskonturen und Schraffur erhöhen die Zahl der richtigen Fotozuordnungen durch SFace von 3 auf 20 unter 48 Testporträts (A → C). Die verbesserte Wegplanung reduziert im Modus „Eine Linie“ störende sichtbare Verbindungen von durchschnittlich 20,8 auf 5,1 pro Porträt (C → D).

### 12.2 Für wen ist das ein Mehrwert?
| Zielgruppe | Mehrwert |
|---|---|
| Besucherinnen und Besucher der KI-CON | erleben KI zum Anfassen, nehmen ein persönliches, physisches Ergebnis mit |
| Lehre (z. B. Einführung in Computer Vision) | Pipeline mit nachvollziehbaren Zwischenschritten als Lehrbeispiel; jedes Modul einzeln austauschbar |
| Maker- und Open-Hardware-Gemeinschaft | günstiger Plotter, Web-App ohne Installation, Zeitschätzung und Fortsetzen nach Abbruch |
| Forschung | Messmethode für Wiedererkennbarkeit von Strichzeichnungen, Studienplan mit vorab formulierten Hypothesen, Fairness- und Robustheitsanalyse |

### 12.3 Auswirkungen und weiterführende Fragen
- **Datenschutz:** Gesichter sind biometrische Daten. Umgesetzt: Zustimmung vor dem Upload, Neukodierung ohne Ortsdaten,
  Löschung nach dem Zeichnen bzw. spätestens nach 24 h, Verarbeitung im eigenen Netz statt in einer fremden Cloud.
  Für die Auswertung werden nur KI-generierte Gesichter verwendet.
- **Fairness:** Funktioniert das Verfahren für alle Menschen gleich gut? Die Studie prüft Unterschiede nach Geschlecht,
  Alter, Herkunftsangabe, Brille, Bart und Licht (H6).
- **Messbarkeit von „ähnlich“:** Ein Gesichtserkennungsnetz ist nur ein Ersatzmaß. Das Projekt zeigt, wie leicht man
  eine eigene Kennzahl optimiert und dabei das eigentliche Ziel verfehlt („Kennzahl ≠ Ziel“).
- **Urheberschaft:** Wem gehört eine Zeichnung, die eine KI aus einem Foto erzeugt und ein Roboter zeichnet?
- **Ressourcen:** GPU-Verfahren (CLIPasso) brauchen ein Vielfaches an Energie für einen kleinen Qualitätsgewinn. Die
  Standardpipeline läuft auch auf einer Laptop-CPU.

Stand: ✅ Spalte 1 des Posters erläutert Problem, Relevanz, Datenschutz und die offene Frage nach Unterschieden zwischen Gesichtern. Für das Mini-Paper steht „Introduction & Motivation“ noch aus.

---

## 13. Kriterium 3 – Verständnis der eigenen Implementierung

Hinweis zur Arbeitsweise: Teile des Codes wurden mit Unterstützung eines KI-Coding-Assistenten erstellt. Für das
Fachgespräch sind die folgenden Abschnitte die wichtigsten; zu jedem sollte man erklären können, **was** passiert,
**warum** so und **welche Alternative** es gäbe.

### 13.1 Aufbau im Überblick
```
Browser (js/)                              KI-Server (ki/, Python)
  kiosk.js  Selfie-Modus ── HTTP/JSON ──►  server.py  FastAPI-Endpunkte
  app.js    Karte, Auftrag                  oneline.py Porträt-Pipeline (make)
  geometry.js Reihenfolge, Vereinfachung    refine.py  lokale Suche
  toolpath.js Befehle, Zeitschätzung        clipasso.py CLIPasso-Nachbau
  connection.js Web Serial ── USB ──►       plotplan.py Zeitschätzung (= toolpath.js)
                                  Plotter (Arduino, Befehle l<dx>,<dy> / Z<winkel>, Antwort OK)
```

### 13.2 Zentrale Funktionen

| Datei / Funktion | Was sie tut | Wichtige Bibliotheksfunktionen | Warum so / Alternative |
|---|---|---|---|
| `oneline.detect_faces` | findet Gesichter, versucht bei Nahaufnahmen erneut mit Rand | `cv2.FaceDetectorYN.create(...)`, `.detect()` → Box, 5 Punkte, Score | Rand hinzufügen, weil YuNet randnahe Gesichter übersieht |
| `oneline.portrait_crop` | schneidet Kopf und Schultern aus (3 × Gesichtshöhe), füllt außerhalb mit Weiß | `cv2.copyMakeBorder` | Weiß auffüllen statt verzerren |
| `oneline.person_mask` | Personenmaske 0…1 | torchvision `deeplabv3_mobilenet_v3_large`, `softmax(0)[15]` (Klasse 15 = Person), `cv2.GaussianBlur` | Wahrscheinlichkeit statt harter Maske → weiche Ränder |
| `oneline.face_parse` | 19 Gesichtszonen je Pixel | `SegformerForSemanticSegmentation`, `F.interpolate(..., "bilinear")`, `argmax(1)` | Logits erst hochskalieren, dann argmax (schärfere Grenzen als umgekehrt) |
| `oneline.prepare_contours` | Konturen aus Zonen + Details aus Linien-KI | `cv2.findContours`, `cv2.approxPolyDP` (Ramer-Douglas-Peucker), `vision.vectorize_map` | Konturen als ganze Striche (wenige Hebungen); Linien-KI nur dort, wo noch keine Kontur liegt (sonst doppelte Linien) |
| `vision.vectorize_map` | Linienkarte → Polylinien | Schwelle mit Hysterese, `skimage.morphology.skeletonize`, eigenes Skelett-Tracing | Skelett = Mittellinie, damit jede Linie genau einmal gezeichnet wird |
| `oneline.orientation_field` | Richtung der Bildstrukturen | `cv2.Sobel`, Strukturtensor geglättet mit `cv2.GaussianBlur`, `np.arctan2` | Kohärenz-Gewichtung: ohne klare Richtung → ruhige 45°-Schraffur |
| `oneline.flow_strokes` | Schraffur als gleichmäßig verteilte Stromlinien | Raster-Hash für Abstandsprüfung, `numpy.random.choice` (Startpunkte nach Dunkelheit) | Abstand ∝ 1/√Dunkelheit → Grauton auf Papier entspricht dem Foto |
| `oneline.stipple` | gewichtete Voronoi-Relaxation (Lloyd, Secord) für das Punkte-Labyrinth | `torch.multinomial` (Startpunkte), `torch.cdist(...).argmin(1)` (nächster Punkt je Pixel), `index_add_` (gewichtete Schwerpunkte) | auf der GPU parallel; Alternative `scipy.spatial.Voronoi` (langsamer) |
| `oneline.tsp_path` | Rundreise durch alle Punkte | `scipy.spatial.cKDTree.query` (Nachbarlisten), 2-opt mit „don't-look bits“ | O(n·k) statt O(n²) je Durchlauf; Alternative LKH |
| `oneline.order_strokes` | Reihenfolge der Striche (geschlossene Konturen an nächster Stelle betreten) | `cKDTree`, vektorisiertes 2-opt, Or-opt | Leerweg minimieren, ohne Striche zu zerschneiden |
| `oneline.route_jumps` | Verbindungen der Eine-Linie-Variante über vorhandene Linien führen | `scipy.sparse.coo_matrix`, `scipy.sparse.csgraph.dijkstra` | Kanten entlang Strichen fast kostenlos, Hüpfer kosten ihre sichtbare Länge |
| `refine.Canvas.propose` | bewertet eine Strichänderung nur im betroffenen Ausschnitt | `cv2.polylines` (Rastern, 2× überabgetastet), `cv2.GaussianBlur` | Unschärfe ist linear: nur die *Änderung* unscharf rechnen → 130–220 Versuche/s |
| `refine.refine` | Simulated Annealing mit lokalen Änderungen, beste Variante behalten | `numpy.random.default_rng` | Temperatur aus den ersten 40 Versuchen; Plotzeit als Strafterm, am Ende exakt geprüft |
| `plotplan.plan` | Plotzeit wie in der App | eigener Nachbau von `toolpath.js` | Test vergleicht Python und JavaScript direkt (Node) |
| `clipasso.FastRenderer.render` | weicher Rasterer: Abstand jedes Pixels zum Strich → Deckung | PyTorch-Tensoroperationen, `torch.sigmoid`, `index_add` | nur im Ausschnitt jedes Strichs (4–5× schneller als im ganzen Bild) |
| `clipasso.sketch` | verschiebt Bézier-Kontrollpunkte per Gradientenabstieg | `torch.optim.Adam`, CLIP RN101 (`open_clip`), `F.mse_loss` auf Zwischenschichten, `F.cosine_similarity`, `torchvision.transforms.RandomPerspective` | Augmentierung verhindert, dass die Optimierung CLIP „austrickst“ (adversariale Muster) |
| `toolpath.build` (JS) | erzeugt `l<dx>,<dy>`/`Z<winkel>` und schätzt die Zeit | – | ganze Schritte ohne Rundungsfehler; kollineare Bewegungen zusammengefasst |
| `connection.send` (JS) | sendet einen Befehl, wartet auf `OK` oder Zeitüberschreitung | Web Serial API (`navigator.serial`) | genau ein Befehl unterwegs → kein Pufferüberlauf, Fortsetzen ab Befehl N |

### 13.3 Typische Detailfragen zum Üben
1. *Warum `torch.cdist(...).argmin(1)` in `stipple`?* – Für jedes Pixel der nächste Punkt (Voronoi-Zuordnung). Danach
   werden mit `index_add_` die gewichteten Schwerpunkte je Zelle gebildet; die Punkte wandern dorthin (Lloyd).
   Alternative: KD-Baum auf der CPU.
2. *Warum `skeletonize`?* – Eine Linienkarte hat breite Linien; das Skelett liefert die Mittellinie, die der Stift genau
   einmal abfährt.
3. *Warum Logits vor dem `argmax` hochskalieren?* – Interpolierte Wahrscheinlichkeiten ergeben glattere Zonengrenzen als
   hochskalierte Klassenlabels.
4. *Warum Simulated Annealing statt Gradientenabstieg in `refine`?* – Entfernen/Kürzen von Strichen und Hebungen sind nicht
   differenzierbar; Annealing kann zeitweise schlechtere Zustände annehmen und so lokale Minima verlassen.
5. *Was macht `index_add` im Rasterer?* – Addiert die Beiträge aller Strich-Ausschnitte an die richtigen Pixel des Bildes
   (auch bei Überlappung), differenzierbar für den Rückwärtsschritt.
6. *Warum Wilcoxon statt t-Test?* – SFace-Differenzen sind nicht normalverteilt; Wilcoxon braucht nur symmetrische
   Differenzen und ist robust gegen Ausreißer.
7. *Warum kann CLIP-L die CLIPasso-Varianten begünstigen?* – Beide nutzen CLIP-Merkmale; ein auf CLIP optimiertes Bild
   gefällt auch einem verwandten CLIP-Modell besser. Deshalb ist SFace die Hauptmessgröße.

Stand: ✅ Tabelle oben; ⬜ vor dem Fachgespräch die Funktionen einmal selbst im Code durchgehen.

---

## 14. Kriterium 4 – Wissenschaftliches Mini-Paper (max. 4 Seiten)

### 14.1 Gliederung mit Inhalten

| Abschnitt | Inhalt | Umfang | Quelle im Repo |
|---|---|---|---|
| **Introduction & Motivation** | Problem (Foto → Striche unter Plotter-Randbedingungen), Relevanz (Kriterium 2), Forschungsfrage, Beiträge (Pipeline, Messmethode, Studie) | ~0,5 S. | Abschnitt 12 |
| **State of the Art** | Stroke-based Rendering und Strichzeichnungen [4]; TSP-Art und Stippling [10]; Stromlinien [5]; CLIP-basierte Skizzen [6, 9] (CLIPasso, CLIPDraw); Porträtzeichnungen mit GANs (APDrawingGAN); Gesichtserkennung als Maß [8] | ~0,75 S. | Literaturliste, Abschnitt 5 |
| **Method** | Pipeline (Abb. 1), Strichplanung, lokale Suche, CLIPasso-Verfeinerung; Versuchsaufbau mit Hypothesen H1–H7 | ~1 S. | `studie/README.md` |
| **Results & Evaluation** | Ablation (n = 48, KI, signifikante Schritte), Verfahrensvergleich (Tests mit Holm), Zielkonflikt Plotzeit, Fairness, Robustheit | ~1 S. | `studie/ERGEBNISSE.md`, `docs/auswertung/` |
| **Discussion & Limitations** | Kennzahl ≠ Ziel, Ersatzmaß SFace, KI-generierte Gesichter, Simulation vs. echtes Papier, GPU-Bedarf | ~0,5 S. | Abschnitt 6 |
| **Conclusion** | Antwort auf die Forschungsfrage, Ausblick (Nutzerbewertung auf der KI-CON) | ~0,25 S. | – |

### 14.2 Formales
- Einheitlicher Zitierstil (z. B. IEEE, nummeriert); eigene Ergebnisse klar von Literaturaussagen trennen.
- Möglichst belastbare Quellen: Konferenz-/Journal-Artikel statt Blogs; für Software-Bibliotheken die Original-Paper
  (SegFormer, DeepLabV3, CLIP, SFace, YuNet) zitieren.
- **QR-Code und Link zum GitHub-Repository** (siehe 15.3: Repository muss dafür öffentlich sein).
- Seitenlimit 4 Seiten einhalten (zweispaltiges Konferenzlayout, z. B. IEEE-Vorlage).

Stand: ⬜ noch zu schreiben (sobald `studie/ERGEBNISSE.md` vorliegt).

---

## 15. Kriterium 5 – Wissenschaftliches Poster (DIN A1)

### 15.1 Abgleich mit den Vorgaben

| Vorgabe | Aktueller [Posterentwurf](../poster/poster.pdf) | Handlungsbedarf |
|---|---|---|
| DIN A1 | ✅ 594 × 841 mm, eine Seite | – |
| Titelleiste mit Titel, Autor, Institution | ✅ Titel, Bao Nam Nguyen, HSD, DAISY, Modul, Betreuung, HSD-Logo | – |
| **Dreispaltiger Aufbau** | ✅ Unter der Titelleiste drei durchgehende Lesespalten. Jede Abbildung und Tabelle gehört zu genau einer Spalte. | – |
| Spalte 1 – Motivation | ✅ Nutzen für Besucher und Lehre am eigenen Porträt. Zwei Beispiele zeigen den technischen Beitrag zur Wiedererkennbarkeit und zur Wegplanung. | – |
| Spalte 2 – Technische Umsetzung | ✅ Bildpipeline, Strichplanung für beide Modi, Verfeinerung, Systemarchitektur und Ablauf am Prototyp | – |
| Spalte 3 – Auswertung und Ausblick | ✅ Versuchsaufbau, Trefferquote, sichtbare Sprünge im Modus „Eine Linie“, Stilvergleich, Grenzen und geplante Besucherbewertung | Ergebnisse der laufenden Studie nach Abschluss prüfen |
| Klare visuelle Hierarchie, Lesbarkeit | ✅ Drei Hauptüberschriften, Fließtext 19 pt, fünf nummerierte Abbildungen, zwei Tabellen. Einseitiges PDF und Spalten auf Überlauf geprüft. | Lesbarkeit im Probedruck prüfen |
| **QR-Code zum GitHub-Repository** | ⚠️ QR-Code und lesbare Adresse in Spalte 3. Der aus dem PDF gelesene Code ergibt die korrekte Repository-URL. | Öffentlichen Zugriff klären (Abschnitt 15.3) |

### 15.2 Leserführung im Entwurf

1. **Motivation.** Abb. 1 lädt zum Vergleich von Gesichtsausdruck und gezeichneter Postkarte ein. Die Spalte erklärt den Lerneffekt am eigenen Foto und zeigt anschließend, wie Gesichtskonturen, Schraffur und Stiftweg das Ergebnis verbessern.
2. **Technische Umsetzung.** Abb. 2 zeigt sechs Arbeitsschritte am selben Testgesicht. Abb. 3 verbindet den Strichplan mit der Web-App und dem Plotter am Stand.
3. **Auswertung und Ausblick.** Abb. 4 und Tab. 1 zeigen, wie häufig SFace das richtige Foto findet und wie die Wegplanung im Modus „Eine Linie“ die sichtbaren Verbindungsstriche reduziert. Tab. 2 und Abb. 5 vergleichen die Verfeinerungen. Grenzen, nächste Untersuchung, Literatur und Repository schließen die Spalte ab.

### 15.3 QR-Code und Repository
Der QR-Code und der anklickbare Link verweisen auf [Nam12333/AI-Plotting](https://github.com/Nam12333/AI-Plotting). Der Code wurde aus der gerasterten Druck-PDF erfolgreich gelesen. Beim Zugriff ohne Anmeldung antwortete GitHub am 13.12.2026 mit **HTTP 404**.

Vor der Abgabe braucht das Poster eine öffentlich erreichbare Projektadresse. Wird das bestehende Repository freigegeben, bleibt der gedruckte Code gültig. Bei einem öffentlichen Spiegel müssen Code und Link im Poster auf dessen Adresse zeigen und die PDF muss neu exportiert werden.

---

## 16. Kriterium 6 – Interaktive Präsentation auf der KI-CON (11.01.2027, ZDD, Gebäude 11)

### 16.1 Was live gezeigt wird
| Station | Interaktion | Zeigt |
|---|---|---|
| **Selfie-Modus** | Besucher stellt sich vor die Webcam, Foto beim Lächeln, wählt eine von 3 Varianten | Pipeline, Zeitschätzung, Plotter zeichnet live |
| **Handy-Upload** | QR-Code am Stand → Foto hochladen → Status auf dem Handy | Warteschlange, Datenschutz (Löschung) |
| **Beamer-Ansicht** | Live-Kamera mit leuchtender Einblendung der kommenden Linien | Strichreihenfolge, Fortschritt |
| **CLIPasso live** | „Porträt + CLIPasso-Verfeinerung“ mit Live-Skizze und Zielgrößen-Kurve | wonach die KI optimiert |
| **Mensch + KI** | Besucher kritzelt, die KI ergänzt | Ko-Kreation |
| **Bewertung** | 1–5 Sterne nach dem Zeichnen | echte Rückmeldung als Gegenprobe zu SFace |

### 16.2 Realistischer Projektstand zeigen
- Offen sagen, was prototypisch ist: CLIPasso nur mit GPU, Plotzeit 3–5 min, gelegentliche USB-Abbrüche (Fortsetzen ab
  Befehl N zeigen statt verstecken).
- Ausfallplan: Reserve-KI auf dem Laptop, Simulator statt Plotter, fertige Karten als Anschauungsmaterial.
- Ablauf am Stand: eine Karte zeichnet, während die nächste Person schon fotografiert wird; ca. 10–15 Karten pro Stunde.

Stand: ✅ technisch vorhanden; ⬜ Generalprobe mit Systemcheck, Postkarten und Ersatzstiften.

---

## 17. Kriterium 7 – Fachgespräch auf der KI-CON

**Vorgabe:** Während der KI-CON finden Fachgespräche zum Projekt statt. Die Fragen prüfen, ob die verwendeten Methoden
und Technologien verstanden wurden, ob Entscheidungen begründet werden können, ob Alternativen bekannt sind, ob die
Implementierung nachvollziehbar erklärt werden kann, ob Grenzen und Schwächen erkannt werden, ob das Projekt in einen
größeren Kontext eingeordnet werden kann und ob die Aussagen auf Poster und im Paper fachlich vertreten werden können.
Die Fragen dürfen in die Tiefe gehen. Die KI-CON ist eine **Bewertungssituation**, kein gemeinsames Lösen von Problemen.

**Was daraus folgt:**
- Antworten müssen *aus eigenem Verständnis* kommen. Nachschlagen im Code oder „das hat das Modell so gemacht“ zählt
  nicht. Jede Zahl auf Poster und Paper muss mit Herkunft (Skript, Datensatz, n) erklärbar sein.
- „Weiß ich nicht genau“ ist besser als Raten. Dann sagen, wie man es prüfen würde (z. B. „ließe sich mit einer
  Ablation ohne Term X messen“). Gutachter honorieren ehrliches Eingrenzen.
- Fehler und Grenzen nicht erst auf Nachfrage zugeben, sondern selbst ansprechen (zeigt Kriterium „Grenzen erkannt“).
- Antwortmuster für Tiefenfragen: **Was** (1 Satz) → **Warum so** (Kriterium, Messung) → **Was wäre die Alternative**
  und warum nicht → **Grenze** dieser Lösung.

### 17.1 Fragen nach den sieben Prüfpunkten

**(a) Methoden und Technologien verstanden?**

| Frage | Kernantwort |
|---|---|
| Was macht YuNet, was SFace? | YuNet: leichter CNN-Gesichtsdetektor, liefert Box + 5 Landmarken. SFace: Gesichtserkennungsnetz, bildet ein Gesicht auf einen 128-dim. Merkmalsvektor ab; Ähnlichkeit = Kosinus. |
| Was ist eine Streamline-Schraffur nach Jobard–Lefer? | Linien folgen einem Richtungsfeld (hier Strukturtensor der Bildgradienten); neue Linien starten im festen Abstand zu bestehenden und enden, wenn sie anderen zu nahe kommen → gleichmäßige Dichte. |
| Was ist gewichtetes Voronoi-Stippling? | Lloyd-Iteration, bei der jeder Punkt zum dunkelgewichteten Schwerpunkt seiner Voronoi-Zelle wandert → Punktdichte folgt dem Ton. |
| Wie funktioniert CLIPasso? | Bézier-Striche werden differenzierbar gerastert; ein Verlust aus CLIP-Zwischenschichten (Form) und CLIP-Embedding (Semantik) wird per Gradientenabstieg auf die Kontrollpunkte minimiert. |
| Was ist Simulated Annealing? | Zufällige lokale Änderung; Verbesserungen immer, Verschlechterungen mit Wahrscheinlichkeit exp(−Δ/T) annehmen; T sinkt → erst Erkunden, dann Feinschliff. |
| Warum 2-opt / Or-opt? | Heuristiken für das Reihenfolgeproblem (TSP-ähnlich): 2-opt dreht Teilstrecken um, Or-opt verschiebt kurze Ketten; verkürzt Leerfahrten. |

**(b) Entscheidungen begründen können?** Kernaussagen aus Abschnitt 11 (Tabelle K1–K6): Kontrolle über Striche,
Plotzeit-Budget, CPU-fähig, keine Veränderung der Person, prüfbar mit unabhängigem Maß. Typische Nachfrage: *„Warum
ableitungsfrei statt Gradienten?“* – Plotzeit, Stiftbreite, Verschmelzen und Hebungen sind nicht differenzierbar; die
inkrementelle Bewertung im betroffenen Bildausschnitt macht SA auf der CPU schnell genug.

**(c) Alternativen bekannt?** APDrawingGAN (gepaarte Daten, Pixelausgabe, Lizenz/Training), CLIPasso (nachgebaut,
GPU, Minuten), Diffusionsmodelle (verändern Identität, nicht steuerbar), reine Kantenerkennung (Canny/XDoG: unruhig,
keine Semantik), Ein-Linien-TSP-Art (eine Linie wirkt künstlerisch, aber Gesichtsdetails verschwimmen). Details in
Abschnitt 5 und 11.3.

**(d) Implementierung nachvollziehbar erklären?** Pipeline aus 13.1 frei an der Tafel / am Poster aufzeichnen können;
die Funktionen aus 13.2 mit Ein- und Ausgabe nennen. Tiefenfragen, die kommen können:
- *Wie wird die Plotzeit geschätzt?* `ki/plotplan.py` ist eine Portierung von `planObjects`/`toolpath.build` der App;
  gegen die JS-Version geprüft (1,821 = 1,821 min).
- *Warum Bewertung auf 3 und 6 Stiftbreiten?* Ton auf zwei Skalen: fein für Kanten, grob für Flächen. Kalibriert, damit
  das Ziel so viel Tinte nutzt wie der Entwurf, sonst „malt“ die Schleife einfach dunkler.
- *Was verhindert, dass die Schleife das Gesicht zerstört?* Augen, Mund, Brauen fest; Gesichtsstriche nur kleine
  Verschiebungen; neue Schraffur nur in Haar, Hut, Hals.
- *Wie schnell ist CLIPasso und warum?* Eigener Renderer mit Strich-Patches statt Vollbild, nach Größe sortiert,
  feste Striche vorberechnet: 440 → 85 ms pro Schritt.

**(e) Grenzen und Schwächen erkannt?**

| Grenze | Wie ehrlich benennen |
|---|---|
| Maß | SFace ist auf Fotos trainiert; eine Zeichnung ist für das Netz Bereichsverschiebung. Absolute Werte nicht mit Foto-Schwellen vergleichen, nur Verfahren untereinander. |
| Kennzahl ≠ Ziel | Die eigene Bewertung (Ton, Struktur) stieg beim Astronauten um ca. 20 %, die SFace-Ähnlichkeit fiel 0,30 → 0,07. Erst danach kamen die Gesichtsschutz-Regeln. |
| Daten | 48 KI-generierte Gesichter, keine echten Personen; Untergruppen klein, Merkmale aus Prompts. |
| Simulation | Bewertet wird die gerasterte Simulation, nicht das gescannte Papier (Stiftbreite, Tintenfluss, Papier). |
| CLIP-Metrik | Bevorzugt CLIP-basierte Verfahren (CLIPasso) – deshalb nur sekundär berichtet. |
| Hardware | USB-Abbrüche (01.12.), Plotzeit 3–5 min, CLIPasso nur mit GPU. |
| Eigenleistung | Coding-Assistent hat Code mitgeschrieben; Entscheidungen, Studienplan und Prüfungen sind eigene Arbeit. |

**(f) Größerer Kontext?** Abschnitt 12: kreative Mensch-KI-Interaktion, physische Ausgabe als Gegenpol zu rein
digitaler Generierung, Datenschutz bei Gesichtsdaten, Fairness über Hauttöne/Alter/Brillen, Energie (CPU statt
großem Modell), Einsatz in Museums-/Messekontext.

**(g) Aussagen auf Poster und Paper vertreten?** Für jede Zahl vorbereiten:

| Aussage | Quelle | Was muss man dazu sagen können |
|---|---|---|
| SFace-Werte und Konfidenzintervalle in Tab. 1/2 | `docs/auswertung/evaluate.py`, `studie/auswertung.py` | n, Bootstrap mit 10 000 Ziehungen, gepaart pro Gesicht |
| „signifikant besser“ | Wilcoxon + Holm | Warum nicht t-Test (Normalverteilung nicht gesichert), was Holm korrigiert (mehrere Vergleiche) |
| Effektstärke | Cohen's d_z | gepaarte Variante: Mittel der Differenzen / SD der Differenzen |
| Top-1-Identifikation | Studie | Zeichnung wird unter allen 48 Fotos dem richtigen zugeordnet; Zufall = 1/48 ≈ 2 % |
| Plotzeit | `ki/plotplan.py` | Schätzung wie in der App, nicht gestoppt |
| Hypothesen H1–H7 | `studie/README.md` | vorab festgelegt; Abweichungen dort dokumentiert |

**Weitere wahrscheinliche Fragen:**

| Frage | Kernantwort |
|---|---|
| Wie gehen Sie mit Gesichtsdaten um? | Zustimmung, Löschung nach ≤ 24 h, Verarbeitung im eigenen Netz, Auswertung nur mit KI-generierten Gesichtern. |
| Funktioniert es für alle gleich? | Fairness-Analyse der Studie (H6); Ergebnisse mit KI pro Gruppe, ehrlich mit Hinweis auf kleine Gruppen und Prompt-Merkmale. |
| Was würden Sie als Nächstes tun? | Messung an echten geplotteten Karten, kleine Nutzerstudie mit Identifikationstest, Plotzeit senken. |

### 17.2 Übungsplan
- Zweimal laut mit einer zweiten Person üben, die *nachbohrt* („und warum?“ dreimal hintereinander).
- Je Prüfpunkt (a)–(g) eine Antwort in unter 60 s ohne Unterlagen.
- Eine Skizze der Pipeline auswendig zeichnen können.
- Die drei größten Schwächen ungefragt nennen können.

Stand: ⬜ Antworten mündlich üben, besonders 13.3 und 17.1 (g).

---

## 18. Kriterium 8 – Projekt-Repository

**Vorgabe:** Das Projekt-Repository soll nach Möglichkeit öffentlich zugänglich sein. Erwartet werden eine aussagekräftige
`README.md` mit Projektidee, Voraussetzungen und Abhängigkeiten, Installation/Einrichtung und Nutzung/Start, eine
sinnvolle Struktur und eine passende `LICENSE`-Datei. Paper und Poster verlinken per QR-Code auf das Repository.

### 18.1 Ist-Stand (geprüft am 13.12.2026)

| Anforderung | Stand | Befund |
|---|---|---|
| Öffentlich zugänglich | ❌ | Der Repository-Link auf dem Poster lieferte am 13.12.2026 ohne Anmeldung HTTP 404. |
| README.md im Wurzelverzeichnis | ❌ | Die Wurzel enthält nur `.gitattributes` und `plotlet-studio/`. Die README liegt in `plotlet-studio/README.md`; GitHub zeigt auf der Startseite daher nichts an. |
| Projektidee | ⚠️ | `plotlet-studio/README.md` beschreibt die Bedienung ausführlich, aber nicht die Forschungsfrage (wiedererkennbare Porträts, Bewertung mit SFace). |
| Voraussetzungen, Abhängigkeiten | ✅/⚠️ | `ki/requirements.txt`, `cloud/requirements.txt`, `cloud/Dockerfile` vorhanden. Es fehlt eine kurze Liste: Python-Version, Chrome/Edge, optional NVIDIA-GPU, Plotter-Hardware. |
| Installation/Einrichtung | ⚠️ | `start.bat`, `start-ki.bat`, `start-ki-fern.bat` – nur Windows. Für macOS/Linux fehlen die manuellen Befehle (`python -m venv`, `pip install -r ki/requirements.txt`, Torch passend zur GPU, `uvicorn`). |
| Nutzung/Start | ✅ | Abschnitt „Starten“ und Bedienung in `plotlet-studio/README.md`; Tests mit `python -m unittest discover -s ki/tests`. |
| Sinnvolle Struktur | ✅ | Trennung App (`js/`, `index.html`), KI (`ki/`), Firmware, Cloud, Doku, Studie, Experimente (Abschnitt 20). |
| LICENSE | ❌ | Keine Lizenzdatei. Die README nennt nur die MIT-Lizenz der Hershey-Fontdaten aus plotlet. |
| Keine Geheimnisse/privaten Daten | ✅ (vorläufig) | Suche nach Schlüsseln/Passwörtern ohne Treffer; `ki/zugang.txt` per `.gitignore` ausgeschlossen; Testgesichter sind KI-generiert, Astronaut gemeinfrei. Vor dem Öffentlichschalten auch die **Git-Historie** prüfen. |

### 18.2 Konkrete Schritte
1. **Wurzel-`README.md`** anlegen (eine Seite), Gliederung:
   - Titel + ein Satz Projektidee + Beispielbild (Foto → Zeichnung → geplottete Karte).
   - Forschungsfrage und Kernergebnis (eine Zeile mit Zahl aus der Studie), Link auf Paper und Poster.
   - Voraussetzungen: Python 3.12, Chrome/Edge (Web Serial), optional NVIDIA-GPU für CLIPasso, plotlet-Plotter.
   - Installation: Windows (`start.bat`, `start-ki.bat`) und manuell für macOS/Linux.
   - Nutzung: App starten, KI-Server starten, Porträt erzeugen, plotten; Tests ausführen; Studie reproduzieren.
   - Struktur: Tabelle wie Abschnitt 20.
   - Lizenz, Drittmodelle, Danksagung (plotlet, Modellautoren), Hinweis auf KI-Unterstützung beim Programmieren.
2. **LICENSE** wählen (Entscheidung des Autors). Naheliegend: MIT, passend zu plotlet. Zu beachten:
   - Eigene Code-Lizenz gilt nur für eigenen Code; Hershey-Daten bleiben MIT (Lingdong Huang).
   - Modelle werden zur Laufzeit geladen und nicht mitgeliefert; ihre Lizenzen (OpenCV Zoo, torchvision, SegFormer
     face-parsing, Informative Drawings, OpenAI CLIP) in der README auflisten.
   - Bilder in `docs/` und `vergleich/` ggf. getrennt unter CC BY 4.0.
3. **Öffentlich schalten** (Entscheidung des Autors) – oder ein öffentliches Spiegel-Repository nur mit dem Abgabestand.
   Vorher: Historie auf Geheimnisse und private Fotos prüfen (z. B. `git log --all --stat` auf Bilddateien,
   `gitleaks`), Branch `portraet-verbesserungsschleife` nach `main` übernehmen, damit die Startseite den Abgabestand zeigt.
4. **QR-Code und öffentlicher Zugriff.** Auf dem Poster ist der geprüfte Code in Spalte 3 eingebaut. Vor dem Druck die Zieladresse ohne Anmeldung öffnen. Bei einem Spiegel die Adresse im Poster anpassen. Im Paper den öffentlichen Link und QR-Code ergänzen.
5. Optional: Release/Tag `ki-con-2027` setzen, damit QR-Code und Paper auf einen festen Stand verweisen.

Stand am 13.12.2026: Die Wurzel-`README.md`, die MIT-Lizenz für eigene Beiträge und der Lizenzhinweis für die plotlet-Daten sind im Projektstand enthalten. Das Repository ist privat. Das Kernergebnis der laufenden Studie ist nach Studienende zu ergänzen.

---

## 19. Gesamtstand gegenüber den Bewertungskriterien

| Kriterium | Stand | Nächster Schritt |
|---|---|---|
| 1 Begründete Methodenwahl | ✅ | in Paper und Poster knapp übernehmen |
| 2 Einordnung in Kontext | ✅ | Kontext aus Spalte 1 ins Mini-Paper übernehmen |
| 3 Verständnis der Implementierung | ✅ Material, ⬜ Übung | Funktionen aus 13.2 selbst durchgehen |
| 4 Mini-Paper | ⬜ | nach Studienende schreiben (4 Seiten, mit QR-Code) |
| 5 Poster | ⚠️ A1-Entwurf und QR-Code geprüft | öffentlichen Zugriff auf das QR-Ziel und Probedruck vor der Abgabe prüfen |
| 6 Interaktive Präsentation | ✅ technisch | Generalprobe |
| 7 Fachgespräch | ⬜ | Fragen aus Abschnitt 17 üben, besonders 17.1 (g) |
| 8 Projekt-Repository | ⚠️ | README und LICENSE vorbereitet. Abgabestand committen und öffentlichen Zugriff klären (Abschnitt 18.2). |

**Bis zur Abgabe** den Posterentwurf am 22.12.2026 besprechen, die Studienergebnisse einordnen, das öffentliche QR-Ziel prüfen und das Poster bis 31.12.2026 einreichen. Danach folgen Mini-Paper, Generalprobe und KI-CON am 11.01.2027.


---

## 20. Wo liegt was im Repository

| Pfad | Inhalt |
|---|---|
| `index.html`, `js/` | Web-App (Bedienung, Selfie-Modus, Kamera, Beamer) |
| `firmware/plotter_nano/` | Arduino-Firmware |
| `ki/server.py` | KI-Server (FastAPI) |
| `ki/oneline.py` | Porträt-Pipeline (Eine Linie, Stiftheben) |
| `ki/refine.py`, `ki/plotplan.py` | Verbesserungsschleife, Plotzeit wie in der App |
| `ki/clipasso.py` | CLIPasso-Nachbau |
| `ki/tests/` | automatische Tests (`ki\.venv\Scripts\python -m unittest discover -s ki/tests`) |
| `docs/auswertung/` | Wiedererkennbarkeit, Ablationsstudie |
| `vergleich/`, `experimente/` | Vergleich der Stile, CLIPasso-Experiment |
| `docs/poster/` | Poster (HTML-Quelle, PDF DIN A1, Vorschau) |

### Quellen (Auswahl)
- Lingdong Huang: *plotlet* – Open-Source-Stiftplotter (Vorlage für Hardware und Firmware)
- Chan, Durand, Isola (2022): *Learning to generate line drawings that convey geometry and semantics*
- Vinker et al. (2022): *CLIPasso: Semantically-Aware Object Sketching*, SIGGRAPH
- Jobard, Lefer (1997): *Creating evenly-spaced streamlines of arbitrary density*
- Secord (2002): *Weighted Voronoi Stippling*
- Modelle: YuNet und SFace (OpenCV Zoo), DeepLabV3 (torchvision), SegFormer face-parsing (jonathandinu), OpenAI CLIP
