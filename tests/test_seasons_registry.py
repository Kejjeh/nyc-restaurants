"""The archive has to outlive the season that wrote it.

Summer 2026 must stay readable once Winter 2027 is the live roster, so the
registry is a MERGE and never a rewrite: an exporter run speaks only for its own
season code and leaves every other entry exactly as it found it.
"""
import json
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
# Both written out: season.json moves on to the next season, and these are about the rules.
SUMMER = {"code": "srw26", "label": "Summer 2026", "year": 2026, "start": "2026-07-20",
          "book_by": "2026-08-16", "end": "2026-09-06", "min_rows": 400, "_doc": "not published"}
WINTER = {"code": "wrw27", "label": "Winter 2027", "year": 2027,
          "start": "2027-01-18", "book_by": "2027-01-24", "end": "2027-02-07",
          "min_rows": 400}


def test_update_registry_creates_the_registry_from_nothing():
    from export_site_data import update_registry

    [e] = update_registry(None, SUMMER, date(2026, 8, 14))
    assert e == {"code": "srw26", "label": "Summer 2026", "year": 2026,
                 "start": "2026-07-20", "book_by": "2026-08-16",
                 "end": "2026-09-06", "status": "live",
                 "file": "seasons/srw26.json"}
    # min_rows and _doc are build-time facts, not published ones
    assert "min_rows" not in e and "_doc" not in e
    assert update_registry([], SUMMER, "2026-08-14") == [e]


def test_update_registry_upserts_its_own_code_and_leaves_a_foreign_season_alone():
    from export_site_data import update_registry

    winter = update_registry(None, WINTER, date(2027, 1, 20))
    both = update_registry(winter, SUMMER, date(2027, 1, 20))
    assert [e["code"] for e in both] == ["wrw27", "srw26"]   # newest end first
    assert both[0] == winter[0]                              # untouched, incl. status
    assert both[1]["status"] == "archived"

    # a second run of the same season rewrites only its own row
    relabelled = {**SUMMER, "label": "Summer 2026 (archive)"}
    again = update_registry(both, relabelled, date(2027, 1, 20))
    assert len(again) == 2 and again[0] == winter[0]
    assert again[1]["label"] == "Summer 2026 (archive)"

    # a hand-added entry for a season this pipeline never built survives too
    hand = [{"code": "srw25", "label": "Summer 2025", "year": 2025,
             "start": "2025-07-21", "book_by": "2025-08-17", "end": "2025-08-17",
             "status": "archived", "file": "seasons/srw25.json"}]
    merged = update_registry(hand + both, WINTER, date(2027, 1, 20))
    assert [e["code"] for e in merged] == ["wrw27", "srw26", "srw25"]
    assert merged[2] == hand[0]


def test_update_registry_archives_a_season_the_day_after_it_ends():
    from export_site_data import update_registry

    def status(today):
        return update_registry(None, SUMMER, today)[0]["status"]

    assert status(date(2026, 8, 14)) == "live"
    assert status(date(2026, 9, 6)) == "live"      # the last extension day counts
    assert status(date(2026, 9, 7)) == "archived"
    assert status("2026-09-07") == "archived"      # ISO string, same answer


def payload_of(n, stamp="2026-08-14T00:00:00+00:00"):
    return {"generated_at": stamp,
            "restaurants": [{"slug": f"r{i}", "tags": [], "offsite_tags": [],
                             "rank": None, "recognition": [], "lat": None,
                             "lng": None, "subway": {}, "google": None}
                            for i in range(n)],
            "book_by": "2026-08-16", "google_mean": 4.5}


def exporter(monkeypatch, tmp_path, payload, *argv):
    """main() pointed at a throwaway docs/data, since it writes two files."""
    import export_site_data as e

    monkeypatch.setattr(e, "DOCS_DATA", tmp_path)
    monkeypatch.setattr(e, "SEASON", SUMMER["code"])
    monkeypatch.setattr(e, "SEASON_FACTS", SUMMER)
    monkeypatch.setattr(e, "build_payload",
                        lambda: (payload["p"], {"verified": 0, "estimate": 0,
                                                "none": 0, "urgent": 0,
                                                "outdoor_licensed": 0,
                                                "outdoor_described_only": 0}, 0, 0))
    monkeypatch.setattr(sys, "argv", ["export_site_data.py", *argv])
    return e


def test_main_writes_the_season_payload_and_the_registry_and_nothing_else(
    tmp_path, monkeypatch
):
    state = {"p": payload_of(100)}
    e = exporter(monkeypatch, tmp_path, state, "--quiet")
    e.main()

    season = tmp_path / "seasons" / "srw26.json"
    assert len(json.loads(season.read_text(encoding="utf-8"))["restaurants"]) == 100
    # one season, one file: a second copy is a second thing to go stale
    assert sorted(p.relative_to(tmp_path).as_posix()
                  for p in tmp_path.rglob("*.json")) == ["seasons.json", "seasons/srw26.json"]

    reg = json.loads((tmp_path / "seasons.json").read_text(encoding="utf-8"))["seasons"]
    assert [s["code"] for s in reg] == ["srw26"]
    assert reg[0]["file"] == "seasons/srw26.json"

    # a season this build knows nothing about is still there afterwards
    (tmp_path / "seasons.json").write_text(json.dumps({"seasons": reg + [
        {"code": "srw25", "label": "Summer 2025", "year": 2025,
         "start": "2025-07-21", "book_by": "2025-08-17", "end": "2025-08-17",
         "status": "archived", "file": "seasons/srw25.json"}]}), encoding="utf-8")
    state["p"] = payload_of(101)
    e.main()
    reg = json.loads((tmp_path / "seasons.json").read_text(encoding="utf-8"))["seasons"]
    assert [s["code"] for s in reg] == ["srw26", "srw25"]


def test_check_names_both_targets_and_writes_nothing(tmp_path, monkeypatch, capsys):
    e = exporter(monkeypatch, tmp_path, {"p": payload_of(100)}, "--check")
    e.main()

    assert not (tmp_path / "seasons").exists()
    assert not (tmp_path / "seasons.json").exists()
    printed = capsys.readouterr().out
    assert "seasons/srw26.json" in printed.replace("\\", "/")
    assert "seasons.json" in printed


def test_registry_only_corrects_the_status_and_writes_no_payload(
    tmp_path, monkeypatch
):
    """The one fact that goes stale on the shelf, with a way to fix it that
    cannot rewrite the history beside it.

    `status` is derived from the build date, so a season that ends after its
    last successful build stays marked `live` — summer 2026 did, for eleven
    days. A full re-export would correct it and restate every published grade
    on the way past: the rubric's window component is measured from
    `scoring_day()`, which agrees with other post-season runs but not with the
    mid-season snapshot actually on the shelf.

    So this asserts the two halves separately: the status moves, and nothing
    else is written at all.
    """
    state = {"p": payload_of(100)}
    e = exporter(monkeypatch, tmp_path, state, "--quiet")
    e.main()
    season = (tmp_path / "seasons" / "srw26.json").read_bytes()

    # The season has since ended; build_payload must not even be consulted.
    reg = json.loads((tmp_path / "seasons.json").read_text(encoding="utf-8"))["seasons"]
    reg[0]["status"] = "live"
    (tmp_path / "seasons.json").write_text(json.dumps({"seasons": reg}), encoding="utf-8")

    def boom():
        raise AssertionError("--registry-only must not build a payload")

    e2 = exporter(monkeypatch, tmp_path, state, "--registry-only", "--quiet")
    monkeypatch.setattr(e2, "build_payload", boom)
    monkeypatch.setattr(e2, "date", _FrozenDate)
    e2.main()

    reg = json.loads((tmp_path / "seasons.json").read_text(encoding="utf-8"))["seasons"]
    assert reg[0]["status"] == "archived"
    assert (tmp_path / "seasons" / "srw26.json").read_bytes() == season


class _FrozenDate(date):
    """A day after srw26's end, so the status has something to move to."""
    @classmethod
    def today(cls):
        return date(2026, 9, 17)


def test_registry_only_check_writes_nothing(tmp_path, monkeypatch, capsys):
    e = exporter(monkeypatch, tmp_path, {"p": payload_of(100)},
                 "--registry-only", "--check")
    monkeypatch.setattr(e, "date", _FrozenDate)
    e.main()
    assert not (tmp_path / "seasons.json").exists()
    assert not (tmp_path / "seasons").exists()
    assert "archived" in capsys.readouterr().out


def test_shrink_guard_measures_against_the_season_file(tmp_path, monkeypatch):
    state = {"p": payload_of(100)}
    e = exporter(monkeypatch, tmp_path, state, "--quiet")
    e.main()
    state["p"] = payload_of(40)
    with pytest.raises(SystemExit, match="100 -> 40"):
        e.main()
    season = tmp_path / "seasons" / "srw26.json"
    assert len(json.loads(season.read_text(encoding="utf-8"))["restaurants"]) == 100


# ------------------------------------------------- the page needs the registry

APP_JS = (ROOT / "docs" / "app.js").read_text(encoding="utf-8")


@pytest.mark.parametrize("reply,outcome", [
    ('{"seasons": [{"code": "srw26", "file": "seasons/srw26.json"}]}', "srw26"),
    ('{"seasons": []}', "it lists no seasons"),
    ('{}', "it lists no seasons"),
    ('null', "it lists no seasons"),
    ('{"seasons": [{"code": "srw26"}]}', "it lists no seasons"),   # names no file
    (None, "HTTP 404"),
])
def test_a_registry_that_cannot_be_used_is_an_error_not_an_empty_list(reply, outcome):
    """loadRegistry() used to swallow every failure and return [], and boot then
    opened a second copy of the payload, docs/data/restaurants.json, saying
    nothing. The copy is gone, so a swallowed failure would be a page with no
    season and no reason."""
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    i = APP_JS.index("async function loadRegistry")
    fn = APP_JS[i:APP_JS.index("\n}\n", i) + 2]
    fetch = ("throw new Error('HTTP 404');" if reply is None else f"return {reply};")
    script = (f"const REGISTRY_URL = 'r'; async function fetchJSON() {{ {fetch} }}\n{fn}\n"
              "loadRegistry().then((s) => console.log(s.map((x) => x.code).join()),"
              " (e) => console.log(e.message));")
    out = subprocess.run([node, "-e", script], capture_output=True, text=True,
                         encoding="utf-8", timeout=30)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == outcome


def test_a_broken_registry_is_repaired_without_regrading_a_finished_season():
    """The page prints the command that fixes what it could not load. For the
    registry that must be --registry-only: a full export after a season has
    ended restates every published grade."""
    boot = APP_JS[APP_JS.index("async function boot()"):]
    boot = boot[:boot.index("loadState(")]
    assert boot.index("--registry-only") < boot.index("await loadRegistry()")


def test_the_second_copy_of_the_payload_is_gone():
    assert not (ROOT / "docs" / "data" / "restaurants.json").exists()
    assert "restaurants.json" not in APP_JS
