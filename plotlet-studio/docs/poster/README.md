# Poster für die KI-CON (DIN A1)

| Datei | Inhalt |
|---|---|
| `poster.html` | Quelle des Posters (594 × 841 mm, Schriftgrößen in pt) |
| `poster.pdf` | druckfertige Abgabe-Datei für Moodle, eine Seite DIN A1 |
| `poster-vorschau.png` | kleine Vorschau zum Teilen und Besprechen |
| `img/` | Zeichnungen, Fotos, Logo und der druckfähige Repository-QR-Code (`repository-qr.svg`) |

## Vor der Abgabe ausfüllen
- [x] Kopf: Autor, Hochschule, Studiengang, Modul, Betreuung (offizielle Schreibweise des Studiengangs prüfen)
- [x] HSD-Logo im Kopf (`img/hsd-logo-weiss.png`, rote Fassung `img/hsd-logo-rot.png`): nachgebaut aus dem Seitenkopf von hs-duesseldorf.de (Wortmarke in der Hausschrift „HSD Sans“, Farbe #E60028), Nutzung laut Autor genehmigt. Die Schriftdatei selbst liegt nicht im Repository. Ein eigenes KI-CON-Logo gibt es nicht; dort stehen Datum und Ort.
- [x] QR-Code aus dem exportierten PDF gelesen. Er enthält die aktuelle [Repository-Adresse](https://github.com/Nam12333/AI-Plotting).
- [ ] Öffentlichen Zugriff vor der Abgabe prüfen. Der anonyme Abruf der aktuellen Adresse ergab am 13.12.2026 HTTP 404.
- [ ] Rückmeldungen aus dem Praktikum (22.12.) einarbeiten
- [ ] Tab. 2 und Abb. 5 nach der finalen CLIPasso-Messung prüfen (`experimente/CLIPASSO.md`)
- [ ] Probedruck auf A4 (verkleinert): Ist jeder Text noch lesbar, ist nichts abgeschnitten?
- [ ] Abgabe als `poster.pdf` über Moodle bis **31.12.2026, 23:59 Uhr**

## Aufbau

Unter der gemeinsamen Titelleiste läuft jede Spalte von oben nach unten.

1. **Motivation.** Am eigenen Porträt untersuchen, welche Striche den Gesichtsausdruck bewahren. Abb. 1 zeigt das am Postkartenmotiv. Zwei Messergebnisse ordnen den technischen Nutzen ein: mehr richtige Fotozuordnungen und weniger sichtbare Verbindungslinien im Modus „Eine Linie“.
2. **Technische Umsetzung.** Sechs Schritte am Beispielgesicht (Abb. 2), beide Zeichenmodi, Verfeinerung, Systemaufbau am Stand (Abb. 3) und Methodenwahl.
3. **Auswertung und Ausblick.** Trefferquote (Abb. 4), Ergebnisse für „Eine Linie“ (Tab. 1), Stilvergleich (Tab. 2 und Abb. 5), Grenzen, Besucherbewertung, Literatur und Repository.

Der Fließtext ist in Cambria mit 19 pt gesetzt, die Tabellen mit 16 pt in Segoe UI.

## PDF neu erzeugen (nach Änderungen an `poster.html`)
Aus dem Ordner `plotlet-studio/docs/poster` (Chrome muss installiert sein):

```
"C:\Program Files\Google\Chrome\Application\chrome.exe" --headless=new --no-pdf-header-footer --print-to-pdf="%CD%\poster.pdf" "file:///%CD:\=/%/poster.html"
```

Alternativ: `poster.html` in Chrome öffnen, Strg+P, Ziel „Als PDF speichern“, Ränder „Keine“, Hintergrundgrafiken an.
Das Papierformat (A1) gibt die Datei selbst vor.

## Herkunft der Zahlen und Bilder
| Auf dem Poster | Quelle |
|---|---|
| Tab. 1, Abb. 4 (Ablation mit 95-%-KI) | `docs/auswertung/AUSWERTUNG.md` (48 KI-generierte Testgesichter) |
| Tab. 2 oberer Teil (Eine Linie, Stiftheben, + lokale Suche) | `vergleich/ERGEBNISSE.md` (7 Testbilder, CPU) |
| Tab. 2 unterer Teil (mit †) | `experimente/CLIPASSO.md` (7 Testbilder, GPU) |
| Zeichnungen | mit `ki/oneline.py` und `ki/clipasso.py` erzeugt; Testperson KI-generiert, Astronautin: NASA (gemeinfrei, `skimage.data.astronaut`) |
