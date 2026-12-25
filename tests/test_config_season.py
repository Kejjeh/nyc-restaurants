"""Season facts must come from config/season.json, nowhere else."""
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

GOOD = {
    "code": "srw26", "label": "Summer 2026", "year": 2026,
    "start": "2026-07-20", "book_by": "2026-08-16", "end": "2026-09-06",
    "min_rows": 400,
}


def test_season_constants_load_from_season_json():
    import config

    raw = json.loads((ROOT / "config" / "season.json").read_text(encoding="utf-8"))
    # Whatever season it names: the refresh runs this suite first, so a test that
    # knew the season would stop the first run of the next one.
    assert (config.SEASON, config.SEASON_LABEL, config.SEASON_YEAR, config.SEASON_START,
            config.BOOK_BY, config.PROGRAM_END, config.MIN_ROWS) == tuple(
        raw[k] for k in ("code", "label", "year", "start", "book_by", "end", "min_rows"))


def test_a_winter_season_loads(tmp_path):
    """Bug this prevents (found 2026-12-25, before it could happen): the loader took only
    srwNN, but NYC Tourism files winter menus under wrwNN (wrw25 in January 2025). The
    winter 2027 changeover would have stopped at its first step."""
    import config

    p = tmp_path / "season.json"
    p.write_text(json.dumps({**GOOD, "code": "wrw27", "label": "Winter 2027", "year": 2027, "start": "2027-01-19",
                             "book_by": "2027-02-11", "end": "2027-02-11"}), encoding="utf-8")
    assert config.load_season(p)["code"] == "wrw27"


def test_last_seasons_hand_kept_facts_are_not_used_for_this_one(capsys):
    """Booking targets and transcribed prices belong to one season. Emptying both files by
    hand was a changeover step; forgetting it stamped August end dates on January rows."""
    import config

    ours = {"season": config.SEASON, "slugs": ["a"]}
    assert config.of_this_season(ours, "shortlist.json") is ours
    assert config.of_this_season({"season": "srw99", "slugs": ["a"]}, "shortlist.json") is None
    assert config.of_this_season({"slugs": ["a"]}, "shortlist.json") is None
    assert "shortlist.json is about 'srw99'" in capsys.readouterr().out
    for name in ("shortlist.json", "verified_values.json"):
        assert json.loads((ROOT / "config" / name).read_text(encoding="utf-8"))["season"], name


def test_load_season_rejects_garbage_naming_the_bad_field(tmp_path):
    import config

    def write(**overrides):
        d = {**GOOD, **overrides}
        for k, v in list(d.items()):
            if v is None:
                del d[k]
        p = tmp_path / "season.json"
        p.write_text(json.dumps(d), encoding="utf-8")
        return p

    with pytest.raises(ValueError, match="start"):
        config.load_season(write(start="July 20, 2026"))
    with pytest.raises(ValueError, match="book_by"):
        config.load_season(write(book_by="2026-09-07"))  # after end
    with pytest.raises(ValueError, match="code"):
        config.load_season(write(code="winter2027"))
    with pytest.raises(ValueError, match="min_rows"):
        config.load_season(write(min_rows=None))


def test_exporter_season_constants_flow_from_config_not_local_copies():
    import config
    import export_site_data

    assert export_site_data.SEASON_LABEL is config.SEASON_LABEL
    assert export_site_data.SEASON_YEAR == config.SEASON_YEAR
    assert export_site_data.BOOK_BY is config.BOOK_BY
    assert export_site_data.PROGRAM_END is config.PROGRAM_END
