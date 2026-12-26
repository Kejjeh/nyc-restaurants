"""Windows encoding failures left the summer database under a winter config."""
import csv
import json
import sqlite3
from functools import partial

import build_db
from tools import rehearse_changeover


def test_unicode_csv_does_not_leave_the_previous_seasons_database(tmp_path, monkeypatch):
    """A name outside cp1252 aborted the CSV before the winter DB replaced summer."""
    db = tmp_path / "processed" / "test.sqlite"
    db.parent.mkdir()
    db.write_bytes(b"previous season")
    output = tmp_path / "restaurants.csv"
    monkeypatch.setattr(build_db, "DB", db)
    monkeypatch.setattr(build_db, "CSV_OUT", output)
    for folder in ("LISTING_DIR", "DETAILS_DIR", "MENUS_DIR"):
        monkeypatch.setattr(build_db, folder, tmp_path)
    # Simulate the Windows default on CI too. Explicit encodings still win.
    monkeypatch.setattr(build_db, "open", partial(open, encoding="cp1252"), raising=False)
    week = "Week 1 (Jan 19 - Jan 25)"
    entry = {"slug": "snow", "shortTitle": "雪 Café", "restaurantInclusionWeek": [week]}
    (tmp_path / "latest.json").write_text(
        json.dumps({"fetched": "2027-01-19", "items": [entry]}), encoding="utf-8")

    build_db.main()

    with output.open(encoding="utf-8", newline="") as f:
        assert next(csv.DictReader(f))["name"] == entry["shortTitle"]
    con = sqlite3.connect(db)
    try:
        assert con.execute("SELECT name, weeks FROM restaurants").fetchone() == (
            entry["shortTitle"], json.dumps([week]))
    finally:
        con.close()


def test_rehearsal_reports_child_output_without_a_decode_error(tmp_path, monkeypatch, capsys):
    """Windows children wrote cp1252 to pipes the rehearsal read as UTF-8."""
    monkeypatch.setenv("PYTHONIOENCODING", "cp1252")
    cmd = "import sys; print('entrée · menu'); print('failed — retry', file=sys.stderr); sys.exit(1)"
    assert not rehearse_changeover.run(tmp_path, "-c", cmd, name="example")
    output = capsys.readouterr().out
    assert "entrée · menu" in output and "failed — retry" in output
