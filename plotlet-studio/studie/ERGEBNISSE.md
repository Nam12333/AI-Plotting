# Ergebnisse der Studie

Automatisch erzeugt von `studie/auswertung.py` nach dem vorab festgelegten Plan (`studie/README.md`). Kommazahlen mit Komma; KI = 95-%-Konfidenzintervall (Bootstrap, 10 000 Stichproben).

Zeichnungen: **696** erfolgreich, 0 ohne Ergebnis (z. B. kein Gesicht im gestörten Bild).

## 1 Überblick je Verfahren

| Verfahren | n | SFace (KI) | CLIP-L (KI) | Gesicht erkannt | Proportionsfehler NME (Median) | Plotzeit [min] | Hebungen | Überlappung |
|---|---|---|---|---|---|---|---|---|
| A Eine Linie | 48 | 0,255 (0,229–0,280) | 0,691 (0,679–0,704) | 35 % | 0,103 | 3,1 | 1 | 0,014 |
| B Stiftheben | 48 | 0,302 (0,279–0,326) | 0,706 (0,692–0,720) | 77 % | 0,094 | 3,7 | 89 | 0,011 |
| C B + lokale Suche | 48 | 0,294 (0,271–0,318) | 0,689 (0,675–0,704) | 77 % | 0,092 | 3,4 | 83 | 0,009 |
| D B + CLIPasso-Verfeinerung | 48 | 0,364 (0,342–0,384) | 0,754 (0,741–0,768) | 92 % | 0,105 | 4,0 | 89 | 0,013 |
| E Freie CLIPasso-Skizze | 48 | 0,236 (0,207–0,265) | 0,739 (0,724–0,754) | 88 % | 0,106 | 2,9 | 64 | 0,007 |

![SFace je Verfahren](abb/sface_verfahren.svg)

*Gesicht erkannt:* Anteil der Zeichnungen, in denen YuNet ein Gesicht an der richtigen Stelle findet. *NME:* mittlere Abweichung der fünf Gesichtspunkte geteilt durch den Augenabstand (nur erkannte Gesichter). *CLIP-L* kann D und E begünstigen, weil beide auf CLIP optimiert werden.

## 2 Identifikation unter allen Fotos

| Verfahren | Netz | Top-1 (KI) | Top-3 | Median-Rang |
|---|---|---|---|---|
| A Eine Linie | SFace | 40 % (25 %–54 %) | 60 % | 3 von 48 |
| A Eine Linie | CLIP-L | 17 % (6 %–27 %) | 46 % | 4 von 48 |
| B Stiftheben | SFace | 52 % (38 %–67 %) | 71 % | 1 von 48 |
| B Stiftheben | CLIP-L | 25 % (12 %–38 %) | 58 % | 2 von 48 |
| C B + lokale Suche | SFace | 46 % (31 %–60 %) | 67 % | 2 von 48 |
| C B + lokale Suche | CLIP-L | 27 % (15 %–40 %) | 54 % | 3 von 48 |
| D B + CLIPasso-Verfeinerung | SFace | 71 % (58 %–83 %) | 92 % | 1 von 48 |
| D B + CLIPasso-Verfeinerung | CLIP-L | 56 % (42 %–71 %) | 90 % | 1 von 48 |
| E Freie CLIPasso-Skizze | SFace | 40 % (27 %–54 %) | 73 % | 2 von 48 |
| E Freie CLIPasso-Skizze | CLIP-L | 44 % (29 %–58 %) | 79 % | 2 von 48 |

Zufall: Top-1 = 1/48.

## 3 Gepaarte Vergleiche gegen B (Stiftheben)

| Hypothese | Vergleich | n | Differenz SFace (KI) | besser bei | d_z | p (Wilcoxon) | p (Holm) | Ergebnis |
|---|---|---|---|---|---|---|---|---|
| H1 | A − B | 48 | -0,048 (-0,064 bis -0,031) | 8/48 | -0,81 | 1,2e-06 | 3,5e-06 | bestätigt |
| H2 | C − B | 48 | -0,008 (-0,017 bis 0,001) | 15/48 | -0,26 | 0,0099 | 0,0099 | äquivalent (KI in ±0,02) |
| H3 | D − B | 48 | 0,061 (0,042 bis 0,080) | 38/48 | 0,92 | 1,1e-07 | 4,5e-07 | bestätigt |
| H4 | E − B | 48 | -0,066 (-0,090 bis -0,043) | 11/48 | -0,80 | 1,5e-06 | 3,5e-06 | bestätigt |

- H2 Nebenbedingung Überlappung: C − B = -0,002 (-0,002 bis -0,002), p = 2e-09, kleiner bei 47/48.
- H2 Nebenbedingung Plotzeit: C − B = -0,299 (-0,357 bis -0,245), p = 3,6e-14, kleiner bei 47/48.

## 4 Punkte-Budget und Zielkonflikt mit der Plotzeit (H5)

| Budget | SFace (KI) | Plotzeit [min] |
|---|---|---|
| 1200 Punkte | 0,275 (0,246–0,303) | 2,9 |
| 2200 Punkte | 0,302 (0,278–0,326) | 3,7 |
| 3500 Punkte | 0,301 (0,279–0,322) | 4,2 |

3500 − 1200 Punkte: SFace 0,026 (0,008 bis 0,044), p = 0,0072.

![Ähnlichkeit gegen Plotzeit](abb/pareto.svg)

## 5 Streuung durch Zufall (Seeds)

- B Stiftheben: mittlere Standardabweichung über 3 Seeds je Person = 0,023 (n = 48 Personen).
- D CLIPasso-Verfeinerung: mittlere Standardabweichung über 3 Seeds je Person = 0,040 (n = 12 Personen).

## 6a Untergruppen (H6, explorativ) – B Stiftheben

| Merkmal | Gruppe | n | SFace (KI) | Test |
|---|---|---|---|---|
| Geschlecht | männlich | 24 | 0,301 (0,269–0,331) | Mann-Whitney p = 0,88 |
| Geschlecht | weiblich | 24 | 0,303 (0,267–0,340) |  |
| Alter | jung | 24 | 0,282 (0,251–0,312) | Kruskal-Wallis p = 0,17 – nur Gruppen mit n ≥ 6: jung, mittel, älter |
| Alter | mittel | 11 | 0,303 (0,244–0,360) |  |
| Alter | ohne Angabe | 2 | 0,318 (–––) |  |
| Alter | älter | 11 | 0,344 (0,300–0,386) |  |
| Herkunft (Prompt) | afrikanisch | 6 | 0,297 (0,213–0,378) | Mann-Whitney p = 0,98 – nur Gruppen mit n ≥ 6: afrikanisch, ohne Angabe |
| Herkunft (Prompt) | europäisch | 4 | 0,320 (0,285–0,355) |  |
| Herkunft (Prompt) | lateinamerikanisch | 5 | 0,241 (0,166–0,325) |  |
| Herkunft (Prompt) | nahöstlich | 4 | 0,335 (0,300–0,398) |  |
| Herkunft (Prompt) | ohne Angabe | 19 | 0,307 (0,270–0,345) |  |
| Herkunft (Prompt) | ostasiatisch | 5 | 0,274 (0,191–0,335) |  |
| Herkunft (Prompt) | südasiatisch | 5 | 0,339 (0,308–0,396) |  |
| Brille | ja | 6 | 0,318 (0,289–0,345) | Mann-Whitney p = 0,68 |
| Brille | nein | 42 | 0,300 (0,273–0,327) |  |
| Bart | ja | 4 | 0,332 (0,258–0,402) | kein Test (höchstens eine Gruppe mit n ≥ 6) |
| Bart | nein | 44 | 0,300 (0,275–0,325) |  |
| Licht | Büro hell | 12 | 0,347 (0,318–0,376) | Kruskal-Wallis p = 0,069 |
| Licht | Fensterlicht | 12 | 0,260 (0,215–0,301) |  |
| Licht | Lampe warm | 12 | 0,287 (0,237–0,340) |  |
| Licht | dunkel | 12 | 0,315 (0,268–0,362) |  |

![Untergruppen B](abb/gruppen_B.svg)

## 6b Untergruppen (H6, explorativ) – D B + CLIPasso-Verfeinerung

| Merkmal | Gruppe | n | SFace (KI) | Test |
|---|---|---|---|---|
| Geschlecht | männlich | 24 | 0,378 (0,350–0,406) | Mann-Whitney p = 0,36 |
| Geschlecht | weiblich | 24 | 0,349 (0,317–0,380) |  |
| Alter | jung | 24 | 0,349 (0,315–0,381) | Kruskal-Wallis p = 0,47 – nur Gruppen mit n ≥ 6: jung, mittel, älter |
| Alter | mittel | 11 | 0,379 (0,333–0,425) |  |
| Alter | ohne Angabe | 2 | 0,318 (–––) |  |
| Alter | älter | 11 | 0,389 (0,363–0,419) |  |
| Herkunft (Prompt) | afrikanisch | 6 | 0,358 (0,300–0,413) | Mann-Whitney p = 0,98 – nur Gruppen mit n ≥ 6: afrikanisch, ohne Angabe |
| Herkunft (Prompt) | europäisch | 4 | 0,410 (0,363–0,464) |  |
| Herkunft (Prompt) | lateinamerikanisch | 5 | 0,381 (0,335–0,419) |  |
| Herkunft (Prompt) | nahöstlich | 4 | 0,428 (0,402–0,450) |  |
| Herkunft (Prompt) | ohne Angabe | 19 | 0,354 (0,320–0,387) |  |
| Herkunft (Prompt) | ostasiatisch | 5 | 0,294 (0,210–0,365) |  |
| Herkunft (Prompt) | südasiatisch | 5 | 0,371 (0,317–0,424) |  |
| Brille | ja | 6 | 0,416 (0,377–0,457) | Mann-Whitney p = 0,084 |
| Brille | nein | 42 | 0,356 (0,333–0,379) |  |
| Bart | ja | 4 | 0,390 (0,333–0,446) | kein Test (höchstens eine Gruppe mit n ≥ 6) |
| Bart | nein | 44 | 0,361 (0,338–0,383) |  |
| Licht | Büro hell | 12 | 0,372 (0,336–0,407) | Kruskal-Wallis p = 0,38 |
| Licht | Fensterlicht | 12 | 0,354 (0,302–0,403) |  |
| Licht | Lampe warm | 12 | 0,334 (0,290–0,378) |  |
| Licht | dunkel | 12 | 0,394 (0,361–0,425) |  |

![Untergruppen D](abb/gruppen_D.svg)

## 7 Robustheit gegen Störungen im Eingangsbild (H7, explorativ, Verfahren B)

| Störung | gültig | kein Gesicht | SFace (KI) | Differenz zu sauber (KI) | p (Wilcoxon) |
|---|---|---|---|---|---|
| Unschärfe (σ = 3 px) | 48 | 0 | 0,286 (0,256–0,317) | -0,016 (-0,041 bis 0,005) | 0,49 |
| Dunkel (×0,35 + Rauschen) | 48 | 0 | 0,261 (0,235–0,287) | -0,041 (-0,063 bis -0,019) | 0,0011 |
| JPEG-Qualität 15 | 48 | 0 | 0,287 (0,262–0,311) | -0,015 (-0,030 bis -0,001) | 0,2 |
| Auflösung 256 px | 48 | 0 | 0,302 (0,276–0,327) | 0,000 (-0,014 bis 0,014) | 0,84 |
| Rauschen (σ = 20) | 48 | 0 | 0,281 (0,256–0,305) | -0,021 (-0,038 bis -0,005) | 0,014 |

![Störungen](abb/stoerungen.svg)

## 8 Rechenzeit (Benchmark ohne Last, 5 Gesichter)

| Verfahren | Median [s] | Min–Max [s] |
|---|---|---|
| A | 0,4 | 0,4–0,5 |
| B | 0,5 | 0,4–0,5 |
| C | 17,7 | 14,9–23,8 |
| D | 53,4 | 46,2–103,4 |
| E | 68,1 | 31,8–96,5 |
| B (CPU) | 2,7 | 2,6–2,8 |

