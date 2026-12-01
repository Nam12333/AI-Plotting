# Experiment: CLIPasso (nachgebaut, ohne diffvg)

2000 Schritte je Skizze, Striche: 32, 64. Gleiche Bilder, Karte, Stift und Vorlage wie in `vergleich/ERGEBNISSE.md`; B = Entwurf mit Stiftheben (Rechenzeit dort, hier nicht gemessen).

| Variante | Strecke (m) | Leerfahrt (m) | Hebungen | Plotzeit (min) | Rechenzeit NVIDIA GeForce RTX 4070 Ti (s) | Fehler gesamt | Fehler Augen/Mund | davon Überlappung | SFace-Ähnlichkeit |
|---|---|---|---|---|---|---|---|---|---|
| B | 1.21 | 0.37 | 98 | 4.0 | – | 0.0376 | 0.0643 | 0.0105 | 0.259 |
| CLIPasso 32 | 0.75 | 0.24 | 32 | 2.3 | 152.8 | 0.1348 | 0.1361 | 0.0049 | 0.137 |
| CLIPasso 64 | 1.43 | 0.30 | 64 | 4.1 | 200.0 | 0.1841 | 0.0873 | 0.0201 | 0.192 |

Bilder: `clipasso_<bild>.png` (Vorlage | B | CLIPasso). Rohdaten: `clipasso_messwerte.csv`.

**Auf der CPU** (gemessen mit `--cpu-probe 10`): 3,5 s je Schritt bei 32 Strichen, 4,3 s bei 64 Strichen, also etwa 2 bis 2,5 Stunden je Skizze mit 2000 Schritten.

**Einschätzung:** Die Skizzen haben Gestik und wirken locker, mit 64 Strichen sind Brille und Bart oft gut getroffen. Fürs Plotten und die Wiedererkennbarkeit sind sie aber schwächer als B. Die SFace-Ähnlichkeit liegt im Mittel bei 0,19 statt 0,26, ist nur bei 2 von 7 Bildern höher und versagt bei person_09 ganz (−0,03). In dunklen Bereichen (Bart, Schultern) entstehen Strichknäuel, die mit echtem Stift zu Flecken verlaufen; die Überlappung ist bei 64 Strichen doppelt so hoch wie bei B. Haare werden oft nur umrissen. Dazu kommen 2,5 bis 3,3 Minuten Rechenzeit auf einer starken Grafikkarte. Der hohe „Fehler gesamt“ kommt vor allem daher, dass CLIPasso den Fototon nicht nachbildet; das ist bei diesem Stil kein Mangel an sich. Das Original steht unter CC BY-NC-SA 4.0 (nur nichtkommerziell); dieser Nachbau übernimmt keinen Code daraus.
