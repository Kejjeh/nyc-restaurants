"""The shared Google ledger: every billed Places call this repo makes, counted before it is sent.

Copied, not imported: the same file is `scripts/shared/google_ledger.py` in Kejjeh/omakase
and `deals/google_ledger.py` in Kejjeh/nyc-deals
(the owner's rule is copy-not-package). Keep the copies identical apart from this paragraph.

Why it exists: omakase, nyc-restaurants, nyc-deals and nyc-eats bill one Google account with one
key, and Google's free allowance is counted per SKU per billing account. Until
2026-12 only nyc-eats counted its calls, so the other repos' calls were invisible
to its 950-a-month cap. All of them now count into one file outside every repo:

    ~/.nyceats/quota_ledger.json     (override: env NYC_GOOGLE_LEDGER)

It is the file nyc-eats already keeps as its ledger mirror; nyc-eats reads the higher
of its committed ledger and this file, per SKU per month, so calls counted here are
seen by its cap and its `plan`. The lock file beside it is taken by every writer.

omakase and nyc-restaurants call the legacy Places API (maps.googleapis.com/maps/api/place/...).
Google bills a legacy call under a request SKU plus a data SKU per kind of field
returned. Those counts are deliberately on the high side:
- Text Search sends no field list, so it is counted as text search + contact data +
  atmosphere data (basic data is free).
- Place Details is counted as details + the data SKUs its `fields` reach.
A call that is counted and then fails costs headroom; a call sent and never counted
could pass the free tier. Only the first mistake is affordable.

Every capped SKU stops at 950 a month (the free tier is 1,000 or more), as in nyc-eats.
Whether the legacy SKUs share a free allowance with the new-API SKUs nyc-eats uses is
not verified; they are counted under their own names so the billing report can be
checked against them. nyc-deals calls the new API (Text Search Pro), counted under the
same name nyc-eats uses, so the two share one 950 cap.
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

CAP = 950
BILLING_TZ = ZoneInfo("America/Los_Angeles")
LOCK_WAIT_S = 30

LEGACY_SKUS = {
    "legacy_text_search", "legacy_place_details",
    "legacy_contact_data", "legacy_atmosphere_data",
}
# Places API (New) SKUs, named as nyc-eats' ledger names them, so both count into one total.
# nyc-deals' lookup (Text Search with id, displayName, location, formattedAddress) is Pro.
NEW_API_SKUS = {"text_search_pro"}
KNOWN_SKUS = LEGACY_SKUS | NEW_API_SKUS

# Legacy Place Details fields by the data SKU they bill (Google's legacy field list).
CONTACT_FIELDS = {"current_opening_hours", "formatted_phone_number", "international_phone_number",
                  "opening_hours", "secondary_opening_hours", "website"}
ATMOSPHERE_FIELDS = {"curbside_pickup", "delivery", "dine_in", "editorial_summary", "price_level",
                     "rating", "reservable", "reviews", "serves_beer", "serves_breakfast",
                     "serves_brunch", "serves_dinner", "serves_lunch", "serves_vegetarian_food",
                     "serves_wine", "takeout", "user_ratings_total", "wheelchair_accessible_entrance"}


class QuotaExhausted(RuntimeError):
    """Raised instead of making a call that would pass the monthly cap. Nothing was sent."""


def ledger_path() -> Path:
    env = os.environ.get("NYC_GOOGLE_LEDGER")
    return Path(env) if env else Path.home() / ".nyceats" / "quota_ledger.json"


def billing_month(now: datetime | None = None) -> str:
    """Google's billing month runs on Pacific time."""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("billing_month needs an aware datetime")
    return now.astimezone(BILLING_TZ).strftime("%Y-%m")


def skus_for_text_search() -> list[str]:
    return ["legacy_text_search", "legacy_contact_data", "legacy_atmosphere_data"]


def skus_for_details(fields: str) -> list[str]:
    names = {f.strip().split("/")[0] for f in fields.split(",") if f.strip()}
    if not names:
        # No field list returns every field, so every data SKU is billed.
        return ["legacy_place_details", "legacy_contact_data", "legacy_atmosphere_data"]
    out = ["legacy_place_details"]
    if names & CONTACT_FIELDS:
        out.append("legacy_contact_data")
    if names & ATMOSPHERE_FIELDS:
        out.append("legacy_atmosphere_data")
    return out


def _read(path: Path) -> dict:
    if not path.exists():
        return {"months": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    if "months" not in data:
        raise ValueError(f"{path} is not a quota ledger (no 'months' key); refusing to guess")
    return data


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def used(sku: str, month: str | None = None, path: Path | None = None) -> int:
    return int(_read(path or ledger_path())["months"].get(month or billing_month(), {}).get(sku, 0))


def reserve(skus: list[str], *, now: datetime | None = None, path: Path | None = None) -> None:
    """Count one call against each SKU, all or none, or raise QuotaExhausted counting nothing."""
    unknown = [s for s in skus if s not in KNOWN_SKUS]
    if unknown:
        raise ValueError(f"unknown SKU {unknown!r}; add it to KNOWN_SKUS first")
    path = path or ledger_path()
    month = billing_month(now)
    with _FileLock(path.with_suffix(".lock")):
        data = _read(path)
        counts = data["months"].setdefault(month, {})
        for sku in skus:
            n = int(counts.get(sku, 0))
            if n + 1 > CAP:
                raise QuotaExhausted(
                    f"{sku}: {n} of {CAP} calls already used in {month} across omakase, "
                    f"nyc-restaurants, nyc-deals and nyc-eats ({path}). Nothing was sent.")
        for sku in skus:
            counts[sku] = int(counts.get(sku, 0)) + 1
        data.setdefault("notes", "Shared Google ledger (omakase, nyc-restaurants, nyc-deals, nyc-eats); "
                                 "never lower a count.")
        _write(path, data)


class _FileLock:
    """A lock file created exclusively. A stale one (a killed run) is reported, never broken."""

    def __init__(self, path: Path):
        self.path = path

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        deadline = time.monotonic() + LOCK_WAIT_S
        while True:
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, str(os.getpid()).encode())
                os.close(fd)
                return self
            except FileExistsError:
                if time.monotonic() > deadline:
                    raise RuntimeError(
                        f"{self.path} has been held for {LOCK_WAIT_S}s. If no Google fetch is running "
                        "in omakase, nyc-restaurants, nyc-deals or nyc-eats, a killed run left it behind: "
                        "delete it and run again.") from None
                time.sleep(0.05)

    def __exit__(self, *exc):
        self.path.unlink(missing_ok=True)
