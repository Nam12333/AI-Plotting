# Machbarkeitstest: Identitätsziel (ArcFace) für CLIPasso aus Entwurf

Stand 14.12.2026. Kein Teil der vorregistrierten Studie; Vorversuch für eine mögliche Bachelorarbeit.

## Frage

Wird ein Stiftporträt für ein **unabhängiges** Gesichtserkennungsnetz (SFace) erkennbarer, wenn CLIPasso zusätzlich
auf ein **anderes** Gesichtserkennungsnetz (ArcFace) optimiert? Oder lernt die Zeichnung nur, ArcFace zu gefallen?

## Aufbau

- Verfahren D der Studie (CLIPasso aus dem Stiftheben-Entwurf, 64 Striche, bis 2000 Schritte, Seed 0, Postkarte).
- Neu, optional in `ki/clipasso.py` (`id_w`, Standard 0 = bisheriges Verhalten): Verlust `id_w × (1 − Kosinus)` der
  ArcFace-Merkmale von Zeichnung und Foto. Beide werden über die fünf Gesichtspunkte des Fotos auf den
  112-px-Ausschnitt ausgerichtet (wie SFace bei der Bewertung), die Zeichnung leicht weichgezeichnet und über zwei
  kleine Verschiebungen gemittelt. Gerechnet auf der Gesichtsansicht von CLIPasso.
- Optimierungsnetz: ViT-Ti/8 mit ArcFace-Verlust auf MS1MV3
  ([gaunernst/vit_tiny_patch8_112.arcface_ms1mv3](https://huggingface.co/gaunernst/vit_tiny_patch8_112.arcface_ms1mv3),
  22 MB, LFW 99,67 %; Lizenz auf der Modellseite nicht angegeben, Trainingsdaten nur für Forschung).
- Bewertung wie in der Studie: SFace-Kosinus zum Foto, Rang unter den 48 Fotos der Studie, CLIP ViT-L/14, Plotzeit.
- Gesichter: person_00 bis person_04 (die ersten fünf, vorher festgelegt). Gewichte 0, 0,25 und 1,0.
- CLIPasso ist auf der Grafikkarte nicht bitgenau wiederholbar (gleicher Seed, andere Schrittzahl). Deshalb wurden
  0 und 0,25 zweimal gerechnet; die Differenz zweier Läufe zeigt das Rauschen.

Skript: `studie/machbarkeit_identitaet.py`, Rohdaten und Bilder in `studie/ergebnisse/machbarkeit/` (nicht im Repository).

## Ergebnisse (5 Gesichter)

| Gewicht | Lauf | SFace (Mittel) | Rang 1 | ArcFace (fertige Zeichnung) | CLIP-L | Plotzeit | Rechenzeit |
|---|---|---|---|---|---|---|---|
| 0 (= D) | 1 | 0,320 | 3/5 | 0,221 | 0,742 | 4,17 min | 76 s |
| 0 (= D) | 2 | 0,343 | 4/5 | 0,180 | 0,741 | 4,23 min | 78 s |
| 0,25 | 1 | 0,394 | 5/5 | 0,269 | 0,725 | 4,25 min | 106 s |
| 0,25 | 2 | 0,397 | 5/5 | 0,280 | 0,722 | 4,24 min | 109 s |
| 1,0 | 1 | 0,375 | 4/5 | 0,323 | 0,719 | 4,33 min | 96 s |

- **Gewicht 0,25 gegen 0, je Gesicht über beide Läufe gemittelt:** +0,100, +0,071, +0,011, +0,095, +0,040;
  Mittel **+0,063** (Standardfehler 0,017). In 9 von 10 Paaren ist die Zeichnung mit Identitätsziel ähnlicher.
- **Rauschen** zwischen zwei Läufen ohne Ziel: Standardabweichung 0,037 je Gesicht, also etwa so groß wie die
  Seed-Streuung der Studie (0,040). Der Effekt liegt deutlich darüber, aber nur bei fünf Gesichtern.
- Zum Vergleich: CLIPasso aus Entwurf brachte in der Studie gegenüber Stiftheben +0,061. Das Identitätsziel
  bringt auf diesen fünf Gesichtern noch einmal etwa so viel.
- **Stärkeres Gewicht ist nicht besser:** Bei 1,0 steigt ArcFace weiter (0,323), SFace aber weniger als bei 0,25.
  Das ist das erwartete Muster „Optimieren auf das Prüfnetz“.
- **Lücke zwischen Optimierung und fertiger Zeichnung:** Während der Optimierung erreicht ArcFace auf dem weichen
  224-px-Bild Kosinuswerte um 0,7 bis 0,9, auf der fertigen Zeichnung in echter Stiftbreite nur etwa 0,27. Ein
  großer Teil dessen, was die Optimierung „lernt“, überträgt sich nicht auf die gedruckte Karte.
- CLIP-L sinkt leicht (0,742 → 0,724), Plotzeit und Strichzahl bleiben praktisch gleich, Rechenzeit +30 s.
- Bild: Mit Identitätsziel wandern mehr Striche ins Gesicht (Falten, Schatten an Augen und Nase); bei Gewicht 1,0
  vereinzelt unruhige Linien auf den Wangen.

## Einordnung

- Tendenz positiv und über dem Rauschen, aber **kein Beleg**: fünf Gesichter, die schon bei der Entwicklung
  verwendet wurden, ein Seed, zwei Läufe.
- SFace und ArcFace sind verschiedene Netze, aber beide Gesichtserkennungsnetze für Fotos. Ob der Gewinn bei
  Menschen ankommt, muss eine Bewertung mit Menschen zeigen.
- Für eine Hauptuntersuchung nötig: neue Testgesichter, mehrere Seeds, vorab festgelegtes Gewicht, zweites
  unabhängiges Bewertungsnetz und eine Studie mit Menschen.
