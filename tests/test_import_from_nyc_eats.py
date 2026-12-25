"""The roster called restaurants open that Google had marked closed months before.

Its Google answers dated from August 2026 and asking again is billed. NYC Eats, the
sister site, had newer answers for the same place_ids committed to its own repo: Barano,
Little Alley and Wayward Fare read "Open" here and were closed for good there.

A second fault hid behind it. A Restaurant Week participant's status is "open, restaurant
week listing" whatever Google says, which is right during the programme and was still
being applied three months after it ended.

And Google had answered "Perry Street" with the street. The record was accepted on name
and distance, so the roster's badges and links led to a street, not to the restaurant.
"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

import fetch_google_ratings
import import_from_nyc_eats as imp
import resolve_venues
from config import PROGRAM_END
from test_roster_empty_state import JS
from test_roster_ratings import venues_db, write_records

ROOT = Path(__file__).resolve().parents[1]
AFTER, DURING = "9999-01-01", PROGRAM_END


def answer(pid="p1", status="CLOSED_PERMANENTLY", checked=AFTER, **over):
    return {"place_id": pid, "name": "X", "address": "1 A St", "rating": 4.1, "user_ratings_total": 900,
            "business_status": status, "lat": 1.0, "lng": 2.0, "checked": checked, **over}


@pytest.fixture
def world(tmp_path, monkeypatch):
    """A one-venue roster, NYC Eats' answers, and this repo's pins and caches."""
    monkeypatch.setattr(resolve_venues, "NYC_EATS", tmp_path / "eats.json")
    monkeypatch.setattr(resolve_venues, "OVERRIDES", tmp_path / "pins.json")
    monkeypatch.setattr(resolve_venues, "PARTICIPANTS", tmp_path / "google")
    monkeypatch.setattr(resolve_venues, "CACHE", tmp_path / "venues_google")

    def run(source, answers, place_id="p1", pins=None, cached=()):
        con = venues_db(tmp_path, [("x", "x", "open", source, 40.7, -74.0, "28 Liberty")])
        con.execute("UPDATE venues SET place_id = ?, rating = 4.6, user_ratings_total = 500", (place_id,))
        (tmp_path / "eats.json").write_text(json.dumps({a["place_id"]: a for a in answers}))
        (tmp_path / "pins.json").write_text(json.dumps({"place_ids": pins or {}}))
        write_records(tmp_path / "venues_google", cached)
        resolve_venues.apply_nyc_eats(con, quiet=True)
        return dict(con.execute("SELECT * FROM venues").fetchone())
    return run


def test_a_newer_answer_replaces_the_rating_and_the_status(world):
    row = world("google: OPERATIONAL", [answer()])
    assert (row["rating"], row["user_ratings_total"], row["status"]) == (4.1, 900, "closed")
    assert row["status_source"] == f"google: CLOSED_PERMANENTLY, checked {AFTER}"
    assert (row["address"], row["lat"], row["lng"]) == ("28 Liberty", 40.7, -74.0)


def test_the_programme_outranks_google_only_while_it_runs(world):
    listed = "restaurant week listing"
    assert world(listed, [answer(checked=DURING)])["status_source"] == listed


def test_after_the_programme_google_decides(world):
    assert world("restaurant week listing", [answer(checked=AFTER)])["status"] == "closed"


def test_a_missing_rating_is_unknown_not_a_reason_to_drop_the_old_one(world):
    row = world("google: OPERATIONAL", [answer(rating=None, user_ratings_total=None)])
    assert (row["rating"], row["user_ratings_total"]) == (4.6, 500)


def test_a_lookup_made_here_since_then_wins(world):
    mine = {"slug": "x", "accepted": True, "matched": {"place_id": "p1"}, "checked": "2027-02-01"}
    assert world("google: OPERATIONAL", [answer(checked="2027-01-01")], cached=[mine])["status"] == "open"


def test_a_hand_pin_corrects_a_wrong_match(world):
    row = world("google: OPERATIONAL", [answer("street"), answer("right", "OPERATIONAL")],
                place_id="street", pins={"x": "right"})
    assert (row["place_id"], row["status"]) == ("right", "open")


def test_an_answer_that_is_not_a_business_is_never_copied_or_accepted():
    street = {"name": "Perry Street", "address": "Perry St", "rating": 4.7, "reviews": 69,
              "business_status": None, "lat": 40.7, "lng": -74.0, "fetched_at": "2026-11-09T00:00:00Z"}
    shop = {**street, "business_status": "OPERATIONAL"}
    assert list(imp.pick({"a": street, "b": shop, "c": shop}, {"a", "b"})) == ["b"]
    cand = {"name": "Perry Street", "lat": 40.7, "lng": -74.0, "business_status": None}
    assert fetch_google_ratings.judge(cand, "Perry Street", 40.7, -74.0)[0] is False


def test_the_committed_answers_have_the_shape_the_roster_reads():
    got = json.loads(imp.OUT.read_text(encoding="utf-8"))
    for pid, m in got.items():
        assert m["place_id"] == pid
        assert m["business_status"] in resolve_venues.STATUS_FROM_GOOGLE
        assert set(m) == set(fetch_google_ratings.flatten({})) | {"checked"}


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_footer_reads_its_years_and_dates_from_the_rows():
    """It said "Michelin 2025" by hand, long after stars back to 2006 were added."""
    payload = {"generated_at": "2026-12-25T00:00:00", "counts": {"venues": 2, "mappable": 1}, "venues": [
        {"status_source": "google: OPERATIONAL, checked 2026-11-09",
         "recognition": [{"source": "michelin", "year": 2006}, {"source": "nyt", "year": 2026}]},
        {"status_source": None, "recognition": [{"source": "michelin", "year": 2025}, {"source": "nyt", "year": None}]}]}
    start = JS.index("function provenance(")
    fn = JS[start:JS.index("\n}\n", start) + 2]
    out = subprocess.run(["node", "-e", f"{fn}\nconsole.log(provenance({json.dumps(payload)}))"],
                         capture_output=True, encoding="utf-8", check=True, timeout=20).stdout
    assert "Michelin Guide 2006–2025, James Beard Foundation awards, " in out
    assert "best-restaurant lists 2026. " in out
    assert "last checked 2026-11-09. 1 of 2 venues" in out


@pytest.mark.parametrize("address, point, moved", [
    ("28 Liberty St, New York, NY 10005", (40.62, -74.0), True),       # the listing's geocoding was wrong
    ("28 Liberty St, New York, NY 10005", (40.7018, -74.0), False),    # 200 m: the same building, seen differently
    ("30 Rockefeller Plaza, New York, NY 10112", (40.62, -74.0), False),  # another branch says nothing about ours
    ("28 Liberty St, Brooklyn, NY 11201", (40.62, -74.0), False)])
def test_a_map_dot_far_from_its_own_address_moves_to_googles_point(address, point, moved):
    """Folk, on 6th Avenue in Brooklyn, was drawn on 6th Avenue in Manhattan, 9 km away."""
    ours = {"address": "28 Liberty St., Manhattan, NY, 10005", "lat": 40.7, "lng": -74.0}
    assert resolve_venues.misplaced(ours, answer(address=address, lat=point[0], lng=point[1])) is moved


def test_the_house_number_of_an_address_that_repeats_it():
    assert resolve_venues.house_number("53 W. 53rd St., Manhattan, NY, 10019") == "53"
    assert resolve_venues.house_number("Hudson River Park, 25 Eleventh Ave.") == "25"
    assert resolve_venues.house_number("Lincoln Center") is None


def test_no_published_map_dot_is_far_from_googles_point_for_its_address():
    google = json.loads((ROOT / "data/raw/nyc_eats/google.json").read_text(encoding="utf-8"))
    venues = json.loads((ROOT / "docs/data/venues.json").read_text(encoding="utf-8"))["venues"]
    assert [v["name"] for v in venues if v["place_id"] in google
            and resolve_venues.misplaced(v, google[v["place_id"]])] == []
