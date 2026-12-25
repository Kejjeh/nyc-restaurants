"""Where the published dashboard payload is.

Read from the registry, not from config/season.json: between a season changeover
and that season's first build the config names a file nobody has written yet, and
the refresh runs this suite before it crawls. The registry only ever names
seasons that were built. Its first entry is the newest by end date.
"""
import json
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "docs" / "data"
DASHBOARD = DATA / json.loads(
    (DATA / "seasons.json").read_text(encoding="utf-8"))["seasons"][0]["file"]
