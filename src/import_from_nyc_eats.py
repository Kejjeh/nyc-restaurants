"""Newer Google facts for the roster, copied from NYC Eats' data. No network, no key, no bill.

Usage: python src/import_from_nyc_eats.py [--eats ../nyc-eats]
Then:  python src/resolve_venues.py && python src/export_venues.py

NYC Eats asks Google about most of these restaurants every time it refreshes and commits the
answers to its data/places.json, keyed by the same place_id. This roster asked once, in August
2026, and is billed to ask again. So it went on calling restaurants open that Google had since
marked closed, sitting next to it on NYC Eats.

Output: data/raw/nyc_eats/google.json, {place_id: matched record + "checked": date}, for the
place_ids this roster holds or has pinned in config/google_place_ids.json. An answer with no
business_status is left out: it is not a business (Google once answered "Perry Street" with the
street). resolve_venues.apply_nyc_eats() applies the file.
"""
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "raw" / "nyc_eats" / "google.json"
CACHES = [ROOT / "data" / "raw" / "google", ROOT / "data" / "raw" / "venues_google"]
PINS = ROOT / "config" / "google_place_ids.json"


def roster_ids():
    """Every place_id this repo has accepted or pinned by hand."""
    ids = set(json.loads(PINS.read_text(encoding="utf-8"))["place_ids"].values())
    for cache in CACHES:
        for f in cache.glob("*.json"):
            rec = json.loads(f.read_text(encoding="utf-8"))
            if rec.get("accepted"):
                ids.add(rec["matched"]["place_id"])
    return ids


def pick(places, ids):
    """NYC Eats' records for `ids`, in this repo's "matched" shape (fetch_google_ratings.flatten)."""
    out = {}
    for pid in sorted(ids & set(places)):
        p = places[pid]
        if not p.get("business_status") or not p.get("fetched_at"):
            continue
        out[pid] = {"place_id": pid, "name": p["name"], "address": p["address"],
                    "rating": p["rating"], "user_ratings_total": p["reviews"],
                    "business_status": p["business_status"], "lat": p["lat"], "lng": p["lng"],
                    "checked": p["fetched_at"][:10]}
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--eats", default=str(ROOT.parent / "nyc-eats"), help="a nyc-eats checkout")
    args = ap.parse_args(argv)
    src = json.loads((Path(args.eats) / "data" / "places.json").read_text(encoding="utf-8"))
    places = src.get("places", src)
    ids = roster_ids()
    got = pick(places, ids)
    if not got:
        raise SystemExit("none of the roster's place_ids are in that nyc-eats checkout; nothing written")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(got, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    days = sorted(r["checked"] for r in got.values())
    print(f"{len(got)} of {len(ids)} place_ids found in NYC Eats' data, checked {days[0]} to {days[-1]}")


if __name__ == "__main__":
    main()
