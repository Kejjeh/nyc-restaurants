"""Resolve award venues against Google Places: address, coordinates, open/closed.

Usage: python src/resolve_venues.py [--fetch] [--force] [--report] [--dry-run] [--limit N]
  (no flag)  apply whatever is already cached to the DB -- no network, no key
  --fetch    look up venues that are still unresolved (needs GOOGLE_PLACES_KEY)
  --dry-run  print the exact queries --fetch would send, and what they would
             cost, without sending any of them or needing a key
  --force    re-fetch venues that are already cached; this re-bills
  --report   print the cache's state and stop
  --limit N  fetch (or dry-run) at most N venues this run
  An unknown argument is an error, raised before the key is read or anything
  is sent.

Why this is a separate script from fetch_google_ratings.py, which does a very
similar thing: that one resolves Restaurant Week participants, and every one of
those arrives with coordinates from the listing. It can therefore judge a
candidate on DISTANCE, which is strong evidence, and refuse anything more than
400m away.

The venues here have no coordinates at all. Most of them come from the James
Beard file, which is 1,363 records spanning 35 years and does not carry a single
address. There is nothing to measure a distance against, so this file has to
establish identity from the name, the city hint, and whether the result even
lands inside New York. That is weaker evidence, and it is graded as such:
`resolution` on every venue says exactly what was and was not checked.

Applying is split from fetching on purpose. CI has no key -- it is gitignored
and must never reach a public repo -- so a run there applies the committed cache
and changes nothing else, rather than failing or silently skipping the step.

Cache: data/raw/venues_google/{venue_slug}.json, in the same record shape
data/raw/google/ uses, so a venue and a participant read through one code path.
"""
import argparse
import json
import re
import shutil
import sqlite3
import tempfile
import time
from datetime import date
from pathlib import Path

from build_venues import borough_from, postal_key
from config import PROGRAM_END, in_nyc, in_nyc_zip
from enrich_recognition import street_key
from google_ledger import QuotaExhausted
from fetch_google_ratings import (DETAIL_FIELDS, DETAILS_URL, TEXT_URL,
                                  TEXT_SEARCH_USD_PER_1000, api_key,
                                  flatten, get, haversine_m, name_sim, norm)

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "processed" / "restaurant_week.sqlite"
CACHE = ROOT / "data" / "raw" / "venues_google"
# The participants' own cache, written by fetch_google_ratings.py in the
# SAME record shape -- which is the whole reason this file can read it.
PARTICIPANTS = ROOT / "data" / "raw" / "google"
# Newer answers for the same place_ids, copied from NYC Eats by import_from_nyc_eats.py.
NYC_EATS = ROOT / "data" / "raw" / "nyc_eats" / "google.json"

# With no coordinate to corroborate, the name has to carry the identification,
# so the bar is higher than fetch_google_ratings.py's 0.55 rescue threshold.
NAME_MIN_NO_COORDS = 0.62
PAUSE = 0.12

# TEXT_SEARCH_USD_PER_1000 (the estimate --dry-run prints) lives in
# fetch_google_ratings.py, shared with that script's own dry run.

# The roster has three states and Google has three answers, but they are not
# the same three. A temporary closure is not "still trading" and is not a
# closure either, so it maps to `closed` -- the honest reading of "you cannot
# eat here now" -- and status_source carries which kind it was, verbatim, so
# the page can say "Temporarily closed" instead of striking the restaurant
# through as gone. Flattening both into one word is how the dashboard came to
# tell a reader that Antica Pesa had closed permanently while its own cited
# source said CLOSED_TEMPORARILY.
STATUS_FROM_GOOGLE = {
    "OPERATIONAL": "open",
    "CLOSED_TEMPORARILY": "closed",
    "CLOSED_PERMANENTLY": "closed",
}


def judge_no_coords(cand, name, address):
    """-> (accepted, reason). Identity from name, place, and address if we have one.

    Deliberately refuses more than it accepts. An unresolved venue is a visible
    gap someone can go and fix; a wrongly resolved one silently attaches a
    rating, a location and an OPEN badge to the wrong restaurant.

    The candidate's ZIP is checked before anything else, including our own
    address. The first Places run showed why the bounds rectangle alone is not
    a city test (it passed Bayonne and Passaic, NJ), and why the ZIP gate must
    precede the street-number check rather than back it up: "151 Avenue C"
    exists in Manhattan and in Bayonne, and street_key would call that
    agreement. It also showed what a result with no ZIP at all is: Google
    answering a name query with a neighbourhood or a street ("NoMad",
    "Jefferson Street") -- a place, not a premises, with nothing to be open.
    """
    if not in_nyc(cand.get("lat"), cand.get("lng")):
        return False, "result is outside New York City"
    zip5 = postal_key(cand.get("address"))
    if not zip5:
        return False, "result has no ZIP: a neighbourhood or a street, not a premises"
    if not in_nyc_zip(zip5):
        return False, (f"ZIP {zip5} is not in the five boroughs (the bounds "
                       "rectangle also contains slices of NJ, Westchester and Nassau)")
    sim = name_sim(name, cand.get("name"))
    # A subset scores 1.00 by design ("Dante" IS "Dante NYC"), but the first
    # run showed it is also how Masa took Bar Masa's rating and Craft took an
    # arts-and-crafts class's. The score stays -- most subset matches are the
    # same restaurant with a suffix -- but the reason now says which kind of
    # 1.00 it was, so the person reading the fetch output knows which lines
    # need their judgement.
    ours, theirs = set(norm(name).split()), set(norm(cand.get("name")).split())
    tag = " (ours a subset of theirs)" if ours < theirs else           " (theirs a subset of ours)" if theirs < ours else ""
    if address:
        our_streets, their_streets = street_key(address), street_key(cand.get("address"))
        if our_streets and their_streets and our_streets & their_streets:
            return True, f"name {sim:.2f}{tag}, street number agrees"
        if postal_key(address) and postal_key(address) == zip5:
            return True, f"name {sim:.2f}{tag}, postal code agrees"
        return False, f"we hold an address and it disagrees (name {sim:.2f})"
    if sim >= NAME_MIN_NO_COORDS:
        return True, f"name {sim:.2f}{tag} in NYC, no address on either side to check"
    return False, f"name similarity {sim:.2f} is too low to identify on its own"


def best_no_coords(results, name, address):
    """Best of the top few Text Search hits -> (candidate, accepted, reason),
    or None when none of them carried coordinates. The no-coordinates twin of
    fetch_google_ratings.best_candidate, extracted for the same reason that
    one exists: the ranking is where a wrong restaurant wins, so it has to be
    testable without a network.

    An exact name outranks a subset. Both score 1.00 in name_sim -- "Masa" IS
    a subset of "Bar Masa" -- and on the first run Bar Masa ranked first, so
    the ranker never preferred the exact "Masa" sitting lower in the results.
    Same building, so the street number agreed and corroborated the wrong one.
    """
    best = None
    for res in results[:5]:
        c = flatten(res)
        ok, why = judge_no_coords(c, name, address)
        exact = norm(name) == norm(c.get("name"))
        score = (ok, exact, name_sim(name, c.get("name")))
        if best is None or score > best[0]:
            best = (score, (c, ok, why))
    return best[1] if best else None


# Anything that already places the query in the city, so "New York" is not
# stapled onto the end of a string that ends in "New York, NY 10022".
PLACED = re.compile(r"\b(new york|manhattan|brooklyn|queens|bronx|staten island)\b",
                    re.I)


def query_for(venue):
    """The exact Text Search string fetch_one() would send for this venue.

    Shared with --dry-run rather than reimplemented there, so what the dry run
    shows is what the billed run sends. A dry run that builds its own query is
    worse than no dry run: it invites confidence in something never tested --
    and this function's duplicate-city bug is exactly what the dry run caught,
    on its first execution, before a cent had been spent.

    The city is appended only when nothing already supplies it. A venue with a
    full address does not need "New York" bolted onto a string that already ends
    in "New York, NY 10022"; a Beard venue with nothing but a name does.
    """
    hint = venue.get("address") or venue.get("borough") or ""
    parts = [venue["name"], hint]
    if not PLACED.search(f"{venue['name']} {hint}"):
        parts.append("New York")
    return " ".join(x for x in parts if x)


def dry_run(con, limit=None):
    """What --fetch would do, and what it would cost, without doing any of it.

    This exists because the run it previews costs real money and cannot be
    undone, and the person paying should be able to read the queries first --
    a venue with no address and a generic name is exactly where a Text Search
    goes somewhere unexpected.
    """
    todo = [v for v in unresolved(con)
            if not (CACHE / f"{v['venue_slug']}.json").exists()]
    total = len(todo)
    shown = todo[:limit] if limit else todo
    print(f"{total} venues would be looked up "
          f"({sum(1 for v in todo if v.get('address'))} of them with an address "
          f"to corroborate the result, {sum(1 for v in todo if not v.get('address'))} "
          f"on the name alone).")
    print(f"estimated cost: ${total * TEXT_SEARCH_USD_PER_1000 / 1000:.2f} "
          f"at ${TEXT_SEARCH_USD_PER_1000:.0f}/1000 Text Search calls, "
          f"billed once — results cache per slug.\n")
    for v in shown:
        flag = " " if v.get("address") else "!"
        if v.get("place_id"):
            print(f" {flag} {v['venue_slug'][:30]:31} "
                  f"(Details for hand-verified {v['place_id']}, no Text Search)")
        else:
            print(f" {flag} {v['venue_slug'][:30]:31} {query_for(v)}")
    if limit and total > len(shown):
        print(f"\n… and {total - len(shown)} more not listed "
              f"(drop --limit to see them all)")
    print("\n! = no address on our side, so only the name and the NYC bounds "
          "can confirm the match.\n  Those are the ones worth reading before "
          "you spend anything.")


def fetch_one(venue, key):
    slug, name = venue["venue_slug"], venue["name"]
    rec = {"slug": slug, "query_name": name, "matched": None, "accepted": False,
           "reason": None, "source": None, "error": None,
           "query_address": venue.get("address"),
           "checked": date.today().isoformat()}
    try:
        if venue.get("place_id"):
            d = get(DETAILS_URL, {"place_id": venue["place_id"], "key": key,
                                  "fields": DETAIL_FIELDS})
            if d.get("status") != "OK":
                rec["error"] = f"details {d.get('status')}"
                return rec
            rec.update(matched=flatten(d["result"]), accepted=True,
                       reason="hand-verified place_id", source="place_id")
            return rec
        d = get(TEXT_URL, {"query": query_for(venue), "key": key})
        rec["source"] = "textsearch"
        if d.get("status") == "ZERO_RESULTS":
            # Google not knowing a restaurant is suggestive for a 1994 award
            # and meaningless for a 2026 one, so it is recorded, not acted on.
            rec["reason"] = "no result for the query"
            return rec
        if d.get("status") != "OK":
            rec["error"] = f"{d.get('status')}: {d.get('error_message', '')[:120]}"
            return rec
        best = best_no_coords(d["results"], name, venue.get("address"))
        if best is None:
            rec["reason"] = "no usable result"
            return rec
        c, ok, why = best
        rec.update(matched=c, accepted=ok, reason=why)
    except QuotaExhausted:
        raise  # stop the run: every later call would be refused too
    except Exception as e:
        rec["error"] = f"{type(e).__name__}: {str(e)[:120]}"
    return rec


def write_cache(rec):
    CACHE.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp()) / f"{rec['slug']}.json"
    tmp.write_text(json.dumps(rec, indent=1, ensure_ascii=False), encoding="utf-8")
    shutil.copyfile(tmp, CACHE / f"{rec['slug']}.json")


OVERRIDES = ROOT / "config" / "google_place_ids.json"


def unresolved(con):
    """Venues with no coordinates of their own. Restaurant Week rows already
    have them from the listing, so this is the award-sourced roster.

    config/google_place_ids.json is consulted here, the same override the
    participants' fetch honours: a hand-verified place_id turns the venue's
    lookup into a Place Details call and skips the name-matching entirely,
    because a pinned place_id IS the verification. Resolved here rather than
    in the fetch loop so --dry-run and --report see the venue exactly as the
    billed run will.
    """
    overrides = (json.loads(OVERRIDES.read_text(encoding="utf-8")).get("place_ids", {})
                 if OVERRIDES.exists() else {})
    rows = [dict(r) for r in con.execute(
        "SELECT venue_slug, name, address, borough, place_id FROM venues"
        " WHERE lat IS NULL OR lng IS NULL ORDER BY prestige DESC, venue_slug")]
    for r in rows:
        r["place_id"] = r["place_id"] or overrides.get(r["venue_slug"])
    return rows


def apply_cache(con, quiet=False):
    """Fold every cached record into venues. Idempotent; no network."""
    applied = closed = rejected = 0
    for f in sorted(CACHE.glob("*.json")):
        rec = json.loads(f.read_text(encoding="utf-8"))
        row = con.execute("SELECT venue_slug, status_source FROM venues"
                          " WHERE venue_slug = ?", (rec["slug"],)).fetchone()
        if not row:
            continue          # a venue that has since been folded or renamed
        if not rec.get("accepted"):
            rejected += 1
            con.execute("UPDATE venues SET resolution = ? WHERE venue_slug = ?",
                        (f"unresolved: {rec.get('reason') or rec.get('error')}",
                         rec["slug"]))
            continue
        m = rec["matched"] or {}
        status = STATUS_FROM_GOOGLE.get(m.get("business_status"))
        if status == "closed":
            closed += 1
        con.execute(
            "UPDATE venues SET address = COALESCE(address, ?), lat = ?, lng = ?,"
            " place_id = ?, rating = ?, user_ratings_total = ?,"
            " status = COALESCE(?, status),"
            " status_source = COALESCE(?, status_source), resolution = ?"
            " WHERE venue_slug = ?",
            (m.get("address"), m.get("lat"), m.get("lng"), m.get("place_id"),
             m.get("rating"), m.get("user_ratings_total"),
             status,
             f"google: {m.get('business_status')}" if status else None,
             f"google places: {rec.get('reason')}", rec["slug"]))
        applied += 1
    if not quiet:
        print(f"applied {applied} resolved, {rejected} left unresolved, "
              f"{closed} marked closed")
    return applied, rejected, closed


def apply_participant_cache(con, quiet=False):
    """Fold the Restaurant Week participants' Google records into venues.

    `unresolved()` skips those rows on purpose -- they arrive from the listing
    with coordinates, so they never needed a Places lookup. But coordinates
    are not the only thing a Places record carries, and the ratings for 629 of
    them have been sitting in data/raw/google/ all along, published on the
    dashboard next door, while `venues.rating` was NULL for all 1,414 rows.

    The roster offers a "Rating" sort. With no venue rated, weightedRating()
    returned null for every row, the sort silently fell through to prestige,
    and the star line on the row never rendered once.

    Only the rating, the review count and the place_id are folded. NOT the
    address or the coordinates, which the listing already supplies and
    build_venues already vets; and NOT the status, because these restaurants
    are in this season's programme and "restaurant week listing" is better
    evidence that they are trading than one Google CLOSED_TEMPORARILY badge.

    Idempotent, no network, no key. Existing values win, so a hand-run
    resolution is never overwritten by this.
    """
    by_rw = {r["rw_slug"]: r["venue_slug"] for r in con.execute(
        "SELECT rw_slug, venue_slug FROM venues WHERE rw_slug IS NOT NULL")}
    applied = 0
    if not PARTICIPANTS.exists():
        return 0
    for f in sorted(PARTICIPANTS.glob("*.json")):
        rec = json.loads(f.read_text(encoding="utf-8"))
        slug = by_rw.get(rec.get("slug"))
        if not slug or not rec.get("accepted"):
            continue
        m = rec.get("matched") or {}
        if m.get("rating") is None:
            continue
        con.execute(
            "UPDATE venues SET rating = COALESCE(rating, ?),"
            " user_ratings_total = COALESCE(user_ratings_total, ?),"
            " place_id = COALESCE(place_id, ?)"
            " WHERE venue_slug = ?",
            (m.get("rating"), m.get("user_ratings_total"), m.get("place_id"),
             slug))
        applied += 1
    if not quiet:
        print(f"applied {applied} participant ratings from "
              f"{PARTICIPANTS.relative_to(ROOT)}")
    return applied


MISPLACED_M = 300


def house_number(address):
    """The first number of an address, "12-21" as "1221". street_key drops the 53 of "53 W. 53rd St."."""
    found = re.search(r"\d[\d-]*", address or "")
    return found.group().replace("-", "") if found else None


def misplaced(row, m):
    """Is our map position wrong, going by Google's for the same place and the same address?

    The Restaurant Week listing geocodes some addresses badly: Folk, on 6th Avenue in Brooklyn,
    was drawn on 6th Avenue in Manhattan, 9 km away. Google's point is taken only when its
    address has our ZIP and our house number, so a different branch never moves a dot.
    """
    if None in (row["lat"], row["lng"], m["lat"], m["lng"]):
        return False
    zip5, number = postal_key(row["address"]), house_number(row["address"])
    if not zip5 or zip5 != postal_key(m["address"]) or not number or number != house_number(m["address"]):
        return False
    return haversine_m(row["lat"], row["lng"], m["lat"], m["lng"]) > MISPLACED_M


def apply_nyc_eats(con, quiet=False):
    """Lay NYC Eats' newer Google answers over the caches'. Idempotent; no network.

    Rating, review count and open/closed only: names, addresses and coordinates
    were vetted when the venue was matched. One exception is a map position that
    is plainly wrong for the venue's own address (misplaced). The other is a venue pinned in
    config/google_place_ids.json whose cached match is something else, or
    nothing: the pin is the verification, so its record supplies the place_id.

    A participant's status comes from the programme (apply_participant_cache
    says why), but only while there is one. Google's answer replaces it once it
    is dated after the programme's last day: that is how Barano stayed "open"
    here for months after it had closed for good.
    """
    if not NYC_EATS.exists():
        return 0
    places = json.loads(NYC_EATS.read_text(encoding="utf-8"))
    pins = (json.loads(OVERRIDES.read_text(encoding="utf-8")).get("place_ids", {})
            if OVERRIDES.exists() else {})
    # A lookup this repo made itself since then is newer still. Records from before
    # 2026-12-25 carry no date; every one of them is older than NYC Eats' first refresh.
    ours = {}
    for f in [*PARTICIPANTS.glob("*.json"), *CACHE.glob("*.json")]:
        rec = json.loads(f.read_text(encoding="utf-8"))
        if rec.get("accepted") and rec.get("checked"):
            pid = rec["matched"]["place_id"]
            ours[pid] = max(rec["checked"], ours.get(pid, ""))
    applied = moved = 0
    for row in con.execute("SELECT venue_slug, rw_slug, place_id, status, status_source,"
                           " address, lat, lng FROM venues").fetchall():
        pin = pins.get(row["venue_slug"]) or pins.get(row["rw_slug"])
        m = places.get(pin) or places.get(row["place_id"])
        if not m or ours.get(m["place_id"], "") > m["checked"]:
            continue
        status = STATUS_FROM_GOOGLE.get(m["business_status"])
        listed = (row["status_source"] or "").startswith("restaurant week")
        if listed and m["checked"] <= PROGRAM_END:
            status = None
        con.execute(
            "UPDATE venues SET place_id = ?, rating = COALESCE(?, rating),"
            " user_ratings_total = COALESCE(?, user_ratings_total),"
            " status = COALESCE(?, status), status_source = COALESCE(?, status_source)"
            " WHERE venue_slug = ?",
            (m["place_id"], m["rating"], m["user_ratings_total"], status,
             f"google: {m['business_status']}, checked {m['checked']}" if status else None,
             row["venue_slug"]))
        if misplaced(row, m):
            con.execute("UPDATE venues SET lat = ?, lng = ? WHERE venue_slug = ?",
                        (m["lat"], m["lng"], row["venue_slug"]))
            moved += 1
        applied += 1
    if not quiet:
        print(f"applied {applied} newer Google answers from NYC Eats, moved {moved} map dots")
    return applied


def set_boroughs(con, quiet=False):
    """Borough from the ZIP of the address each venue ended up with. Idempotent; no network.

    Runs last, because apply_cache supplies addresses build_venues never saw: 94 venues had
    an address and a map position and no borough, so the Borough filter could not find them,
    43 of the NYT Top 100 among them.

    The ZIP also outranks a borough that came with the source. The Beard file writes "New
    York" for some Brooklyn and Bronx rooms, and the 2026 listing filed the Lower East Side
    branch of Wabi Nori under Queens. An address without a New York ZIP changes nothing.
    """
    changed = 0
    for row in con.execute("SELECT venue_slug, address, borough FROM venues").fetchall():
        zip5 = postal_key(row["address"])
        borough = borough_from(row["address"]) if zip5 and in_nyc_zip(zip5) else None
        if borough and borough != row["borough"]:
            con.execute("UPDATE venues SET borough = ? WHERE venue_slug = ?",
                        (borough, row["venue_slug"]))
            changed += 1
    if not quiet:
        print(f"set the borough of {changed} venues from their ZIP")
    return changed


def report(con):
    cached = list(CACHE.glob("*.json"))
    todo = unresolved(con)
    print(f"cache: {len(cached)} records in {CACHE.relative_to(ROOT)}")
    print(f"venues without coordinates: {len(todo)}")
    for row in con.execute(
        "SELECT status, COUNT(*) FROM venues GROUP BY 1 ORDER BY 2 DESC"
    ):
        print(f"  status {row[0]:>8}: {row[1]}")
    if todo:
        print("\nnext up (highest prestige first):")
        for v in todo[:10]:
            print(f"  {v['venue_slug'][:34]:35} {(v['address'] or '(no address)')[:40]}")


def parse_args(argv=None):
    """Strict: an unknown or mistyped flag exits 2 here, before main() touches
    the DB, reads a key or sends a request. The old hand-rolled sys.argv checks
    ignored any flag they did not know."""
    ap = argparse.ArgumentParser(
        prog="resolve_venues.py",
        description="Resolve award venues against Google Places "
                    "(--fetch is billed; no flag applies the cache).")
    ap.add_argument("--fetch", action="store_true",
                    help="look up unresolved venues (billed; needs GOOGLE_PLACES_KEY)")
    ap.add_argument("--force", action="store_true",
                    help="with --fetch, re-fetch cached venues; this re-bills")
    ap.add_argument("--report", action="store_true",
                    help="print the cache's state and stop")
    ap.add_argument("--dry-run", action="store_true",
                    help="print the queries --fetch would send and the cost; "
                         "no key, no network")
    ap.add_argument("--limit", type=int, default=None, metavar="N",
                    help="fetch (or dry-run) at most N venues this run")
    return ap.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    tmp = Path(tempfile.mkdtemp()) / DB.name
    shutil.copyfile(DB, tmp)
    con = sqlite3.connect(tmp)
    con.row_factory = sqlite3.Row

    limit = args.limit

    if args.report:
        return report(con)
    if args.dry_run:
        return dry_run(con, limit)

    if args.fetch:
        key = api_key()
        force = args.force
        todo = [v for v in unresolved(con)
                if force or not (CACHE / f"{v['venue_slug']}.json").exists()]
        if limit:
            todo = todo[:limit]
        print(f"{len(todo)} venues to look up", flush=True)
        for n, v in enumerate(todo, 1):
            rec = fetch_one(v, key)
            write_cache(rec)
            m = rec["matched"] or {}
            print(f"  [{n}/{len(todo)}] {v['venue_slug']}: "
                  f"{'OK ' if rec['accepted'] else '-- '}"
                  f"{m.get('business_status') or '?'} "
                  f"{rec['reason'] or rec['error'] or ''}", flush=True)
            time.sleep(PAUSE)

    apply_participant_cache(con)
    apply_cache(con)
    apply_nyc_eats(con)
    set_boroughs(con)
    con.commit()
    con.close()
    shutil.copyfile(tmp, DB)


if __name__ == "__main__":
    main()
