#!/usr/bin/env python3
"""Build data/perfumes.json, the file the page loads, from data/content.json (hand-written text)
and data/fragrantica.json (community data, see build_data.py).

Every value comes from Fragrantica votes through the fixed rules below; none is set per perfume.

- Accords (0–10): Fragrantica's accord strengths, /10.
- Accord families: each accord belongs to the family whose perfumes have it most, against how common
  that family is (lift, weighted by accord strength, over perfumes Fragrantica has classified). Marine is
  4× likelier than chance in Aromatic perfumes, so it is Aromatic. A family's strength in a perfume is its
  strongest accord; the radar shows them.
- Family: of the family words in Fragrantica's olfactory group ("Woody Aromatic"), the one whose
  accords are strongest; the first on a tie. For the few perfumes without a group, the family of most of
  their nearest perfumes by accords (marked estimated).
- Families are listed in a ring where neighbours tend to be strong in the same perfumes (the order that
  maximises the correlation of neighbouring family strengths), from the freshest one.
- For him / for her: Fragrantica's label (male, female, unisex); unisex perfumes are in both views.
- Voted lean: Fragrantica's "who is it for" votes, as [feminine, unisex, masculine] counts, with the
  leaning votes counted on their side.
- Map axes (0–10): the two directions in which perfumes' accords differ most within each view
  (principal components of the accord strengths, each perfume taken against its view's average). The
  first runs from fresh and herbal (citrus, herbs, fresh spices) to warm and sweet (sweet, vanilla, powdery,
  fruity); the second from light and fruity (citrus, fruit, flowers) to deep and woody (woods, warm spices, amber). Scaled so the 1st and 99th percentiles land on 0 and 10. The axis names
  and tooltips in content.json are written by hand from the accords this prints for each end: check
  them after a data refresh.
- Typically worn: Fragrantica's season and time-of-day vote counts, [spring, summer, autumn, winter]
  and [day, night].
- Order: perfumes are listed by raters divided by (years on Fragrantica + 2) to a power fitted to the
  data (see popularity_exponent), so recent hits stand with classics that had years to collect votes.

    python3 scripts/build_page.py
"""
import json
import math
import re
from itertools import permutations
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONTENT = ROOT / "data" / "content.json"
FRAG = ROOT / "data" / "fragrantica.json"
OUT = ROOT / "data" / "perfumes.json"

# Fragrantica's family words: the seven that open an olfactory group ("Woody Aromatic Fougere" has Woody
# and Aromatic; Fougere only ever follows one).
FAMILY_OF = {"Oriental": "or", "Floral": "fl", "Woody": "wd", "Aromatic": "ar", "Chypre": "ch", "Citrus": "ct", "Leather": "lt"}
# Perfumes Fragrantica hasn't classified take the family most of their nearest classified perfumes
# have, nearest by the cosine of their accord strengths.
NEIGHBOURS = 15

# Map axes: principal components over the accords that at least 1% of the perfumes have, each turned
# so that this accord pulls towards 10 (warm, deep). Each perfume is first taken against the average
# perfume of its view (men's and unisex, women's and unisex; unisex perfumes count in both). Without
# that, the first axis runs from aromatic and woody to sweet and floral, which splits men's from
# women's perfumes, so each view would sit on one side of the map.
AXES = {"temp": "vanilla", "depth": "woody"}
VIEWS = (("male", "unisex"), ("female", "unisex"))
AXIS_MIN_SHARE = 0.01

# List order: raters discounted for the years a perfume has had to collect them, counted from the
# year Fragrantica opened.
RATED_SINCE = 2007

# Concentration, only when the name states it. First match wins, so Eau de Parfum comes before Parfum.
CONC = [(r"Eau de Parfum", "EDP"), (r"Eau de Toilette", "EDT"), (r"\bCologne\b", "EDC"),
        (r"\bExtrait\b|\bParfum\b", "Parfum")]

SEASON_ORDER = ["spring", "summer", "autumn", "winter"]
AUDIENCE = {"male": "him", "female": "her", "unisex": "both"}


def note_id(name):
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def average(vectors):
    return [sum(col) / len(vectors) for col in zip(*vectors)]


def principal_axes(vectors, n):
    """First n principal components of the rows in `vectors` (power iteration on the covariance)."""
    k, m = len(vectors[0]), len(vectors)
    mean = average(vectors)
    xc = [[v[i] - mean[i] for i in range(k)] for v in vectors]
    cov = [[sum(r[i] * r[j] for r in xc) / m for j in range(k)] for i in range(k)]
    comps = []
    for _ in range(n):
        v = [1.0] * k
        for _ in range(500):
            w = [sum(cov[i][j] * v[j] for j in range(k)) for i in range(k)]
            norm = sum(x * x for x in w) ** 0.5
            v = [x / norm for x in w]
        lam = sum(v[i] * sum(cov[i][j] * v[j] for j in range(k)) for i in range(k))
        cov = [[cov[i][j] - lam * v[i] * v[j] for j in range(k)] for i in range(k)]  # deflate
        comps.append(v)
    return mean, comps


def popularity_exponent(frag, year):
    """How fast well-rated perfumes gather raters with time on Fragrantica: the slope of log raters on
    log(years + 2) through the 90th percentile of each age group. The data keeps only perfumes with
    enough votes, which few young perfumes have reached yet, so the young ones kept are mostly hits and
    a fit through all perfumes would understate the slope; the top tenth of each group sits well above
    that floor."""
    years = lambda f: year - max(f["year"] or RATED_SINCE, RATED_SINCE)
    edges = [0, 2, 3, 5, 8, 12, 16, year - RATED_SINCE + 1]
    pts = []
    for lo, hi in zip(edges, edges[1:]):
        group = sorted(f["people"] for f in frag if lo <= years(f) < hi)
        if len(group) >= 20:
            pts.append((math.log((lo + hi) / 2 + 2), math.log(percentile(group, 0.9))))
    mx, my = sum(x for x, _ in pts) / len(pts), sum(y for _, y in pts) / len(pts)
    return sum((x - mx) * (y - my) for x, y in pts) / sum((x - mx) ** 2 for x, _ in pts)


def percentile(sorted_vals, q):
    return sorted_vals[min(len(sorted_vals) - 1, max(0, round(q * (len(sorted_vals) - 1))))]


def map_axes(frag):
    """0–10 positions on the two main accord axes, by Fragrantica id, and for each axis every accord's
    [weight, mean on the page's 0–10 scale], from which the page explains a perfume's position."""
    counts = {}
    for f in frag:
        for a, _ in f["accords"]:
            counts[a] = counts.get(a, 0) + 1
    keys = sorted(a for a, c in counts.items() if c >= AXIS_MIN_SHARE * len(frag))
    vector = lambda f: [dict(f["accords"]).get(a, 0) / 100 for a in keys]
    # each perfume against the average perfume of its view, so the gap between the views doesn't make an axis
    views = [[vector(f) for f in frag if f["gender"] in g] for g in VIEWS]
    means = [average(view) for view in views]
    _, comps = principal_axes([[x - c for x, c in zip(v, m)] for view, m in zip(views, means) for v in view], len(AXES))
    mean = average(means)
    vecs = [vector(f) for f in frag]
    out = {f["id"]: {} for f in frag}
    loads = {}
    for (dim, pole), comp in zip(AXES.items(), comps):
        if comp[keys.index(pole)] < 0:
            comp = [-x for x in comp]
        loads[dim] = {a: [round(w, 4), round(m * 10, 3)] for a, w, m in zip(keys, comp, mean)}
        score = [sum((v[i] - mean[i]) * comp[i] for i in range(len(keys))) for v in vecs]
        s = sorted(score)
        lo, hi = percentile(s, 0.01), percentile(s, 0.99)
        for f, x in zip(frag, score):
            out[f["id"]][dim] = round(min(10, max(0, (x - lo) / (hi - lo) * 10)), 1)
        top = sorted(zip(comp, keys))
        print(f"{dim}: low = {[k for _, k in top[:5]]}, high = {[k for _, k in top[::-1][:5]]}")
    return out, loads


def accord_families(frag):
    """Each accord's family: the one where its strength-weighted share most exceeds the family's share."""
    known = [f for f in frag if f["group"]]
    share = {}
    for f in known:
        k = FAMILY_OF[f["group"].split()[0]]
        share[k] = share.get(k, 0) + 1 / len(known)
    weight, total = {}, {}
    for f in known:
        k = FAMILY_OF[f["group"].split()[0]]
        for a, v in f["accords"]:
            weight.setdefault(a, {}).setdefault(k, 0)
            weight[a][k] += v
            total[a] = total.get(a, 0) + v
    return {a: max(share, key=lambda k: w.get(k, 0) / total[a] / share[k]) for a, w in weight.items()}


def family_strengths(accords, fam_of):
    out = {}
    for a, v in accords:
        k = fam_of[a]
        out[k] = max(out.get(k, 0), v)
    return out


def correlation(x, y):
    mx, my = sum(x) / len(x), sum(y) / len(y)
    sxy = sum((a - mx) * (b - my) for a, b in zip(x, y))
    return sxy / (sum((a - mx) ** 2 for a in x) * sum((b - my) ** 2 for b in y)) ** 0.5


def family_ring(perfumes, fam_of):
    """Families in the radar's order: the ring whose neighbours' strengths go up and down together most,
    from the freshest family (lowest mean fresh ↔ warm place) round towards its fresher neighbour."""
    fams = sorted(set(fam_of.values()))
    strength = {k: [] for k in fams}
    for p in perfumes:
        s = family_strengths(((a, v * 10) for a, v in p["accords"].items()), fam_of)
        for k in fams:
            strength[k].append(s.get(k, 0))
    corr = {(a, b): correlation(strength[a], strength[b]) for a in fams for b in fams}
    temp = {k: sum(p["dims"]["temp"] for p in perfumes if p["family"] == k) / sum(p["family"] == k for p in perfumes) for k in fams}
    first = min(fams, key=temp.get)
    rest = [k for k in fams if k != first]
    ring = max(([first, *o] for o in permutations(rest)), key=lambda r: sum(corr[a, b] for a, b in zip(r, r[1:] + r[:1])))
    return ring if temp[ring[1]] <= temp[ring[-1]] else [first, *ring[:0:-1]]


def family_of(f, fam_of):
    words = [FAMILY_OF[w] for w in f["group"].split() if w in FAMILY_OF]
    strength = family_strengths(f["accords"], fam_of)
    return max(words, key=lambda k: (strength.get(k, 0), -words.index(k)))


def guess_families(frag, fam_of):
    """Family by majority of the NEIGHBOURS nearest classified perfumes, for perfumes with no group."""
    unit = {}
    for f in frag:
        n = sum(v * v for _, v in f["accords"]) ** 0.5 or 1
        unit[f["id"]] = {a: v / n for a, v in f["accords"]}
    known = [f for f in frag if f["group"]]
    out = {}
    for f in frag:
        if f["group"]:
            continue
        u = unit[f["id"]]
        near = sorted(known, key=lambda g: -sum(u.get(a, 0) * v for a, v in unit[g["id"]].items()))[:NEIGHBOURS]
        votes = {}
        for g in near:
            k = family_of(g, fam_of)
            votes[k] = votes.get(k, 0) + 1
        out[f["id"]] = max(votes, key=votes.get)
    return out


def conc_of(name):
    for pattern, key in CONC:
        if re.search(pattern, name):
            return key
    return None


def main():
    content = json.loads(CONTENT.read_text())
    frag = json.loads(FRAG.read_text())
    src = frag["source"]
    letters = lambda s: re.sub(r"[^a-z]", "", s.lower())  # "Lily-of-the-Valley" is "Lily of the valley"
    hand_notes = {}
    for k, n in content["notes"].items():
        shown = {f: v for f, v in n.items() if f != "same"}
        for name in (k, n["en"], *n.get("same", ())):  # "same": Fragrantica's other names for this note
            hand_notes[letters(name)] = (k, shown)
    notes = {}
    ids = {p["id"] for p in frag["perfumes"]}

    def note(name):
        hit = hand_notes.get(letters(name))
        nid = hit[0] if hit else note_id(name)
        if nid not in notes:
            label = name[:1].upper() + name[1:]  # Fragrantica mixes "oak moss" and "Oakmoss"
            notes[nid] = hit[1] if hit else {"pt": label, "en": label}
        return nid

    axes, loads = map_axes(frag["perfumes"])
    fam_of = accord_families(frag["perfumes"])
    guessed = guess_families(frag["perfumes"], fam_of)
    for f in frag["perfumes"]:  # an accord only unclassified perfumes have joins their estimated family
        for a, _ in f["accords"]:
            fam_of.setdefault(a, guessed.get(f["id"]))
    perfumes = []
    for f in frag["perfumes"]:
        p = {
            "id": str(f["id"]),
            "name": f["name"] if f["name"].lower().startswith(f["brand"].lower()) else f"{f['brand']} {f['name']}",
            "short": f["name"],
            "year": f["year"],
            "family": family_of(f, fam_of) if f["group"] else guessed[f["id"]],
            "group": f["group"],
            "conc": conc_of(f["name"]),
            "people": f["people"],
            "for": AUDIENCE[f["gender"]],
        }
        g = f["genderVotes"] or {}
        p["voted"] = [g.get("female", 0) + g.get("female_leaning", 0), g.get("unisex", 0),
                      g.get("male", 0) + g.get("male_leaning", 0)]
        if "flat" in f["notes"]:
            p["flat"] = list(dict.fromkeys(note(n) for n, _ in f["notes"]["flat"]))
        else:
            for layer in ("top", "heart", "base"):
                p[layer] = list(dict.fromkeys(note(n) for n, _ in f["notes"][layer]))
        url = src["perfumeUrl"].format(slug=f["slug"], id=f["id"])
        p.update({
            "seasons": [(f["seasons"] or {}).get(k, 0) for k in SEASON_ORDER],
            "daypart": [(f["daypart"] or {}).get(k, 0) for k in ("day", "night")],
            "dims": axes[f["id"]],
            "accords": {a: round(v / 10, 1) for a, v in f["accords"]},
            "community": {"url": url,
                          "sillage": f["sillage"]["avg"], "sillageVotes": f["sillage"]["votes"],
                          "longevity": f["longevity"]["avg"], "longevityVotes": f["longevity"]["votes"]},
            "similar": [[str(s["id"]), s["up"], s["down"]] for s in f["similar"] if s["id"] in ids and s["id"] != f["id"]],
        })
        perfumes.append(p)

    year = int(src["scraped"][1][:4])
    exponent = round(popularity_exponent(frag["perfumes"], year), 3)
    print(f"popularity: raters / (years on Fragrantica + 2) ^ {exponent}")
    content["popularity"] = {"since": RATED_SINCE, "year": year, "exponent": exponent}
    score = lambda p: p["people"] / (year - max(p["year"] or RATED_SINCE, RATED_SINCE) + 2) ** exponent
    perfumes.sort(key=lambda p: (-score(p), p["id"]))
    content["community"].update({"checked": src["scraped"][1], "dataset": src["dataset"],
                                 "datasetUrl": src["datasetUrl"], "license": src["license"],
                                 "licenseUrl": src["licenseUrl"]})
    content["notes"] = dict(sorted(notes.items()))
    for d in content["dims"]:
        if d["key"] in loads:
            d["accords"] = loads[d["key"]]
    content["accords"] = {k: {**a, "family": fam_of[k]} for k, a in sorted(content["accords"].items(), key=lambda kv: loads["temp"].get(kv[0], [0])[0]) if fam_of.get(k)}
    content["families"] = {k: content["families"][k] for k in family_ring(perfumes, fam_of)}
    out = {**content, "perfumes": perfumes}
    lines = [json.dumps(p, ensure_ascii=False, separators=(",", ":")) for p in perfumes]
    body = json.dumps({k: v for k, v in out.items() if k != "perfumes"}, ensure_ascii=False, indent=1)
    OUT.write_text(body[:-2] + ',\n "perfumes":[\n' + ",\n".join(lines) + "\n]\n}\n")
    json.loads(OUT.read_text())
    print(f"{len(perfumes)} perfumes, {len(notes)} notes -> {OUT.relative_to(ROOT)} ({OUT.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
