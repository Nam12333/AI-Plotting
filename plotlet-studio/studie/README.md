# Studie: Wiedererkennbarkeit von KI-Porträts für einen Stiftplotter

**Autor:** Bao Nam Nguyen · Hochschule Düsseldorf · Modul AI D5.1.2: Advances in Intelligent Systems (Prof. Dennis Müller)
**Studienplan vom 13.12.2026.** Laut Projektdokumentation wurden die Hypothesen vor der Datenerhebung festgelegt.
Die erste Git-Version entstand während des laufenden Versuchs. Änderungen werden unter „Abweichungen vom Plan“ mit Datum dokumentiert.

## 1. Fragestellung
Wie lässt sich ein Porträtfoto unter den Randbedingungen eines Stiftplotters (feste Strichbreite, begrenzte Plotzeit,
wenige Stifthebungen) so in Striche übersetzen, dass die Person wiedererkennbar bleibt – und was kosten die einzelnen
Verfahren an Plotzeit, Rechenzeit und Druckqualität?

## 2. Hypothesen (vorab festgelegt)
| # | Hypothese | Prüfung |
|---|---|---|
| H1 | Porträt mit Stiftheben (B) ist wiedererkennbarer als die durchgehende Linie (A). | SFace-Ähnlichkeit, gepaart B − A > 0 |
| H2 | Die lokale Suche (C) verändert die Wiedererkennbarkeit nicht nennenswert, senkt aber Überlappung und Plotzeit. | B vs. C: SFace-Differenz im Bereich ±0,02; Überlappung und Plotzeit C < B |
| H3 | Die CLIPasso-Verfeinerung (D) ist wiedererkennbarer als B. | SFace, gepaart D − B > 0 |
| H4 | Die freie CLIPasso-Skizze (E) ist weniger wiedererkennbar als B. | SFace, gepaart E − B < 0 |
| H5 | Mehr Punkte (Budget 1200 → 2200 → 3500) erhöhen Ähnlichkeit und Plotzeit (Zielkonflikt). | Trend über die drei Budgets |
| H6 | (explorativ) Die Wiedererkennbarkeit unterscheidet sich nicht systematisch zwischen Gruppen (Geschlecht, Alter, Herkunft, Brille, Bart, Licht). | Gruppenmittel mit 95-%-KI, Kruskal-Wallis bzw. Mann-Whitney |
| H7 | (explorativ) Typische Webcam-Störungen (Unschärfe, Dunkelheit, Rauschen, starke Kompression, geringe Auflösung) senken die Wiedererkennbarkeit. | gepaart gestört − sauber |

## 3. Daten
- **48 KI-generierte Porträts** (`docs/auswertung/testbilder`, Stable Diffusion Turbo, feste Seeds). Keine echten Personen.
- Merkmale **laut Prompt** (`docs/auswertung/evaluate.py`): Geschlecht, Altersgruppe, Herkunftsangabe, Brille, Bart,
  Lichtsituation. Das Bildmodell setzt Prompts nicht immer exakt um; Gruppenanalysen sind deshalb nur Hinweise.
- Ausgabe wie in der App: Postkarte (Zeichenfläche 145 × 88 mm), Stift 0,5 mm.

## 4. Verfahren
| Kürzel | Verfahren | Einstellungen |
|---|---|---|
| A | Eine durchgehende Linie (`style="features"`) | 2200 Punkte, Seed 0 |
| B | Porträt mit Stiftheben (`style="penlift"`) | 2200 Punkte, Seeds 0, 1, 2; zusätzlich 1200 und 3500 Punkte |
| C | B + lokale Suche (`refine=True`) | 3000 Versuche (ohne Zeitlimit, damit unabhängig von der Rechnerlast) |
| D | B + CLIPasso-Verfeinerung (`clipasso.make(start="draft")`) | Seed 0; Seeds 1, 2 für die ersten 12 Gesichter |
| E | Freie CLIPasso-Skizze (`clipasso.make()`) | 64 Striche, Seed 0 |
| B-Störung | B mit gestörtem Eingangsbild | Unschärfe (σ = 3 px), Dunkel (×0,35 + Rauschen), JPEG-Qualität 15, Auflösung 256 px, Rauschen (σ = 20) |

## 5. Messgrößen
**Primär:** SFace-Ähnlichkeit (Kosinus) zwischen Zeichnung und Foto derselben Person. Die Zeichnung wird mit den
Gesichtspunkten des Fotos ausgerichtet (gleicher Bildausschnitt).

**Sekundär:**
- Top-1 / Top-3-Identifikation unter allen 48 Fotos (SFace)
- **Gesicht erkannt:** Findet der Gesichtsdetektor YuNet in der Zeichnung überhaupt ein Gesicht?
- **Proportionsfehler (NME):** mittlere Abweichung der 5 Gesichtspunkte (Augen, Nase, Mundwinkel) zwischen Zeichnung und
  Foto, geteilt durch den Augenabstand – nur, wenn YuNet in der Zeichnung ein Gesicht findet
- **CLIP-Ähnlichkeit** (ViT-L/14) als zweites, unabhängig trainiertes Netz. *Einschränkung:* D und E optimieren auf
  CLIP RN101; die CLIP-Ähnlichkeit kann diese Verfahren daher begünstigen
- Plotzeit, Strecke, Leerfahrt, Hebungen (gleiche Schätzung wie die Steuerung)
- Überlappung (Tinte auf Tinte) und Tonwertfehler wie in `ki/refine.py`
- Rechenzeit: **separat** in einem Benchmark ohne Last gemessen (der Hauptlauf darf neben anderer Last laufen)

## 6. Auswertung (vorab festgelegt)
- Gepaarte Vergleiche gegen B: Wilcoxon-Vorzeichen-Rang-Test, Holm-Korrektur über alle Hauptvergleiche (H1, H3, H4,
  sowie C vs. B), α = 0,05.
- Effektstärken: mittlere Differenz mit 95-%-Bootstrap-KI (10 000 Stichproben, gepaart), dazu Cohens d_z.
- H2: Äquivalenz, wenn das 95-%-KI der Differenz C − B vollständig in [−0,02; +0,02] liegt.
- Identifikationsraten mit Bootstrap-KI über Personen.
- Seed-Streuung: Standardabweichung der SFace-Werte über die Seeds je Person, gemittelt.
- Gruppen (H6): Mittelwerte mit KI, Kruskal-Wallis (mehr als 2 Gruppen) bzw. Mann-Whitney-U; explorativ, ohne Korrektur,
  kleine Gruppen (n < 6) nur beschreibend.

## 7. Durchführung
```
ki\.venv\Scripts\python studie\studie.py              # Hauptlauf (fortsetzbar, darf neben anderer Last laufen)
ki\.venv\Scripts\python studie\studie.py --benchmark  # Rechenzeiten, nur ohne andere Last
ki\.venv\Scripts\python studie\auswertung.py          # Tabellen, Tests, Diagramme -> studie/ERGEBNISSE.md
```
Rohdaten: `ergebnisse/roh.csv` (eine Zeile je Zeichnung), Merkmalsvektoren in `ergebnisse/merkmale/`, Zeichnungen als
Polylinien in `ergebnisse/zeichnungen/` (für spätere Nutzerstudien).

## 8. Abweichungen vom Plan
Alle Punkte betreffen die technische Umsetzung; Hypothesen, Verfahren, Messgrößen und Tests blieben unverändert.

- **13.12.2026, vor dem Hauptlauf (Probelauf):** CLIP-Messgröße mit `ViT-L-14-quickgelu` statt `ViT-L-14` geladen. Nur
  diese Variante passt zu den OpenAI-Gewichten; die andere hätte falsche Werte geliefert. Gestörte Eingangsbilder werden in
  ihrem eigenen Bildausschnitt gemessen, weil der Ausschnitt durch die Störung um 1 px abweichen kann. Die Probe-Ergebnisse
  wurden gelöscht, der Hauptlauf begann neu.
- **13.12.2026, Benchmark:** Der erste Versuch brach bei der CPU-Messung ab, weil die einmal geladenen Modelle auf der
  Grafikkarte blieben. Die CPU-Reserve wird deshalb in einem eigenen Prozess ohne sichtbare Grafikkarte gemessen
  (`--cpu-teil`, intern). Gemessen wurde auf dem Auswerte-PC, nicht auf dem Laptop am Stand; dort ist die CPU langsamer.
- **13.12.2026, Auswertung:** In der Untergruppen-Tabelle steht jetzt, welche Gruppen getestet wurden. Bei „Herkunft“
  erreichen nur zwei Gruppen n ≥ 6 („afrikanisch“, „ohne Angabe“); gemäß Abschnitt 6 wird nur zwischen diesen getestet,
  alle anderen sind beschreibend. Zahlen in den Tabellen mit Dezimalkomma.
