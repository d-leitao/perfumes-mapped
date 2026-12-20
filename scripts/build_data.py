#!/usr/bin/env python3
"""Build data/fragrantica.json from the Kaggle Fragrantica dump (data/raw/perfumes.jsonl).

Keeps men's, women's and unisex perfumes with at least --min-votes sillage votes and as many longevity
votes (by default `community.minVotes` in content.json, the least the card shows), and at least one voted accord (a perfume without accords can't
be placed on the map), and copies Fragrantica's
community data as it stands: its olfactory group, accords, notes with weights, sillage and longevity averages
with vote counts, seasons and time of day, the votes on who the perfume is for, and the
"reminds me of" votes. Nothing is estimated
or hand-tuned here.

    python3 scripts/build_data.py [--min-votes N]

Then runs build_page.py, which turns this into data/perfumes.json for the page.
"""
import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import build_page

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "perfumes.jsonl"
OUT = ROOT / "data" / "fragrantica.json"

GENDERS = ("male", "female", "unisex")
LAYERS = (("top", "top"), ("middle", "heart"), ("base", "base"))
# Fragrantica names a perfume's olfactory group only in its description: "Fierce by Abercrombie & Fitch
# is a Woody Aromatic fragrance for men." Perfumes it hasn't classified read "is a fragrance for men".
GROUP = re.compile(r" is an? ((?:[A-Z][a-zè]+ ){1,3})fragrance for")


def histogram_votes(agg):
    return sum(b["count"] for b in (agg or {}).get("histogram") or [])


def vote_average(agg):
    """Average and vote count of a 1..N histogram, or None when nobody voted."""
    if not agg or not agg.get("histogram"):
        return None
    votes = histogram_votes(agg)
    if not votes:
        return None
    return {"avg": round(agg["average"], 2), "votes": votes}


def notes_of(r):
    tiered, flat = r["notes"]["tiered"], r["notes"]["flat"]
    pair = lambda n: [n["name"], n["weight"]]
    if flat:
        return {"flat": [pair(n) for n in flat]}
    return {ours: [pair(n) for n in tiered.get(theirs, [])] for theirs, ours in LAYERS}


def similar_of(r):
    """'Reminds me of' votes, most net agreement first; only pairs more people agree with than not."""
    out = [
        {"id": s["id"], "up": s["up_votes"], "down": s["down_votes"]}
        for s in r["similar"]["reminds_me_of"]
        if s["up_votes"] > s["down_votes"]
    ]
    return sorted(out, key=lambda s: (s["down"] - s["up"], s["id"]))


def group_of(r):
    m = GROUP.search(r["description"] or "")
    return m.group(1).strip() if m else None


def perfume(r):
    return {
        "id": r["id"],
        "slug": r["slug"],
        "brand": r["brand"],
        "name": r["name"],
        "year": r["year"],
        "gender": r["gender"],
        "group": group_of(r),
        "genderVotes": r["community_gender"],
        "people": r["people"],
        "accords": [[a["name"], a["strength"]] for a in r["accords"]],
        "notes": notes_of(r),
        "sillage": vote_average(r["sillage"]),
        "longevity": vote_average(r["longevity"]),
        "seasons": r["seasons"],
        "daypart": r["daypart"],
        "similar": similar_of(r),
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    min_votes = json.loads(build_page.CONTENT.read_text())["community"]["minVotes"]
    ap.add_argument("--min-votes", type=int, default=min_votes, help="minimum sillage votes and longevity votes")
    args = ap.parse_args()

    names = {}  # every perfume in the dump, so similar perfumes outside the selection still get a name
    kept = []
    scraped = []
    with RAW.open() as f:
        for line in f:
            r = json.loads(line)
            names[r["id"]] = {"slug": r["slug"], "brand": r["brand"], "name": r["name"]}
            enough = all(histogram_votes(r[k]) >= args.min_votes for k in ("sillage", "longevity"))
            if r["gender"] in GENDERS and enough and r["accords"]:
                kept.append(perfume(r))
                scraped.append(r["meta"]["scraped_at"])

    kept.sort(key=lambda p: (-p["people"], p["id"]))
    ids = {p["id"] for p in kept}
    others = {}
    for p in kept:
        for s in p["similar"]:
            if s["id"] not in ids and s["id"] in names:
                others[s["id"]] = names[s["id"]]
        p["similar"] = [s for s in p["similar"] if s["id"] in ids or s["id"] in names]

    day = lambda t: datetime.fromtimestamp(t, timezone.utc).date().isoformat()
    data = {
        "source": {
            "name": "Fragrantica",
            "url": "https://www.fragrantica.com",
            "perfumeUrl": "https://www.fragrantica.com/perfume/{slug}-{id}.html",
            "dataset": "Fragrantica Perfumes: Ratings, Notes, Votes & More",
            "datasetUrl": "https://www.kaggle.com/datasets/ledecanteur/fragrantica-perfumes",
            "license": "CC BY-NC-SA 4.0",
            "licenseUrl": "https://creativecommons.org/licenses/by-nc-sa/4.0/",
            "scraped": [day(min(scraped)), day(max(scraped))],
            "filter": {"gender": list(GENDERS), "minSillageVotes": args.min_votes, "minLongevityVotes": args.min_votes, "accords": True},
            "scales": {"accords": [0, 100], "noteWeight": [0, 100], "sillage": [1, 4], "longevity": [1, 5]},
        },
        "perfumes": kept,
        "others": {str(k): others[k] for k in sorted(others)},
    }

    # One perfume per line: small diffs when the dump is refreshed, still valid JSON.
    lines = [json.dumps(p, ensure_ascii=False, separators=(",", ":")) for p in kept]
    others_json = json.dumps(data["others"], ensure_ascii=False, separators=(",", ":"))
    head = json.dumps(data["source"], ensure_ascii=False, indent=1)
    OUT.write_text(
        '{"source":' + head + ',\n"perfumes":[\n' + ",\n".join(lines) + '\n],\n"others":' + others_json + "}\n"
    )
    json.loads(OUT.read_text())  # fail loudly if the hand-assembled JSON is broken
    print(f"{len(kept)} perfumes, {len(others)} similar perfumes outside the selection -> {OUT.relative_to(ROOT)} "
          f"({OUT.stat().st_size / 1e6:.1f} MB)")
    build_page.main()


if __name__ == "__main__":
    main()
