"""Pokemon TCG API (pokemontcg.io) catalog ingest.

Verified against docs.pokemontcg.io (July 2026):
- Base URL https://api.pokemontcg.io/v2; API key via the X-Api-Key header.
  Without a key: 1000 requests/day; with a key: 20,000/day. Throttled to
  ~30 requests/minute either way, so the ingest paces itself.
- GET /cards is paginated (page, pageSize<=250) with a Lucene-like `q` query.
- Card objects carry set info (id, name, ptcgoCode, printedTotal), a `number`
  (the left half of the printed "4/102"), images, and tcgplayer / cardmarket
  price blocks.

There is no bulk file, so first-run ingest walks all pages once (~20k+ cards,
~80-100 requests, a few minutes at the 30/min throttle) and caches everything
locally. Re-runs refresh in place.
"""
from __future__ import annotations

import sys
import time
from typing import Callable

import requests

from .. import config, db

API_BASE = "https://api.pokemontcg.io/v2"
PAGE_SIZE = 250
# 30 requests/minute -> one every 2s keeps us safely under the throttle.
REQUEST_DELAY = 2.1


def _headers() -> dict:
    headers = {"User-Agent": config.USER_AGENT, "Accept": "application/json"}
    if config.POKEMONTCG_API_KEY:
        headers["X-Api-Key"] = config.POKEMONTCG_API_KEY
    return headers


def _get(path: str, params: dict, retries: int = 4) -> dict:
    delay = REQUEST_DELAY
    for attempt in range(retries):
        time.sleep(delay)
        resp = requests.get(f"{API_BASE}{path}", headers=_headers(), params=params, timeout=90)
        if resp.status_code == 429:
            delay = min(delay * 2, 60)
            continue
        resp.raise_for_status()
        return resp.json()
    resp.raise_for_status()
    return {}


def card_to_row(card: dict) -> tuple:
    from .matcher import normalize_number

    cset = card.get("set") or {}
    images = card.get("images") or {}
    return (
        "pokemon",
        card["id"],  # e.g. "base1-4"
        card.get("name", ""),
        cset.get("id", ""),  # set code = pokemontcg set id, e.g. "base1"
        cset.get("name", ""),
        normalize_number(card.get("number", "")),  # "025" -> "25" for stable lookups
        str(cset.get("printedTotal", "")) or None,
        card.get("rarity"),
        "en",
        images.get("large") or images.get("small"),
        cset.get("releaseDate"),
    )


def ingest(progress: Callable[[str], None] | None = None) -> int:
    """Fetch every card from the Pokemon TCG API into the local catalog."""
    log = progress or (lambda msg: print(msg, file=sys.stderr))
    if not config.POKEMONTCG_API_KEY:
        log("Note: POKEMONTCG_API_KEY not set — ingest still works but shares the "
            "small anonymous rate limit. Get a free key at https://dev.pokemontcg.io/")
    conn = db.catalog_db()
    from .scryfall import INSERT_SQL  # same catalog upsert shape

    page = 1
    total = 0
    while True:
        data = _get("/cards", {
            "page": page,
            "pageSize": PAGE_SIZE,
            "select": "id,name,number,rarity,set,images",
            "orderBy": "set.releaseDate,number",
        })
        cards = data.get("data", [])
        if not cards:
            break
        conn.executemany(INSERT_SQL, [card_to_row(c) for c in cards])
        conn.commit()
        total += len(cards)
        total_count = data.get("totalCount", "?")
        log(f"  page {page}: {total}/{total_count} cards cached")
        if len(cards) < PAGE_SIZE:
            break
        page += 1

    conn.execute(
        "INSERT INTO catalog_meta (key, value) VALUES ('pokemon_ingested_at', datetime('now')) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value"
    )
    conn.commit()
    conn.close()
    log(f"Done: {total} Pokemon cards in local catalog.")
    return total


def fetch_cards_by_ids(card_ids: list[str]) -> dict[str, dict]:
    """Fetch full card objects (incl. price blocks) for a list of ids.

    Batches ids into OR-queries to stay under the 30 req/min throttle.
    Returns {card_id: card_object}.
    """
    out: dict[str, dict] = {}
    CHUNK = 40
    for i in range(0, len(card_ids), CHUNK):
        chunk = card_ids[i : i + CHUNK]
        q = " OR ".join(f"id:{cid}" for cid in chunk)
        data = _get("/cards", {"q": q, "pageSize": PAGE_SIZE,
                               "select": "id,name,tcgplayer,cardmarket"})
        for card in data.get("data", []):
            out[card["id"]] = card
    return out


def pick_tcgplayer_price(card: dict, finish: str) -> tuple[float, str] | None:
    """Pick the best USD market price for a finish from a card's tcgplayer block.

    Returns (price, variant_used) or None. Falls back to cardmarket trend (EUR)
    handled by the caller.
    """
    prices = ((card.get("tcgplayer") or {}).get("prices")) or {}
    preference = {
        "normal": ["normal", "unlimited", "1stEditionNormal", "holofoil"],
        "foil": ["holofoil", "1stEditionHolofoil", "reverseHolofoil", "normal"],
        "reverse": ["reverseHolofoil", "holofoil", "normal"],
        "etched": ["holofoil", "normal"],
    }.get(finish, ["normal", "holofoil"])
    for variant in preference + list(prices.keys()):
        block = prices.get(variant)
        if not block:
            continue
        price = block.get("market") or block.get("mid") or block.get("low")
        if price:
            return float(price), variant
    return None


def pick_cardmarket_price(card: dict) -> float | None:
    prices = ((card.get("cardmarket") or {}).get("prices")) or {}
    price = prices.get("trendPrice") or prices.get("averageSellPrice")
    return float(price) if price else None
