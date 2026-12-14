# Experiment: CLIPasso (nachgebaut, ohne diffvg)

Höchstens 2000 Schritte je Skizze. Gleiche Bilder, Karte, Stift und Vorlage wie in `vergleich/ERGEBNISSE.md`. B = Porträt mit Stiftheben (Rechenzeit siehe dort). Rechenzeit einschließlich Zuschnitt, Freistellen und (bei „Aus Entwurf“) dem Entwurf selbst.

## Mittelwerte

| Variante | Strecke (m) | Leerfahrt (m) | Hebungen | Plotzeit (min) | Rechenzeit NVIDIA GeForce RTX 4070 Ti (s) | Schritte | Fehler gesamt | Fehler Augen/Mund | davon Überlappung | SFace-Ähnlichkeit |
|---|---|---|---|---|---|---|---|---|---|---|
| B | 1.21 | 0.37 | 98 | 4.0 | – | – | 0.0376 | 0.0643 | 0.0105 | 0.259 |
| Paper | 1.43 | 0.30 | 64 | 4.1 | 223.1 | 2000 | 0.1594 | 0.0704 | 0.0182 | 0.154 |
| Schnell | 0.81 | 0.31 | 64 | 2.8 | 178.7 | 729 | 0.1042 | 0.0903 | 0.0058 | 0.153 |
| Aus Entwurf | 1.61 | 0.37 | 98 | 4.9 | 170.7 | 925 | 0.0728 | 0.0870 | 0.0193 | 0.337 |

## SFace je Bild

| Bild | B | Paper | Schnell | Aus Entwurf |
|---|---|---|---|---|
| person_01 | 0.352 | 0.305 | 0.200 | 0.366 |
| person_03 | 0.227 | 0.084 | 0.206 | 0.314 |
| person_05 | 0.184 | 0.175 | 0.173 | 0.314 |
| person_09 | 0.193 | 0.044 | 0.021 | 0.321 |
| person_12 | 0.267 | 0.136 | 0.194 | 0.245 |
| person_20 | 0.246 | 0.181 | 0.103 | 0.362 |
| astronaut | 0.347 | 0.150 | 0.172 | 0.438 |

Bilder: `clipasso_<bild>.png` (Vorlage | B | Paper | Schnell | Aus Entwurf). Rohdaten: `clipasso_messwerte.csv`.
