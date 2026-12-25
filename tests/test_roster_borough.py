"""The Borough filter could not find 94 restaurants that had an address and a map position.

An award-only venue often arrives without an address. resolve_venues.apply_cache fills it in
from Google, and nothing read the borough off it afterwards: 43 of the NYT Top 100 were in no
borough, and "Queens" with "NYT Top 100" showed 4 restaurants instead of 21.
"""
import json
from pathlib import Path

import pytest

import resolve_venues
from build_venues import borough_from, postal_key
from config import in_nyc_zip
from test_roster_ratings import venues_db, write_records

ROOT = Path(__file__).resolve().parents[1]
QUEENS = "76-20 Woodside Ave, Elmhurst, NY 11373, USA"


@pytest.fixture
def borough_of(tmp_path_factory):
    def run(address, borough=None):
        con = venues_db(tmp_path_factory.mktemp("db"), [("x", None, "open", None, None, None, address)])
        con.execute("ALTER TABLE venues ADD COLUMN borough TEXT")
        con.execute("UPDATE venues SET borough = ?", (borough,))
        resolve_venues.set_boroughs(con, quiet=True)
        return con.execute("SELECT borough FROM venues").fetchone()[0]
    return run


def test_an_address_that_came_from_google_gets_its_borough(tmp_path, monkeypatch):
    con = venues_db(tmp_path, [("khao-kang", None, "unknown", None, None, None, None)])
    con.execute("ALTER TABLE venues ADD COLUMN borough TEXT")
    con.execute("ALTER TABLE venues ADD COLUMN resolution TEXT")
    write_records(tmp_path / "venues_google", [{
        "slug": "khao-kang", "accepted": True, "reason": "name 1.00",
        "matched": {"place_id": "p", "address": QUEENS, "lat": 40.74, "lng": -73.88,
                    "rating": 4.6, "user_ratings_total": 900, "business_status": "OPERATIONAL"}}])
    monkeypatch.setattr(resolve_venues, "CACHE", tmp_path / "venues_google")
    resolve_venues.apply_cache(con, quiet=True)
    resolve_venues.set_boroughs(con, quiet=True)
    assert con.execute("SELECT borough FROM venues").fetchone()[0] == "Queens"


def test_the_zip_outranks_the_borough_the_source_gave(borough_of):
    """Beard's "New York" for Insa in Brooklyn; the listing's "Queens" for a Lower East Side branch."""
    assert borough_of("328 Douglass St, Brooklyn, NY 11217, USA", "Manhattan") == "Brooklyn"
    assert borough_of("115 Essex St., Manhattan, NY, 10002", "Queens") == "Manhattan"


@pytest.mark.parametrize("address", [None, "David Geffen Hall, Lincoln Center", "151 Avenue C, Bayonne, NJ 07002"])
def test_without_a_new_york_zip_nothing_is_guessed(borough_of, address):
    assert borough_of(address) is None
    assert borough_of(address, "Brooklyn") == "Brooklyn"


def test_the_published_roster_agrees_with_its_own_zips():
    venues = json.loads((ROOT / "docs" / "data" / "venues.json").read_text(encoding="utf-8"))["venues"]
    wrong = [v["name"] for v in venues
             if in_nyc_zip(postal_key(v["address"]) or "") and v["borough"] != borough_from(v["address"])]
    assert wrong == []
