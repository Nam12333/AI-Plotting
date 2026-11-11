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
