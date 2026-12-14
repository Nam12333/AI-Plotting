# Vergleich A / B / C

Postkarte (Standard der App: 145 × 88 mm Zeichenfläche), Stift 0.5 mm, 2200 Punkte, Seed 0, CPU. Schleife: höchstens 4000 Versuche bzw. 20 s, Plotzeit-Limit = Plotzeit des Entwurfs B.

Fehler: kleiner = besser (Tonwert auf 3/6 Stiftbreiten + zu dunkel + Überlappung, gewichtet nach Gesichtszonen). SFace: Ähnlichkeit Zeichnung ↔ Foto laut Gesichtserkennung, größer = besser, unabhängig von der Schleife.

## Mittelwerte

| Variante | Strecke (m) | Leerfahrt (m) | Hebungen | Plotzeit (min) | Rechenzeit CPU (s) | Fehler gesamt | Fehler Augen/Mund | davon Überlappung | SFace-Ähnlichkeit |
|---|---|---|---|---|---|---|---|---|---|
| A Eine Linie | 1.47 | 0.07 | 1 | 3.2 | 2.7 | 0.0468 | 0.0625 | 0.0129 | 0.216 |
| B Stiftheben | 1.21 | 0.37 | 96 | 4.0 | 2.8 | 0.0378 | 0.0666 | 0.0107 | 0.249 |
| C Stiftheben + Schleife | 1.13 | 0.33 | 89 | 3.7 | 21.9 | 0.0268 | 0.0578 | 0.0090 | 0.257 |

## Je Bild

| Bild | Variante | Strecke (m) | Leerfahrt (m) | Hebungen | Plotzeit (min) | Rechenzeit CPU (s) | Fehler gesamt | Fehler Augen/Mund | davon Überlappung | SFace-Ähnlichkeit |
|---|---|---|---|---|---|---|---|---|---|---|
| person_01 | A | 1.17 | 0.06 | 1 | 2.6 | 2.6 | 0.0800 | 0.1154 | 0.0099 | 0.291 |
| person_01 | B | 0.94 | 0.34 | 73 | 3.2 | 2.7 | 0.0568 | 0.1308 | 0.0075 | 0.321 |
| person_01 | C | 0.79 | 0.27 | 54 | 2.6 | 22.8 | 0.0355 | 0.1085 | 0.0069 | 0.326 |
| person_03 | A | 0.80 | 0.09 | 1 | 1.9 | 2.7 | 0.0362 | 0.0468 | 0.0122 | 0.273 |
| person_03 | B | 0.65 | 0.27 | 63 | 2.4 | 2.7 | 0.0280 | 0.0569 | 0.0112 | 0.248 |
| person_03 | C | 0.59 | 0.21 | 58 | 2.1 | 21.0 | 0.0207 | 0.0481 | 0.0096 | 0.254 |
| person_05 | A | 1.05 | 0.07 | 1 | 2.4 | 2.6 | 0.0331 | 0.0709 | 0.0171 | 0.165 |
| person_05 | B | 0.87 | 0.22 | 59 | 2.7 | 2.6 | 0.0240 | 0.0526 | 0.0156 | 0.181 |
| person_05 | C | 0.78 | 0.19 | 51 | 2.4 | 20.2 | 0.0148 | 0.0370 | 0.0109 | 0.193 |
| person_09 | A | 2.96 | 0.05 | 1 | 6.3 | 2.8 | 0.0607 | 0.0901 | 0.0137 | 0.117 |
| person_09 | B | 2.49 | 0.73 | 228 | 8.3 | 3.0 | 0.0632 | 0.1258 | 0.0101 | 0.146 |
| person_09 | C | 2.49 | 0.71 | 219 | 8.2 | 23.1 | 0.0517 | 0.1173 | 0.0100 | 0.183 |
| person_12 | A | 0.86 | 0.08 | 1 | 2.0 | 2.6 | 0.0307 | 0.0458 | 0.0151 | 0.228 |
| person_12 | B | 0.70 | 0.21 | 46 | 2.2 | 2.7 | 0.0238 | 0.0341 | 0.0116 | 0.270 |
| person_12 | C | 0.59 | 0.19 | 44 | 2.0 | 20.2 | 0.0144 | 0.0305 | 0.0090 | 0.297 |
| person_20 | A | 1.49 | 0.05 | 1 | 3.2 | 2.7 | 0.0320 | 0.0253 | 0.0123 | 0.190 |
| person_20 | B | 1.21 | 0.38 | 100 | 4.0 | 2.7 | 0.0234 | 0.0256 | 0.0105 | 0.275 |
| person_20 | C | 1.18 | 0.37 | 97 | 3.9 | 23.2 | 0.0168 | 0.0266 | 0.0099 | 0.244 |
| astronaut | A | 1.93 | 0.09 | 1 | 4.2 | 2.9 | 0.0547 | 0.0434 | 0.0101 | 0.246 |
| astronaut | B | 1.59 | 0.44 | 104 | 5.0 | 2.9 | 0.0454 | 0.0403 | 0.0082 | 0.302 |
| astronaut | C | 1.52 | 0.39 | 102 | 4.7 | 23.0 | 0.0341 | 0.0370 | 0.0072 | 0.303 |

Bilder: `vergleich_<bild>.png` (Vorlage | A | B | C in echter Stiftbreite). Rohdaten: `messwerte.csv`.
