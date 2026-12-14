"""Auswertung der Studie nach dem vorab festgelegten Plan (studie/README.md, Abschnitt 6).

Liest ergebnisse/roh.csv und ergebnisse/merkmale/, schreibt studie/ERGEBNISSE.md und Diagramme nach studie/abb/.
Aufruf (aus plotlet-studio):  ki\\.venv\\Scripts\\python studie\\auswertung.py"""
import csv
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
from scipy import stats

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = HERE / "ergebnisse"
ABB = HERE / "abb"
RNG = np.random.default_rng(0)
NBOOT = 10_000

METHODS = [("A", "Eine Linie", ("A", "2200", "0")), ("B", "Stiftheben", ("B", "2200", "0")),
           ("C", "B + lokale Suche", ("C", "2200", "0")), ("D", "B + CLIPasso-Verfeinerung", ("D", "2200", "0")),
           ("E", "Freie CLIPasso-Skizze", ("E", "64", "0"))]
LABEL = {k: n for k, n, _ in METHODS}
DEGRADATIONS_DE = {"unschaerfe": "Unschärfe (σ = 3 px)", "dunkel": "Dunkel (×0,35 + Rauschen)", "jpeg": "JPEG-Qualität 15",
                   "aufloesung": "Auflösung 256 px", "rauschen": "Rauschen (σ = 20)"}


# --------------------------------------------------------------------------- Daten

def load():
    with open(OUT / "roh.csv", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    return rows


def value(rows, var, n, seed, cond="sauber", field="sface"):
    """{idx: Wert} für eine Bedingung (nur erfolgreiche Zeilen)."""
    out = {}
    for r in rows:
        if (r["variante"], r["punkte"], r["seed"], r["bedingung"]) == (var, n, seed, cond) and r["status"] == "ok" and r[field] != "":
            out[int(r["idx"])] = float(r[field])
    return out


def attributes():
    """Merkmale laut Prompt (docs/auswertung/evaluate.py), ohne das Skript auszuführen."""
    src = (ROOT / "docs" / "auswertung" / "evaluate.py").read_text(encoding="utf-8")
    ns = {}
    start, end = src.index("PEOPLE = ["), src.index("CONFIGS = [")
    exec(src[start:end], ns)                                       # nur Listen-Definitionen (eigener Code)
    people, light = ns["PEOPLE"], ns["LIGHT"]
    attrs = []
    for i, p in enumerate(people):
        p = p.lower()
        gender = "weiblich" if any(w in p for w in ("woman", "girl")) else "männlich" if any(w in p for w in ("man", "boy")) else "?"
        age = ("jung" if any(w in p for w in ("teenage", "young", "girl")) else
               "mittel" if any(w in p for w in ("middle aged", "forties")) else
               "älter" if any(w in p for w in ("elderly", "older")) else "ohne Angabe")
        origin = next((lab for key, lab in (("east asian", "ostasiatisch"), ("south asian", "südasiatisch"), ("african", "afrikanisch"),
                                            ("black", "afrikanisch"), ("latino", "lateinamerikanisch"), ("middle eastern", "nahöstlich"),
                                            ("european", "europäisch")) if key in p), "ohne Angabe")
        attrs.append({"Geschlecht": gender, "Alter": age, "Herkunft (Prompt)": origin,
                      "Brille": "ja" if "glasses" in p else "nein",
                      "Bart": "ja" if any(w in p for w in ("beard", "goatee", "stubble", "mustache")) else "nein",
                      "Licht": {"soft window light": "Fensterlicht", "dim room light": "dunkel", "bright office light": "Büro hell",
                                "warm lamp light": "Lampe warm"}[light[i % 4]]})
    return attrs


# --------------------------------------------------------------------------- Statistik

def de(x, f):
    """Zahl mit deutschem Dezimalkomma."""
    return format(x, f).replace(".", ",")


def boot_ci(x, fn=np.mean):
    x = np.asarray(x, float)
    if len(x) < 2:
        return (float("nan"), float("nan"))
    idx = RNG.integers(0, len(x), size=(NBOOT, len(x)))
    b = np.array([fn(x[i]) for i in idx]) if fn is not np.mean else x[idx].mean(1)
    return float(np.percentile(b, 2.5)), float(np.percentile(b, 97.5))


def paired(a, b):
    """Gepaarter Vergleich b − a über gemeinsame Personen."""
    ids = sorted(set(a) & set(b))
    d = np.array([b[i] - a[i] for i in ids])
    if len(d) < 3:
        return None
    lo, hi = boot_ci(d)
    p = stats.wilcoxon(d).pvalue if np.any(d != 0) else 1.0
    dz = d.mean() / d.std(ddof=1) if d.std(ddof=1) > 0 else float("nan")
    return {"n": len(d), "diff": d.mean(), "lo": lo, "hi": hi, "p": p, "dz": dz, "better": int((d > 0).sum())}


def holm(ps):
    order = np.argsort(ps)
    adj = np.empty(len(ps))
    m, run = len(ps), 0.0
    for k, i in enumerate(order):
        run = max(run, min(1.0, (m - k) * ps[i]))
        adj[i] = run
    return adj


def identification(var, n, seed, kind="sface"):
    """Rang der richtigen Person unter allen Fotos (1 = erkannt)."""
    photos = {}
    for f in OUT.glob("merkmale/foto_*.npz"):
        photos[int(f.stem.split("_")[1])] = np.load(f)[kind]
    ids = sorted(photos)
    P = np.stack([photos[i] / np.linalg.norm(photos[i]) for i in ids])
    ranks = {}
    for i in ids:
        f = OUT / "merkmale" / f"{i:02d}_{var}_{n}_{seed}_sauber.npz"
        if not f.exists():
            continue
        v = np.load(f)[kind]
        v = v / np.linalg.norm(v)
        sims = P @ v
        ranks[i] = int((sims > sims[ids.index(i)]).sum()) + 1
    return ranks, len(ids)


# --------------------------------------------------------------------------- SVG-Diagramme

def _svg(w, h, body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" font-family="Segoe UI, Arial, sans-serif">'
            f'<rect width="{w}" height="{h}" fill="#fff"/>{body}</svg>')


def fig_dots(data, path, title, xlab):
    """Punktwolke je Verfahren mit Mittelwert und 95-%-KI (waagerecht)."""
    W, rowh, left = 760, 54, 230
    H = 60 + rowh * len(data) + 40
    allv = [v for _, vals in data for v in vals]
    lo, hi = min(allv), max(allv)
    pad = (hi - lo) * 0.08 + 1e-6
    lo, hi = lo - pad, hi + pad
    X = lambda v: left + (v - lo) / (hi - lo) * (W - left - 30)
    body = f'<text x="10" y="24" font-size="17" font-weight="700" fill="#14223d">{title}</text>'
    for t in np.linspace(lo, hi, 6):
        body += f'<line x1="{X(t):.1f}" y1="40" x2="{X(t):.1f}" y2="{H - 40}" stroke="#e3e6ec"/>'
        body += f'<text x="{X(t):.1f}" y="{H - 22}" font-size="13" text-anchor="middle" fill="#5a6273">{t:.2f}</text>'
    body += f'<text x="{(left + W) / 2:.0f}" y="{H - 4}" font-size="13" text-anchor="middle" fill="#5a6273">{xlab}</text>'
    for k, (name, vals) in enumerate(data):
        y = 60 + k * rowh + rowh / 2
        body += f'<text x="{left - 12}" y="{y + 5:.0f}" font-size="15" text-anchor="end" fill="#1c2230">{name}</text>'
        jit = np.random.default_rng(k).uniform(-10, 10, len(vals))
        for v, j in zip(vals, jit):
            body += f'<circle cx="{X(v):.1f}" cy="{y + j:.1f}" r="3" fill="#9aa3b4" fill-opacity=".55"/>'
        m = float(np.mean(vals))
        a, b = boot_ci(vals)
        body += f'<line x1="{X(a):.1f}" y1="{y:.1f}" x2="{X(b):.1f}" y2="{y:.1f}" stroke="#2452c9" stroke-width="4"/>'
        body += f'<circle cx="{X(m):.1f}" cy="{y:.1f}" r="7" fill="#2452c9" stroke="#fff" stroke-width="2"/>'
    path.write_text(_svg(W, H, body), encoding="utf-8")


def fig_pareto(points, path):
    """Plotzeit (x) gegen Ähnlichkeit (y), Mittelwerte mit KI."""
    W, H, L, B, T = 720, 460, 70, 60, 40
    xs = [p[1] for p in points] + [p[2][0] for p in points] + [p[2][1] for p in points]
    ys = [p[3] for p in points] + [p[4][0] for p in points] + [p[4][1] for p in points]
    x0, x1 = min(xs) - 0.3, max(xs) + 0.3
    y0, y1 = min(ys) - 0.02, max(ys) + 0.02
    X = lambda v: L + (v - x0) / (x1 - x0) * (W - L - 30)
    Y = lambda v: H - B - (v - y0) / (y1 - y0) * (H - B - T)
    body = '<text x="10" y="24" font-size="17" font-weight="700" fill="#14223d">Ähnlichkeit gegen Plotzeit (Mittel, 95-%-KI)</text>'
    for t in np.linspace(x0, x1, 6):
        body += f'<line x1="{X(t):.1f}" y1="{T}" x2="{X(t):.1f}" y2="{H - B}" stroke="#e3e6ec"/><text x="{X(t):.1f}" y="{H - B + 20}" font-size="13" text-anchor="middle" fill="#5a6273">{t:.1f}</text>'
    for t in np.linspace(y0, y1, 6):
        body += f'<line x1="{L}" y1="{Y(t):.1f}" x2="{W - 30}" y2="{Y(t):.1f}" stroke="#e3e6ec"/><text x="{L - 8}" y="{Y(t) + 4:.1f}" font-size="13" text-anchor="end" fill="#5a6273">{t:.2f}</text>'
    body += f'<text x="{(L + W) / 2:.0f}" y="{H - 14}" font-size="14" text-anchor="middle" fill="#5a6273">Plotzeit [min]</text>'
    body += f'<text x="16" y="{(T + H - B) / 2:.0f}" font-size="14" fill="#5a6273" transform="rotate(-90 16 {(T + H - B) / 2:.0f})" text-anchor="middle">SFace-Ähnlichkeit</text>'
    for name, x, (xa, xb), y, (ya, yb), col in points:
        body += f'<line x1="{X(xa):.1f}" y1="{Y(y):.1f}" x2="{X(xb):.1f}" y2="{Y(y):.1f}" stroke="{col}" stroke-width="2"/>'
        body += f'<line x1="{X(x):.1f}" y1="{Y(ya):.1f}" x2="{X(x):.1f}" y2="{Y(yb):.1f}" stroke="{col}" stroke-width="2"/>'
        body += f'<circle cx="{X(x):.1f}" cy="{Y(y):.1f}" r="7" fill="{col}"/><text x="{X(x) + 10:.1f}" y="{Y(y) - 9:.1f}" font-size="14" fill="#1c2230">{name}</text>'
    path.write_text(_svg(W, H, body), encoding="utf-8")


def fig_forest(groups, path, title):
    """Gruppenmittel mit KI (für Untergruppen und Störungen)."""
    W, rowh, left = 760, 32, 300
    H = 50 + rowh * len(groups) + 40
    vals = [g[1] for g in groups if g[1] == g[1]] + [g[2] for g in groups if g[2] == g[2]] + [g[3] for g in groups if g[3] == g[3]]
    lo, hi = min(vals), max(vals)
    pad = (hi - lo) * 0.1 + 1e-6
    lo, hi = lo - pad, hi + pad
    X = lambda v: left + (v - lo) / (hi - lo) * (W - left - 30)
    body = f'<text x="10" y="24" font-size="17" font-weight="700" fill="#14223d">{title}</text>'
    for t in np.linspace(lo, hi, 6):
        body += f'<line x1="{X(t):.1f}" y1="40" x2="{X(t):.1f}" y2="{H - 34}" stroke="#e3e6ec"/><text x="{X(t):.1f}" y="{H - 16}" font-size="13" text-anchor="middle" fill="#5a6273">{t:.2f}</text>'
    for k, (name, m, a, b, head) in enumerate(groups):
        y = 50 + k * rowh + rowh / 2
        weight = "700" if head else "400"
        body += f'<text x="{left - 12}" y="{y + 5:.0f}" font-size="14" font-weight="{weight}" text-anchor="end" fill="#1c2230">{name}</text>'
        if m == m:
            if a == a:
                body += f'<line x1="{X(a):.1f}" y1="{y:.1f}" x2="{X(b):.1f}" y2="{y:.1f}" stroke="#2452c9" stroke-width="3"/>'
            body += f'<circle cx="{X(m):.1f}" cy="{y:.1f}" r="5.5" fill="#2452c9"/>'
    path.write_text(_svg(W, H, body), encoding="utf-8")


# --------------------------------------------------------------------------- Bericht

def f3(v):
    return "–" if v != v else f"{v:.3f}".replace(".", ",")


def pct(v):
    return "–" if v != v else f"{100 * v:.0f} %"


def main():
    rows = load()
    ABB.mkdir(exist_ok=True)
    L = ["# Ergebnisse der Studie", "",
         "Automatisch erzeugt von `studie/auswertung.py` nach dem vorab festgelegten Plan (`studie/README.md`). "
         "Kommazahlen mit Komma; KI = 95-%-Konfidenzintervall (Bootstrap, 10 000 Stichproben).", ""]
    n_ok = sum(r["status"] == "ok" for r in rows)
    n_fail = sum(r["status"] != "ok" for r in rows)
    L += [f"Zeichnungen: **{n_ok}** erfolgreich, {n_fail} ohne Ergebnis (z. B. kein Gesicht im gestörten Bild).", ""]

    # ---- 1 Überblick je Verfahren
    data = {k: value(rows, *key) for k, _, key in METHODS}
    L += ["## 1 Überblick je Verfahren", "",
          "| Verfahren | n | SFace (KI) | CLIP-L (KI) | Gesicht erkannt | Proportionsfehler NME (Median) | Plotzeit [min] | Hebungen | Überlappung |",
          "|---|---|---|---|---|---|---|---|---|"]
    dots = []
    for k, name, key in METHODS:
        s = data[k]
        if not s:
            continue
        c = value(rows, *key, field="clipl")
        yn = value(rows, *key, field="yunet")
        nme = value(rows, *key, field="nme")
        pt = value(rows, *key, field="plotzeit_min")
        hb = value(rows, *key, field="hebungen")
        ov = value(rows, *key, field="ueberlappung")
        sa, sb = boot_ci(list(s.values()))
        ca, cb = boot_ci(list(c.values())) if c else (float("nan"),) * 2
        L.append(f"| {k} {name} | {len(s)} | {f3(np.mean(list(s.values())))} ({f3(sa)}–{f3(sb)}) | "
                 f"{f3(np.mean(list(c.values())) if c else float('nan'))} ({f3(ca)}–{f3(cb)}) | "
                 f"{pct(np.mean(list(yn.values())) if yn else float('nan'))} | "
                 f"{f3(np.median(list(nme.values())) if nme else float('nan'))} | "
                 f"{de(np.mean(list(pt.values())), '.1f')} | {de(np.mean(list(hb.values())), '.0f')} | "
                 f"{f3(np.mean(list(ov.values())) if ov else float('nan'))} |")
        dots.append((f"{k} {name}", list(s.values())))
    if dots:
        fig_dots(dots, ABB / "sface_verfahren.svg", "SFace-Ähnlichkeit je Verfahren (Punkte = Personen, Mittel ± 95-%-KI)", "Kosinus-Ähnlichkeit Zeichnung ↔ Foto")
        L += ["", "![SFace je Verfahren](abb/sface_verfahren.svg)", ""]
    L += ["*Gesicht erkannt:* Anteil der Zeichnungen, in denen YuNet ein Gesicht an der richtigen Stelle findet. "
          "*NME:* mittlere Abweichung der fünf Gesichtspunkte geteilt durch den Augenabstand (nur erkannte Gesichter). "
          "*CLIP-L* kann D und E begünstigen, weil beide auf CLIP optimiert werden.", ""]

    # ---- 2 Identifikation
    L += ["## 2 Identifikation unter allen Fotos", "", "| Verfahren | Netz | Top-1 (KI) | Top-3 | Median-Rang |", "|---|---|---|---|---|"]
    n_photos = 48
    for k, name, (var, n, seed) in METHODS:
        for kind, lab in (("sface", "SFace"), ("clip", "CLIP-L")):
            ranks, n_photos = identification(var, n, seed, kind)
            if not ranks:
                continue
            r = np.array(list(ranks.values()))
            a, b = boot_ci((r == 1).astype(float))
            L.append(f"| {k} {name} | {lab} | {pct((r == 1).mean())} ({pct(a)}–{pct(b)}) | {pct((r <= 3).mean())} | {de(np.median(r), '.0f')} von {n_photos} |")
    L += ["", f"Zufall: Top-1 = 1/{n_photos}.", ""]

    # ---- 3 Hypothesentests gegen B
    B = data.get("B", {})
    tests = []
    for k, hyp in (("A", "H1"), ("C", "H2"), ("D", "H3"), ("E", "H4")):
        if data.get(k) and B:
            t = paired(B, data[k])
            if t:
                tests.append((k, hyp, t))
    if tests:
        adj = holm([t["p"] for _, _, t in tests])
        L += ["## 3 Gepaarte Vergleiche gegen B (Stiftheben)", "",
              "| Hypothese | Vergleich | n | Differenz SFace (KI) | besser bei | d_z | p (Wilcoxon) | p (Holm) | Ergebnis |",
              "|---|---|---|---|---|---|---|---|---|"]
        for (k, hyp, t), pa in zip(tests, adj):
            if hyp == "H2":
                verdict = "äquivalent (KI in ±0,02)" if -0.02 <= t["lo"] and t["hi"] <= 0.02 else "nicht äquivalent"
            elif hyp == "H1":
                verdict = "bestätigt" if pa < 0.05 and t["diff"] < 0 else "nicht bestätigt"     # Differenz A − B < 0 heißt B besser
            elif hyp == "H3":
                verdict = "bestätigt" if pa < 0.05 and t["diff"] > 0 else "nicht bestätigt"
            else:
                verdict = "bestätigt" if pa < 0.05 and t["diff"] < 0 else "nicht bestätigt"
            L.append(f"| {hyp} | {k} − B | {t['n']} | {f3(t['diff'])} ({f3(t['lo'])} bis {f3(t['hi'])}) | {t['better']}/{t['n']} | "
                     f"{de(t['dz'], '.2f')} | {de(t['p'], '.2g')} | {de(pa, '.2g')} | {verdict} |")
        L.append("")
        # H2 Nebenbedingungen: Überlappung und Plotzeit
        for field, lab in (("ueberlappung", "Überlappung"), ("plotzeit_min", "Plotzeit")):
            t = paired(value(rows, "B", "2200", "0", field=field), value(rows, "C", "2200", "0", field=field))
            if t:
                L.append(f"- H2 Nebenbedingung {lab}: C − B = {f3(t['diff'])} ({f3(t['lo'])} bis {f3(t['hi'])}), "
                         f"p = {de(t['p'], '.2g')}, kleiner bei {t['n'] - t['better']}/{t['n']}.")
        L.append("")

    # ---- 4 Punkte-Budget (H5) und Pareto
    bud = {n: value(rows, "B", n, "0") for n in ("1200", "2200", "3500")}
    if all(bud.values()):
        L += ["## 4 Punkte-Budget und Zielkonflikt mit der Plotzeit (H5)", "", "| Budget | SFace (KI) | Plotzeit [min] |", "|---|---|---|"]
        for n, s in bud.items():
            pt = value(rows, "B", n, "0", field="plotzeit_min")
            a, b = boot_ci(list(s.values()))
            L.append(f"| {n} Punkte | {f3(np.mean(list(s.values())))} ({f3(a)}–{f3(b)}) | {de(np.mean(list(pt.values())), '.1f')} |")
        t = paired(bud["1200"], bud["3500"])
        if t:
            L += ["", f"3500 − 1200 Punkte: SFace {f3(t['diff'])} ({f3(t['lo'])} bis {f3(t['hi'])}), p = {de(t['p'], '.2g')}.", ""]
        pts = []
        cols = {"A": "#9aa3b4", "B1200": "#8ea6e6", "B2200": "#2452c9", "B3500": "#14223d", "C": "#4f86f7", "D": "#b4532a", "E": "#e0a07f"}
        cand = [("A", "A", "2200", "0"), ("B1200", "B", "1200", "0"), ("B2200", "B", "2200", "0"), ("B3500", "B", "3500", "0"),
                ("C", "C", "2200", "0"), ("D", "D", "2200", "0"), ("E", "E", "64", "0")]
        for lab, var, n, seed in cand:
            s, pt = value(rows, var, n, seed), value(rows, var, n, seed, field="plotzeit_min")
            if s and pt:
                pts.append((lab, np.mean(list(pt.values())), boot_ci(list(pt.values())), np.mean(list(s.values())),
                            boot_ci(list(s.values())), cols[lab]))
        fig_pareto(pts, ABB / "pareto.svg")
        L += ["![Ähnlichkeit gegen Plotzeit](abb/pareto.svg)", ""]

    # ---- 5 Seeds
    L += ["## 5 Streuung durch Zufall (Seeds)", ""]
    for var, n, lab in (("B", "2200", "B Stiftheben"), ("D", "2200", "D CLIPasso-Verfeinerung")):
        per = defaultdict(list)
        for seed in ("0", "1", "2"):
            for i, v in value(rows, var, n, seed).items():
                per[i].append(v)
        sds = [np.std(v, ddof=1) for v in per.values() if len(v) == 3]
        if sds:
            L.append(f"- {lab}: mittlere Standardabweichung über 3 Seeds je Person = {f3(np.mean(sds))} (n = {len(sds)} Personen).")
    L.append("")

    # ---- 6 Untergruppen (H6)
    attrs = attributes()
    for k in ("B", "D"):
        s = data.get(k)
        if not s:
            continue
        L += [f"## 6{'a' if k == 'B' else 'b'} Untergruppen (H6, explorativ) – {k} {LABEL[k]}", "",
              "| Merkmal | Gruppe | n | SFace (KI) | Test |", "|---|---|---|---|---|"]
        forest = []
        for attr in attrs[0]:
            groups = defaultdict(list)
            for i, v in s.items():
                groups[attrs[i][attr]].append(v)
            names = sorted(g for g, v in groups.items() if len(v) >= 6)
            usable = [groups[g] for g in names]
            test = ""
            if len(usable) == 2:
                test = f"Mann-Whitney p = {de(stats.mannwhitneyu(*usable).pvalue, '.2g')}"
            elif len(usable) > 2:
                test = f"Kruskal-Wallis p = {de(stats.kruskal(*usable).pvalue, '.2g')}"
            else:
                test = "kein Test (höchstens eine Gruppe mit n ≥ 6)"
            if 2 <= len(usable) < len(groups):
                test += " – nur Gruppen mit n ≥ 6: " + ", ".join(names)
            forest.append((attr, float("nan"), float("nan"), float("nan"), True))
            for g, vals in sorted(groups.items()):
                a, b = boot_ci(vals) if len(vals) >= 3 else (float("nan"),) * 2
                L.append(f"| {attr} | {g} | {len(vals)} | {f3(np.mean(vals))} ({f3(a)}–{f3(b)}) | {test} |")
                test = ""
                forest.append((f"{g} (n = {len(vals)})", float(np.mean(vals)), a, b, False))
        fig_forest(forest, ABB / f"gruppen_{k}.svg", f"SFace-Ähnlichkeit nach Merkmal (laut Prompt) – {k} {LABEL[k]}")
        L += ["", f"![Untergruppen {k}](abb/gruppen_{k}.svg)", ""]

    # ---- 7 Störungen (H7)
    L += ["## 7 Robustheit gegen Störungen im Eingangsbild (H7, explorativ, Verfahren B)", "",
          "| Störung | gültig | kein Gesicht | SFace (KI) | Differenz zu sauber (KI) | p (Wilcoxon) |", "|---|---|---|---|---|---|"]
    forest = []
    for cond, lab in DEGRADATIONS_DE.items():
        s = value(rows, "B", "2200", "0", cond)
        nf = sum(1 for r in rows if r["variante"] == "B" and r["bedingung"] == cond and r["status"] != "ok")
        if not s:
            continue
        t = paired(B, s)
        a, b = boot_ci(list(s.values()))
        L.append(f"| {lab} | {len(s)} | {nf} | {f3(np.mean(list(s.values())))} ({f3(a)}–{f3(b)}) | "
                 + (f"{f3(t['diff'])} ({f3(t['lo'])} bis {f3(t['hi'])}) | {de(t['p'], '.2g')} |" if t else "– | – |"))
        forest.append((lab, float(np.mean(list(s.values()))), a, b, False))
    if B:
        a, b = boot_ci(list(B.values()))
        forest.insert(0, ("ohne Störung", float(np.mean(list(B.values()))), a, b, True))
        fig_forest(forest, ABB / "stoerungen.svg", "SFace-Ähnlichkeit bei gestörtem Eingangsbild (Verfahren B)")
        L += ["", "![Störungen](abb/stoerungen.svg)", ""]

    # ---- 8 Rechenzeit
    rz = OUT / "rechenzeit.csv"
    if rz.exists():
        with open(rz, encoding="utf-8") as f:
            t = list(csv.DictReader(f))
        L += ["## 8 Rechenzeit (Benchmark ohne Last, 5 Gesichter)", "", "| Verfahren | Median [s] | Min–Max [s] |", "|---|---|---|"]
        per = defaultdict(list)
        for r in t:
            per[r["variante"]].append(float(r["sekunden"]))
        for k, v in per.items():
            L.append(f"| {k} | {de(np.median(v), '.1f')} | {de(min(v), '.1f')}–{de(max(v), '.1f')} |")
        L.append("")
    else:
        L += ["## 8 Rechenzeit", "", "Noch nicht gemessen (`studie.py --benchmark` ohne andere Last ausführen).", ""]

    (HERE / "ERGEBNISSE.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    main()
