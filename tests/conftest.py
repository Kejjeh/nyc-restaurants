import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pytest


@pytest.fixture(autouse=True)
def _private_google_ledger(tmp_path, monkeypatch):
    """No test may count into the owner's real shared ledger (~/.nyceats/quota_ledger.json)."""
    monkeypatch.setenv("NYC_GOOGLE_LEDGER", str(tmp_path / "google_ledger.json"))
