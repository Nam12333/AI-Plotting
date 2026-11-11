# Plotlet Studio – Technisches Konzept

## 1. Ziel

Ein selbstgebauter Stiftplotter (Nachbau von [plotlet](https://github.com/LingDong-/plotlet)) soll Zeichnungen, Texte und Fotos auf Postkarten zeichnen. Die Bedienung läuft vollständig im Browser, ohne Installation.

## 2. Systemaufbau

| Ebene | Technik | Aufgabe |
|---|---|---|
| **Web-App** | HTML, CSS, JavaScript (ohne Abhängigkeiten), Web Serial / Web Bluetooth | Inhalte importieren, gestalten, Pfade optimieren, Befehle senden, Fortschritt anzeigen |
| **Firmware** | Arduino Nano, C++ | Befehle empfangen, Motoren und Servo ansteuern, mit `OK` quittieren |
| **Hardware** | 3× 28BYJ-48 mit ULN2003, Servo SG90, 12 V / 1 A, 3D-Druckteile | X-Achse (Zahnstange), Y-Achse (2 Motoren, Zahnräder), Z-Achse (Stift heben/senken) |

## 3. Ablauf

![Flussdiagramm](flowdiagramm.png)

1. **Eingabe:** SVG, Foto, Text, Muster oder JSON-Polylinien.
2. **Umwandlung in Linien:**
   - SVG: eigener Parser für Pfade, Bögen und Transformationen.
   - Fotos: Kantenerkennung (Canny) plus Schraffur, Wellenlinien oder Spirale.
   - Text: Hershey-Einstrichschrift.
3. **Gestalten:** Die Objekte lassen sich verschieben, skalieren und drehen.
4. **Optimierung:**
   - Linien auf den sicheren Bereich zuschneiden.
   - Linien vereinfachen (Ramer-Douglas-Peucker).
   - Reihenfolge optimieren (nächster Nachbar mit Rasterindex).
   - Kleine Lücken ohne Stiftheben überbrücken.
5. **Befehle erzeugen:** relative Bewegungen in ganzen Schritten, ohne Rundungsfehler.
6. **Übertragen:** Immer nur ein Befehl ist unterwegs, die App wartet jeweils auf `OK`. Bei einer Zeitüberschreitung oder `ERR` pausiert der Auftrag und kann ab Befehl N fortgesetzt werden.

## 4. Protokoll

| Befehl | Bedeutung | Antwort |
|---|---|---|
| `l<dx>,<dy>` | relative Bewegung in Schritten, z. B. `l120,-40` | `OK` nach Ende der Bewegung |
| `Z<winkel>` | Servo auf Winkel 0–180°, z. B. `Z26` = Stift unten, `Z90` = Stift oben | `OK` nach 200 ms |
| sonstiges | – | `ERR` |

Die Übertragung läuft über USB-Seriell mit 115200 Baud, jede Zeile endet mit `\n`.

## 5. Software-Module

| Datei | Inhalt |
|---|---|
| `js/importers.js` | SVG-, JSON- und Text-Import, Foto → Linien (Konturen, Schraffur, Wellen, Spirale), Muster |
| `js/examples.js` | Beispielzeichnungen (Totoro, Relaxo) mit Verdeckungsberechnung |
| `js/geometry.js` | Bounding-Box, Vereinfachung, Clipping, Verdeckung, Reihenfolge-Optimierung |
| `js/toolpath.js` | Befehlserzeugung, Zeitschätzung, Prüfung der Befehle |
| `js/connection.js` | Web Serial, Web Bluetooth, Simulator |
| `js/app.js` | Oberfläche, Zeichenfläche, Auftragssteuerung (Start, Pause, Stopp, Fortsetzen) |
| `firmware/plotter_nano/` | Arduino-Firmware |

## 6. Kennwerte

| Größe | Wert |
|---|---|
| Arbeitsbereich | 1600 × 1000 Schritte ≈ 152 × 95 mm (≈ 10,5 Schritte/mm) |
| Motortakt | 3 ms je Phase → 12 ms je Schritt, Diagonalen mit X und Y gleichzeitig |
| Stiftbewegung | Servo 90° oben / 26° unten, 200 ms Wartezeit |
| Plotzeit der Beispiele (Zeitschätzung der App) | Totoro mit Schirm ≈ 4 min, Relaxo ≈ 3,5 min, Totoro mit Landschaft ≈ 22 min |

## 7. Risiken und Maßnahmen

| Problem | Ursache | Maßnahme |
|---|---|---|
| Linien fehlen | Stift drückt zu wenig, Servo hält nicht | Winkel in der App feinjustieren, Gewicht am Stift, Elko am Servo |
| Rahmen hebt ab, Zahnräder springen | Servo drückt den Stift starr nach unten | Servo nur loslassen lassen, Ballast auf den Rahmen, Zahnräder fester ansetzen |
| Verzerrte Zeichnung | Schrittverluste bei zu hohem Tempo | `STEP_DELAY` erhöhen, mit dem Kalibrier-Quadrat prüfen |
| Plot bleibt hängen | Controller startet neu (Spannungseinbruch) | Timeout erkennen, pausieren, ab Befehl N fortsetzen; Servo separat versorgen |
