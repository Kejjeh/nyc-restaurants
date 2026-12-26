"""Rehearse the next Restaurant Week season, offline, in a scratch copy of this repo.

    python tools/rehearse_changeover.py wrw27 "Winter 2027" 2027-01-19 2027-02-11

About a minute. No network, no Google call, and this checkout is not touched. It
answers one question before the real listing opens: if config/season.json named
that season today, would the refresh get through?

1. Copy the repo and point the copy's config/season.json at the new season.
2. Run the tests, as the refresh workflow does before it crawls anything.
3. Swap in an invented listing: most of summer 2026's restaurants back with the new
   season's weeks, a quarter gone, 60 new ones, a third with no menu up yet.
4. Run every step of refresh.py that needs no network.
5. Run the tests again: they also run on every PR after the new data is committed.

What it can't show: the crawl itself, and what the real listing looks like.
"""
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OFFLINE_STEPS = ["build_db", "tag_dishes", "enrich_recognition", "build_venues", "resolve_venues",
                 "export_venues", "export_site_data", "export_places", "diff_report"]


def week_labels(start, end):
    """The listing's own wording, "Week 1 (Jan 19 - Jan 25)", for the whole season."""
    out, day = [], start
    while day <= end:
        last = min(day + datetime.timedelta(days=6), end)
        out.append(f"Week {len(out) + 1} ({day:%b} {day.day} - {last:%b} {last.day})")
        day = last + datetime.timedelta(days=1)
    return out


def invented_listing(snapshot, code, weeks, fetched):
    items = snapshot["items"][: len(snapshot["items"]) * 3 // 4]
    for i, it in enumerate(items):
        it["restaurantInclusionWeek"] = weeks[: 1 + i % len(weeks)]
        it["menuFileUrl"] = re.sub(r"/[sw]rw\d\d/", f"/{code}/", it.get("menuFileUrl") or "") if i % 3 else ""
    new = [{**it, "slug": f"made-up-{i}", "shortTitle": f"Made Up {i}"} for i, it in enumerate(items[:60])]
    return {**snapshot, "items": items + new, "api_total": len(items) + len(new), "fetched": fetched}


def tests(copy):
    """The whole suite, in three parts at once."""
    files = sorted(p.relative_to(copy).as_posix() for p in (copy / "tests").glob("test_*.py"))
    with ThreadPoolExecutor(3) as pool:
        return all(list(pool.map(lambda i: run(copy, "-m", "pytest", "-q", "-p", "no:cacheprovider", *files[i::3],
                                               name=f"tests, part {i + 1} of 3"), range(3))))


def run(copy, *cmd, name=None):
    # encoding controls the reader only. Windows Python otherwise writes its
    # local code page to a pipe, even when the console itself uses Unicode.
    p = subprocess.run([sys.executable, *cmd], cwd=copy, capture_output=True, encoding="utf-8",
                       env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    ok = p.returncode == 0
    print(f"  {'ok  ' if ok else 'FAIL'}  {name or ' '.join(cmd)}", flush=True)
    if not ok:
        print("\n".join("        " + ln for ln in (p.stdout + p.stderr).splitlines()[-25:]))
    return ok


def main(argv):
    if len(argv) != 4:
        print(__doc__)
        return 2
    code, label, start, end = argv
    first, last = datetime.date.fromisoformat(start), datetime.date.fromisoformat(end)
    season = {"code": code, "label": label, "year": first.year, "start": start, "book_by": end, "end": end,
              "min_rows": 400}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        copy = Path(tmp) / "repo"
        shutil.copytree(ROOT, copy, ignore=shutil.ignore_patterns("*.pdf", "__pycache__", ".pytest_cache", "secrets.py"))
        (copy / "config" / "season.json").write_text(json.dumps(season, indent=1), encoding="utf-8")
        print(f"{label} in config/season.json, last season's data")
        ok = tests(copy)

        print(f"an invented {label} listing")
        raw = copy / "data" / "raw" / "listing"
        summer = json.loads((raw / "snapshot-2026-08-10.json").read_text(encoding="utf-8"))
        listing = json.dumps(invented_listing(summer, code, week_labels(first, last), start))
        for name in (f"snapshot-{start}.json", "latest.json"):
            (raw / name).write_text(listing, encoding="utf-8")
        for step in OFFLINE_STEPS:
            ok = run(copy, f"src/{step}.py") and ok
        ok = tests(copy) and ok

        payload = json.loads((copy / "docs" / "data" / "seasons" / f"{code}.json").read_text(encoding="utf-8")) if ok else {}
        if ok:
            print(f"the dashboard would open on {payload['season_label']} with {len(payload['restaurants'])} restaurants")
    print("REHEARSAL PASSED" if ok else "REHEARSAL FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
