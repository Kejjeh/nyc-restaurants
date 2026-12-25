"""A Michelin star last held in 2009 was about to be published as a current one.

The dashboard's exporter marked every Michelin and NYT badge "current" on the
reasoning that an annual guide is always current. That was true while
michelin.json held the 2025 edition and nothing else. The 2006-2024 star history
(e7d06ec) broke it, and nobody saw because the published srw26 payload predates
the history: only the NEXT export carries it.

Reproduced on 2026-12-25 by building the payload from the committed database and
writing nothing. Twelve restaurants led with a star they no longer hold --
JoJo's from 2009, Perry Street's from 2010 -- each marked "This year or last",
each scored at the full 100 of a star held today, and each drawn by app.js as a
bare "Michelin star" with no year. That is issue 3's own bug, moved from the
data to the display.

Three things are pinned: only the newest edition of a guide is current; the row
pill dates anything older; and a payload exported before `is_latest` existed
(the archived srw26 one) renders exactly as it did.
"""
import json
import shutil
import sqlite3
import subprocess
from pathlib import Path

import pytest

import export_site_data as e

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / "docs" / "app.js").read_text(encoding="utf-8")
DB = ROOT / "data" / "processed" / "restaurant_week.sqlite"
NODE = shutil.which("node")

NEWEST = {"michelin": 2025, "nyt": 2026, "james_beard": 2026}


# --------------------------------------------------------------- the exporter

@pytest.mark.parametrize("source,year,era", [
    ("michelin", 2025, "current"),
    ("michelin", 2024, "recent"),
    ("michelin", 2014, "past"),
    ("michelin", 2009, "historic"),
    ("nyt", 2026, "current"),
    ("nyt", 2023, "recent"),
    ("james_beard", 2026, "current"),
    ("james_beard", 1991, "historic"),
    ("michelin", None, None),          # undated is unknown, not current
])
def test_only_the_newest_edition_of_a_guide_is_current(monkeypatch, source, year, era):
    monkeypatch.setattr(e, "SEASON_YEAR", 2026)
    assert e.era_for(source, year, NEWEST) == era


def test_the_newest_edition_stays_current_after_the_year_turns(monkeypatch):
    """A winter 2027 build against the 2025 guide: two years by the calendar,
    and still the edition in force. A Beard award of the same year has aged."""
    monkeypatch.setattr(e, "SEASON_YEAR", 2027)
    assert e.era_for("michelin", 2025, NEWEST) == "current"
    assert e.era_for("james_beard", 2025, NEWEST) == "recent"


def _recognition_db(recognition, venue_awards):
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE recognition (restaurant_slug, source, level, year,"
                " source_url, match_confidence, matched_name, notes)")
    con.execute("CREATE TABLE venue_awards (source, year)")
    con.executemany("INSERT INTO recognition VALUES (?,?,?,?,NULL,1.0,'X',NULL)",
                    recognition)
    con.executemany("INSERT INTO venue_awards VALUES (?,?)", venue_awards)
    return con


def test_a_held_star_outranks_a_lapsed_one_and_each_says_which_it_is(monkeypatch):
    monkeypatch.setattr(e, "SEASON_YEAR", 2026)
    con = _recognition_db(
        [("held", "michelin", "1 star", 2025), ("held", "michelin", "1 star", 2010),
         ("lost", "michelin", "1 star", 2010)],
        [("michelin", 2010), ("michelin", 2025)])
    badges, _ = e.build_recognition(con, set(), {})
    assert [(b["year"], b["era"], b["is_latest"]) for b in badges["held"]] == [
        (2025, "current", True), (2010, "historic", False)]
    assert [(b["year"], b["era"], b["is_latest"]) for b in badges["lost"]] == [
        (2010, "historic", False)]


def test_the_newest_edition_is_read_from_every_award_not_from_participants(monkeypatch):
    """A season nobody from the newest NYT list joined must not promote the
    list before it."""
    monkeypatch.setattr(e, "SEASON_YEAR", 2026)
    con = _recognition_db([("a", "nyt", "nyt_100_best", 2023)],
                          [("nyt", 2023), ("nyt", 2026)])
    badges, _ = e.build_recognition(con, set(), {})
    assert badges["a"][0]["era"] == "recent"
    assert badges["a"][0]["is_latest"] is False


def test_no_committed_michelin_star_from_an_old_edition_reads_as_current():
    """Over the real database, which is where the defect was."""
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    try:
        newest = e.latest_editions(con)["michelin"]
        badges, _ = e.build_recognition(con, e.load_suppression(), e.load_jb_awards())
    finally:
        con.close()
    old = [(slug, b["year"]) for slug, bs in badges.items() for b in bs
           if b["source"] == "michelin" and b["year"] < newest]
    assert old, "the star history is gone from the database; this proves nothing"
    wrong = [(slug, b["year"]) for slug, bs in badges.items() for b in bs
             if b["source"] == "michelin" and b["year"] < newest and b["is_latest"]]
    assert not wrong, wrong[:5]
    fresh = [(slug, b["year"]) for slug, bs in badges.items() for b in bs
             if b["source"] == "michelin" and b["era"] == "current"
             and e.era_of(b["year"]) != "current" and b["year"] != newest]
    assert not fresh, fresh[:5]


# --------------------------------------------------------------- the row pill

def _pill(group):
    if not NODE:
        pytest.skip("node is not installed")
    i = JS.index("function recogPillText")
    fn = JS[i:JS.index("\n}\n", i) + 2]
    script = ("const RECOG_LABEL = { michelin: 'Michelin' };\n" + fn
              + f"\nprocess.stdout.write(recogPillText({json.dumps(group)}));")
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True,
                         encoding="utf-8", timeout=30)
    assert out.returncode == 0, out.stderr
    return out.stdout


def _star(year, **kw):
    return {"source": "michelin", "tier": "Michelin star", "year": year, **kw}


@pytest.mark.parametrize("group,text", [
    ([_star(2025, is_latest=True)], "Michelin star"),
    ([_star(2009, is_latest=False)], "Michelin star ’09"),
    # An export from before the field existed: unknown is not "old".
    ([_star(2025)], "Michelin star"),
    # "Michelin star ×3" says three stars. Three editions with one star do not.
    ([_star(2009, is_latest=False), _star(2008, is_latest=False),
      _star(2006, is_latest=False)], "Michelin star ’09"),
    # James Beard is an event: always dated, and repeats are repeats.
    ([{"source": "james_beard", "tier": "James Beard winner", "year": 2026,
       "is_latest": True}], "James Beard winner ’26"),
    ([{"source": "james_beard", "tier": "James Beard nominee", "year": 1996},
      {"source": "james_beard", "tier": "James Beard nominee", "year": 1994}],
     "James Beard nominee ’96 ×2"),
])
def test_the_pill_dates_an_honour_unless_it_is_the_newest_edition(group, text):
    assert _pill(group) == text


def test_the_row_uses_that_text():
    """The function being right and the row using it are two different facts."""
    assert "recogPillText(grp)" in JS


def test_the_recency_filter_no_longer_says_michelin_never_ages():
    assert "Only James Beard ages here" not in JS
