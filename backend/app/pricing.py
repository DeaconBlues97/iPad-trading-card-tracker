"""Market price refresh + dashboard analytics.

Prices are always appended to price_history — never overwritten — so value
can be charted over time. A refresh runs as a background thread; the router
exposes its progress for the UI's progress bar.

Sources:
- MTG: Scryfall POST /cards/collection (75 ids per request), prices.usd /
  usd_foil / usd_etched by finish. Source 'scryfall', USD.
- Pokemon: pokemontcg.io card objects; tcgplayer market price by finish
  (source 'tcgplayer', USD) with cardmarket trend fallback (source
  'cardmarket', EUR). EUR entries are kept in their own currency — the
  dashboard reports them separately rather than pretending an FX rate.
"""
from __future__ import annotations

import threading
from collections import defaultdict
from datetime import datetime, timezone

from . import db
from .carddb import pokemon, scryfall

_job_lock = threading.Lock()
job_state: dict = {
    "running": False,
    "total": 0,
    "done": 0,
    "updated": 0,
    "skipped": 0,
    "errors": [],
    "started_at": None,
    "finished_at": None,
}


def _mtg_price_from_block(prices: dict, finish: str) -> float | None:
    order = {
        "normal": ["usd", "usd_foil", "usd_etched"],
        "foil": ["usd_foil", "usd_etched", "usd"],
        "etched": ["usd_etched", "usd_foil", "usd"],
        "reverse": ["usd_foil", "usd"],  # not an MTG finish, but be tolerant
    }.get(finish, ["usd"])
    for key in order:
        value = prices.get(key)
        if value:
            return float(value)
    return None


def _refresh_worker() -> None:
    conn = db.collection_db()
    try:
        rows = conn.execute(
            "SELECT id, game, finish, external_id FROM cards "
            "WHERE external_id IS NOT NULL AND quantity > 0"
        ).fetchall()
        by_game: dict[str, list] = defaultdict(list)
        for r in rows:
            by_game[r["game"]].append(r)
        job_state["total"] = len(rows)

        inserts: list[tuple] = []

        mtg_rows = by_game.get("mtg", [])
        if mtg_rows:
            try:
                price_map = scryfall.fetch_prices_by_ids(
                    sorted({r["external_id"] for r in mtg_rows})
                )
                for r in mtg_rows:
                    prices = price_map.get(r["external_id"])
                    price = _mtg_price_from_block(prices, r["finish"]) if prices else None
                    if price is not None:
                        inserts.append((r["id"], "scryfall", price, "USD"))
                        job_state["updated"] += 1
                    else:
                        job_state["skipped"] += 1
                    job_state["done"] += 1
            except Exception as e:  # keep going with the other game
                job_state["errors"].append(f"scryfall: {e}")
                job_state["done"] += len(mtg_rows)

        pkm_rows = by_game.get("pokemon", [])
        if pkm_rows:
            try:
                card_map = pokemon.fetch_cards_by_ids(
                    sorted({r["external_id"] for r in pkm_rows})
                )
                for r in pkm_rows:
                    card = card_map.get(r["external_id"])
                    price = None
                    if card:
                        picked = pokemon.pick_tcgplayer_price(card, r["finish"])
                        if picked:
                            inserts.append((r["id"], "tcgplayer", picked[0], "USD"))
                            price = picked[0]
                        else:
                            cm = pokemon.pick_cardmarket_price(card)
                            if cm is not None:
                                inserts.append((r["id"], "cardmarket", cm, "EUR"))
                                price = cm
                    if price is not None:
                        job_state["updated"] += 1
                    else:
                        job_state["skipped"] += 1
                    job_state["done"] += 1
            except Exception as e:
                job_state["errors"].append(f"pokemontcg: {e}")
                job_state["done"] += len(pkm_rows)

        if inserts:
            conn.executemany(
                "INSERT INTO price_history (card_id, source, price, currency) "
                "VALUES (?, ?, ?, ?)",
                inserts,
            )
            conn.commit()
    except Exception as e:
        job_state["errors"].append(str(e))
    finally:
        conn.close()
        job_state["finished_at"] = datetime.now(timezone.utc).isoformat()
        job_state["running"] = False


def start_refresh() -> bool:
    """Start a background refresh. Returns False if one is already running."""
    with _job_lock:
        if job_state["running"]:
            return False
        job_state.update(
            running=True, total=0, done=0, updated=0, skipped=0, errors=[],
            started_at=datetime.now(timezone.utc).isoformat(), finished_at=None,
        )
    threading.Thread(target=_refresh_worker, daemon=True).start()
    return True


# ---------------------------------------------------------------- dashboard

LATEST_SQL = """
SELECT c.id, c.game, c.name, c.set_name, c.set_code, c.collector_number,
       c.quantity, c.finish, c.purchase_price, c.image_url,
       p.price AS latest_price, p.currency, p.fetched_at AS latest_at,
       prev.price AS prev_price
FROM cards c
LEFT JOIN (
    SELECT card_id, price, currency, fetched_at,
           ROW_NUMBER() OVER (PARTITION BY card_id ORDER BY fetched_at DESC, id DESC) AS rn
    FROM price_history
) p ON p.card_id = c.id AND p.rn = 1
LEFT JOIN (
    SELECT card_id, price,
           ROW_NUMBER() OVER (PARTITION BY card_id ORDER BY fetched_at DESC, id DESC) AS rn
    FROM price_history
) prev ON prev.card_id = c.id AND prev.rn = 2
WHERE c.quantity > 0
"""


def dashboard() -> dict:
    conn = db.collection_db()
    rows = [dict(r) for r in conn.execute(LATEST_SQL).fetchall()]

    totals = {"USD": 0.0, "EUR": 0.0}
    by_game: dict[str, float] = {"mtg": 0.0, "pokemon": 0.0}
    cost_basis = 0.0
    value_of_costed = 0.0
    movers = []
    for r in rows:
        if r["latest_price"] is not None:
            value = r["latest_price"] * r["quantity"]
            totals[r["currency"] or "USD"] = totals.get(r["currency"] or "USD", 0.0) + value
            if (r["currency"] or "USD") == "USD":
                by_game[r["game"]] += value
        if r["purchase_price"] is not None:
            cost_basis += r["purchase_price"] * r["quantity"]
            if r["latest_price"] is not None and (r["currency"] or "USD") == "USD":
                value_of_costed += r["latest_price"] * r["quantity"]
        if r["latest_price"] is not None and r["prev_price"] not in (None, 0):
            delta = r["latest_price"] - r["prev_price"]
            if abs(delta) > 0.005:
                movers.append({
                    "id": r["id"], "name": r["name"], "game": r["game"],
                    "set_name": r["set_name"], "set_code": r["set_code"],
                    "collector_number": r["collector_number"],
                    "image_url": r["image_url"],
                    "price": r["latest_price"], "prev_price": r["prev_price"],
                    "delta": round(delta, 2),
                    "delta_pct": round(100 * delta / r["prev_price"], 1),
                })
    movers.sort(key=lambda m: m["delta"], reverse=True)
    gainers = [m for m in movers if m["delta"] > 0][:5]
    losers = [m for m in movers if m["delta"] < 0][-5:][::-1]

    # Value over time: for each snapshot date, total of each card's most
    # recent USD price on-or-before that date times its current quantity.
    history = conn.execute(
        "SELECT ph.card_id, date(ph.fetched_at) AS d, ph.price, ph.currency, c.quantity "
        "FROM price_history ph JOIN cards c ON c.id = ph.card_id "
        "WHERE c.quantity > 0 ORDER BY ph.fetched_at"
    ).fetchall()
    dates = sorted({h["d"] for h in history})
    last_price: dict[int, float] = {}
    series = []
    idx = 0
    history_list = list(history)
    for d in dates:
        while idx < len(history_list) and history_list[idx]["d"] <= d:
            h = history_list[idx]
            if (h["currency"] or "USD") == "USD":
                last_price[h["card_id"]] = h["price"] * h["quantity"]
            idx += 1
        series.append({"date": d, "value": round(sum(last_price.values()), 2)})

    last_refresh = conn.execute(
        "SELECT MAX(fetched_at) AS t FROM price_history"
    ).fetchone()["t"]
    priced = sum(1 for r in rows if r["latest_price"] is not None)
    conn.close()

    return {
        "total_usd": round(totals.get("USD", 0.0), 2),
        "total_eur": round(totals.get("EUR", 0.0), 2),
        "by_game": {k: round(v, 2) for k, v in by_game.items()},
        "cost_basis": round(cost_basis, 2),
        "value_of_costed": round(value_of_costed, 2),
        "card_count": len(rows),
        "priced_count": priced,
        "unpriced_count": len(rows) - priced,
        "last_refresh": last_refresh,
        "gainers": gainers,
        "losers": losers,
        "value_over_time": series,
    }


def card_history(card_id: int) -> list[dict]:
    conn = db.collection_db()
    rows = [
        dict(r)
        for r in conn.execute(
            "SELECT source, price, currency, fetched_at FROM price_history "
            "WHERE card_id = ? ORDER BY fetched_at",
            (card_id,),
        )
    ]
    conn.close()
    return rows
