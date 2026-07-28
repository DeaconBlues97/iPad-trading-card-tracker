"""Scryfall bulk-data ingest into the local catalog DB.

Verified against Scryfall's API docs (July 2026):
- GET https://api.scryfall.com/bulk-data lists bulk files; each entry has a
  `type` (we want "default_cards") and a `download_uri` on *.scryfall.io.
- Every request to api.scryfall.com must send a descriptive User-Agent and an
  Accept header, and stay under ~10 requests/second. The bulk file downloads
  on *.scryfall.io are not rate limited.

The default_cards file is large (hundreds of MB), so it is streamed to disk
and parsed incrementally with ijson rather than loaded into memory.
"""
from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path
from typing import Callable

import ijson
import requests

from .. import config, db

API_BASE = "https://api.scryfall.com"
HEADERS = {"User-Agent": config.USER_AGENT, "Accept": "application/json"}

# Be polite: Scryfall asks for 50-100ms between API requests.
REQUEST_DELAY = 0.1


def _api_get(path: str, **kwargs) -> requests.Response:
    time.sleep(REQUEST_DELAY)
    resp = requests.get(f"{API_BASE}{path}", headers=HEADERS, timeout=60, **kwargs)
    resp.raise_for_status()
    return resp


def get_bulk_info(bulk_type: str = "default_cards") -> dict:
    data = _api_get("/bulk-data").json()
    for entry in data.get("data", []):
        if entry.get("type") == bulk_type:
            return entry
    raise RuntimeError(f"Scryfall bulk-data listing had no entry of type {bulk_type!r}")


def _card_image(card: dict) -> str | None:
    uris = card.get("image_uris")
    if not uris and card.get("card_faces"):
        uris = card["card_faces"][0].get("image_uris")
    if not uris:
        return None
    return uris.get("normal") or uris.get("large") or uris.get("small")


def card_to_row(card: dict) -> tuple | None:
    """Map a Scryfall card object to a catalog row, or None to skip."""
    if card.get("object") != "card":
        return None
    # Skip non-paper-ish oddities like tokens/art series to keep matches clean.
    if card.get("layout") in ("token", "double_faced_token", "art_series", "emblem"):
        return None
    return (
        "mtg",
        card["id"],
        card.get("name", ""),
        card.get("set", ""),
        card.get("set_name", ""),
        str(card.get("collector_number", "")),
        None,  # printed_total (Pokemon-only concept)
        card.get("rarity"),
        card.get("lang", "en"),
        _card_image(card),
        card.get("released_at"),
    )


INSERT_SQL = """
INSERT INTO catalog (game, external_id, name, set_code, set_name, collector_number,
                     printed_total, rarity, lang, image_url, released_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT(game, external_id) DO UPDATE SET
    name = excluded.name, set_code = excluded.set_code,
    set_name = excluded.set_name, collector_number = excluded.collector_number,
    rarity = excluded.rarity, lang = excluded.lang,
    image_url = excluded.image_url, released_at = excluded.released_at
"""


def ingest_file(path: Path, progress: Callable[[int], None] | None = None) -> int:
    """Ingest a Scryfall bulk JSON file (an array of card objects)."""
    conn = db.catalog_db()
    count = 0
    batch: list[tuple] = []
    with open(path, "rb") as f:
        for card in ijson.items(f, "item"):
            row = card_to_row(card)
            if row is None:
                continue
            batch.append(row)
            count += 1
            if len(batch) >= 2000:
                conn.executemany(INSERT_SQL, batch)
                conn.commit()
                batch.clear()
                if progress:
                    progress(count)
    if batch:
        conn.executemany(INSERT_SQL, batch)
    conn.execute(
        "INSERT INTO catalog_meta (key, value) VALUES ('mtg_ingested_at', datetime('now')) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value"
    )
    conn.commit()
    conn.close()
    return count


def ingest(progress: Callable[[str], None] | None = None) -> int:
    """Download the current default_cards bulk file and ingest it."""
    log = progress or (lambda msg: print(msg, file=sys.stderr))
    info = get_bulk_info("default_cards")
    size_mb = info.get("size", 0) / 1e6
    log(f"Downloading Scryfall default_cards ({size_mb:.0f} MB) ...")
    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as tmp:
        tmp_path = Path(tmp.name)
        with requests.get(
            info["download_uri"], headers={"User-Agent": config.USER_AGENT}, stream=True, timeout=300
        ) as resp:
            resp.raise_for_status()
            downloaded = 0
            for chunk in resp.iter_content(chunk_size=1 << 20):
                tmp.write(chunk)
                downloaded += len(chunk)
                if downloaded % (50 << 20) < (1 << 20):
                    log(f"  downloaded {downloaded / 1e6:.0f} MB")
    try:
        log("Ingesting into catalog.db ...")
        count = ingest_file(tmp_path, progress=lambda n: log(f"  ingested {n} cards"))
    finally:
        tmp_path.unlink(missing_ok=True)
    log(f"Done: {count} MTG cards in local catalog.")
    return count


def fetch_prices_by_ids(scryfall_ids: list[str]) -> dict[str, dict]:
    """Fetch current price blocks for up to 75*N cards via POST /cards/collection.

    Returns {scryfall_id: prices_dict}. Missing/not-found ids are omitted.
    """
    out: dict[str, dict] = {}
    for i in range(0, len(scryfall_ids), 75):
        chunk = scryfall_ids[i : i + 75]
        time.sleep(REQUEST_DELAY)
        resp = requests.post(
            f"{API_BASE}/cards/collection",
            headers={**HEADERS, "Content-Type": "application/json"},
            json={"identifiers": [{"id": sid} for sid in chunk]},
            timeout=60,
        )
        resp.raise_for_status()
        for card in resp.json().get("data", []):
            out[card["id"]] = card.get("prices") or {}
    return out
