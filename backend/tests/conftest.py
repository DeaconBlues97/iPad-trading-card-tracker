import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture()
def temp_dbs(tmp_path, monkeypatch):
    """Point both databases at a temp directory for isolated tests."""
    from app import config
    monkeypatch.setattr(config, "COLLECTION_DB", tmp_path / "collection.db")
    monkeypatch.setattr(config, "CATALOG_DB", tmp_path / "catalog.db")
    # matcher caches the fuzzy-name index per catalog version; clear between tests
    from app.carddb import matcher
    matcher._name_index.cache_clear()
    return tmp_path
