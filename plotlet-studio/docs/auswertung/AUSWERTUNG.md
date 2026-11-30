# Auswertung: Eine-Linie-Porträt

Testmenge: 48 KI-generierte Gesichter (unterschiedliches Alter, Geschlecht, Herkunft, Frisur, Licht). Je Bild 2200 Punkte-Budget, Stift 0.5 mm, Porträthöhe 87 mm (Postkarte).

Wiedererkennbarkeit gemessen mit dem Gesichtserkennungsnetz SFace: Ähnlichkeit der Zeichnung zum Foto derselben Person, Marge zur ähnlichsten fremden Person, und Identifikationsrate (ist das ähnlichste der 48 Fotos das richtige? Zufall = 2.1 %).

Werte in Klammern: 95-%-Konfidenzintervall (Bootstrap über die Testpersonen, 2000 Wiederholungen).

| | Verfahren | Top-1 | Top-3 | Ähnlichkeit | Marge | Linienlänge | Plotzeit | Sprünge |
|---|---|---|---|---|---|---|---|---|
| A | Punkte-Labyrinth (klassisch) | 6 % (0–15) | 17 % | 0.153 (0.132–0.174) | -0.097 (-0.118–-0.076) | 1.17 m | 2.9 min | 1.4 (0.9–2.0) |
| B | + Segmentierung & Konturen | 25 % (15–38) | 54 % | 0.209 (0.185–0.232) | -0.062 (-0.085–-0.038) | 0.88 m | 2.1 min | 25.8 (23.3–28.5) |
| C | + Flow-Field-Schraffur | 42 % (27–56) | 65 % | 0.262 (0.237–0.286) | -0.020 (-0.043–+0.003) | 1.33 m | 3.3 min | 20.8 (18.9–22.8) |
| D | + Sprung-Routing (aktuell) | 40 % (25–54) | 58 % | 0.262 (0.238–0.285) | -0.020 (-0.043–+0.002) | 1.35 m | 3.4 min | 5.1 (4.1–6.2) |

**Gepaarte Vergleiche** (gleiche Personen, Differenz des nachfolgenden zum vorherigen Verfahren):

| Schritt | Messgröße | Differenz | 95-%-KI | signifikant |
|---|---|---|---|---|
| A → B | Ähnlichkeit | +0.055 | +0.023 … +0.085 | ja |
| A → B | Marge | +0.035 | +0.005 … +0.062 | ja |
| A → B | Sprünge | +24.4 | +22.1 … +27.1 | ja |
| B → C | Ähnlichkeit | +0.053 | +0.033 … +0.072 | ja |
| B → C | Marge | +0.042 | +0.022 … +0.061 | ja |
| B → C | Sprünge | -5.0 | -7.1 … -3.1 | ja |
| C → D | Ähnlichkeit | +0.000 | -0.006 … +0.007 | nein |
| C → D | Marge | +0.000 | -0.009 … +0.009 | nein |
| C → D | Sprünge | -15.7 | -17.3 … -14.3 | ja |

Zum Vergleich: Ähnlichkeit zwischen Fotos *verschiedener* Personen im Mittel 0.228.

* **Sprünge:** gerade Verbindungsstücke länger als 6 Stiftbreiten (sichtbare Linien, die nicht zum Motiv gehören).
* **Plotzeit:** geschätzt aus Linienlänge und Befehlszahl mit den Kennwerten des Plotlet (12,5 ms je Schritt, 10,5 Schritte/mm, 10 ms je Befehl).
* **Rechenzeit:** pro Porträt auf der verwendeten Grafikkarte, einschließlich Laden der Modelle beim ersten Bild.

![Identifikationsrate](identifikation.png)

![Beispiele: Foto und Verfahren A–D](beispiele.png)

Rohdaten: `ergebnisse.csv`, `messwerte_pro_bild.csv`. Reproduzieren: `ki\.venv\Scripts\python docs\auswertung\evaluate.py`.

## Einordnung

* **Jeder Baustein, der das Bild verändert, verbessert die Wiedererkennbarkeit signifikant.** Die Gesichts-Segmentierung mit Konturen als ganzen Strichen (A → B) und die Flow-Field-Schraffur (B → C) erhöhen die Ähnlichkeit zum Foto jeweils um etwa 0,05. Das 95-%-Konfidenzintervall schließt null aus. Die Identifikationsrate steigt von 6 % (kaum über Zufall, 2 %) auf rund 40 %.
* **Das Sprung-Routing (C → D) ändert die Zeichnung nicht, nur den Weg des Stifts.** Die Wiedererkennbarkeit bleibt deshalb gleich, wie erwartet. Die sichtbaren Verbindungslinien sinken aber von rund 21 auf 5 pro Porträt (−76 %). Die Linie wird dafür nur um etwa 1,5 % länger.
* **Mehr Striche kosten Zeit:** Die Flow-Schraffur verlängert die Linie um etwa die Hälfte, die Plotzeit steigt von rund 2 auf rund 3,4 Minuten.
* **Einschränkungen:** Die Testbilder sind KI-generiert, und SFace wurde auf Fotos trainiert, nicht auf Strichzeichnungen. Absolutwerte sind daher nur relativ zueinander aussagekräftig. Zusätzlich werden Besucher auf der Con das Ergebnis mit 1–5 Sternen bewerten (siehe `bewertungen.csv` aus dem Upload-Dienst).

Rechenzeit ohne Grafikkarte (Reserve-Betrieb auf einem Laptop-Prozessor, 4 Kerne): etwa 7 s für drei Varianten, beim ersten Porträt nach dem Start etwa 13 s.
