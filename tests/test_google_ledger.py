"""Billed Places calls were invisible to the free-allowance cap.

omakase, nyc-restaurants and nyc-eats bill one Google account, but until 2026-12
only nyc-eats counted its calls, so a resolve or ratings run here could spend the
allowance nyc-eats' cap believed it still had. Every request `get()` sends is now
counted in the shared ledger first, and the cap stops the run before sending.
"""
import json
import os
from pathlib import Path

import pytest

import fetch_google_ratings as F
import google_ledger as G


class _Resp:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return json.dumps(self.body).encode()


def _counts():
    p = Path(os.environ["NYC_GOOGLE_LEDGER"])
    return json.loads(p.read_text(encoding="utf-8"))["months"][G.billing_month()]


def test_text_search_is_counted_before_it_is_sent(monkeypatch):
    seen = []

    def fake_open(u, timeout):
        seen.append(_counts()["legacy_text_search"])  # already counted when the request goes out
        return _Resp({"status": "ZERO_RESULTS"})

    monkeypatch.setattr(F.urllib.request, "urlopen", fake_open)
    F.get(F.TEXT_URL, {"query": "x", "key": "k"})
    assert seen == [1]
    assert _counts() == {"legacy_text_search": 1, "legacy_contact_data": 1,
                         "legacy_atmosphere_data": 1}


def test_details_count_only_the_data_skus_their_fields_reach():
    assert F.billed_skus(F.DETAILS_URL, {"fields": F.DETAIL_FIELDS}) == [
        "legacy_place_details", "legacy_atmosphere_data"]


def test_every_retry_is_counted(monkeypatch):
    monkeypatch.setattr(F.time, "sleep", lambda s: None)
    monkeypatch.setattr(F.urllib.request, "urlopen",
                        lambda u, timeout: _Resp({"status": "OVER_QUERY_LIMIT"}))
    F.get(F.TEXT_URL, {"query": "x", "key": "k"}, tries=3)
    assert _counts()["legacy_text_search"] == 3


def test_the_cap_sends_nothing_and_stops_the_run(monkeypatch):
    p = Path(os.environ["NYC_GOOGLE_LEDGER"])
    p.write_text(json.dumps({"months": {G.billing_month(): {"legacy_text_search": G.CAP}}}),
                 encoding="utf-8")
    monkeypatch.setattr(F.urllib.request, "urlopen",
                        lambda *a, **k: pytest.fail("a request was sent past the cap"))
    with pytest.raises(G.QuotaExhausted):
        F.fetch_one("s", "Name", None, None, 40.7, -74.0, "k")
    assert _counts() == {"legacy_text_search": G.CAP}  # nothing else counted either


def test_an_unknown_endpoint_is_refused_rather_than_sent_uncounted():
    with pytest.raises(ValueError, match="no billing rule"):
        F.billed_skus("https://maps.googleapis.com/maps/api/place/nearbysearch/json", {})
