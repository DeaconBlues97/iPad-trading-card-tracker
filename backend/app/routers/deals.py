"""Watchlist CRUD + deal search endpoints."""
from __future__ import annotations

import requests
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .. import config, db
from .. import deals as deals_mod
from . import settings as settings_router

router = APIRouter(tags=["deals"])


@router.get("/watchlist")
def list_watchlist():
    conn = db.collection_db()
    rows = [dict(r) for r in conn.execute(
        "SELECT * FROM watchlist ORDER BY created_at DESC"
    )]
    conn.close()
    return rows


class WatchlistItem(BaseModel):
    game: str
    name: str
    set_code: str | None = None
    collector_number: str | None = None
    external_id: str | None = None
    image_url: str | None = None
    target_price: float | None = None
    min_condition: str = "LP"
    notes: str | None = None


@router.post("/watchlist")
def add_watchlist(item: WatchlistItem):
    if item.game not in ("mtg", "pokemon"):
        raise HTTPException(400, "game must be mtg or pokemon")
    if item.min_condition not in config.CONDITIONS:
        raise HTTPException(400, f"min_condition must be one of {config.CONDITIONS}")
    conn = db.collection_db()
    cur = conn.execute(
        "INSERT INTO watchlist (game, name, set_code, collector_number, external_id, "
        "image_url, target_price, min_condition, notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (item.game, item.name, item.set_code, item.collector_number, item.external_id,
         item.image_url, item.target_price, item.min_condition, item.notes),
    )
    conn.commit()
    row = dict(conn.execute("SELECT * FROM watchlist WHERE id = ?", (cur.lastrowid,)).fetchone())
    conn.close()
    return row


class WatchlistUpdate(BaseModel):
    target_price: float | None = None
    min_condition: str | None = None
    notes: str | None = None


@router.put("/watchlist/{item_id}")
def update_watchlist(item_id: int, payload: WatchlistUpdate):
    fields = payload.model_dump(exclude_unset=True)
    if not fields:
        raise HTTPException(400, "No fields to update")
    if "min_condition" in fields and fields["min_condition"] not in config.CONDITIONS:
        raise HTTPException(400, f"min_condition must be one of {config.CONDITIONS}")
    conn = db.collection_db()
    sets = ", ".join(f"{k} = ?" for k in fields)
    cur = conn.execute(
        f"UPDATE watchlist SET {sets} WHERE id = ?", [*fields.values(), item_id]
    )
    conn.commit()
    if cur.rowcount == 0:
        conn.close()
        raise HTTPException(404, "Watchlist item not found")
    row = dict(conn.execute("SELECT * FROM watchlist WHERE id = ?", (item_id,)).fetchone())
    conn.close()
    return row


@router.delete("/watchlist/{item_id}")
def delete_watchlist(item_id: int):
    conn = db.collection_db()
    cur = conn.execute("DELETE FROM watchlist WHERE id = ?", (item_id,))
    conn.commit()
    conn.close()
    if cur.rowcount == 0:
        raise HTTPException(404, "Watchlist item not found")
    return {"deleted": item_id}


@router.get("/deals")
def find_deals(watchlist_id: int | None = None):
    """Search eBay listings for watchlist items and compare to market value."""
    if not deals_mod.ebay_configured():
        raise HTTPException(
            503,
            "eBay API keys are not configured. Register a (free) application at "
            "developer.ebay.com, then set EBAY_CLIENT_ID and EBAY_CLIENT_SECRET in .env.",
        )
    conn = db.collection_db()
    if watchlist_id is not None:
        rows = conn.execute("SELECT * FROM watchlist WHERE id = ?", (watchlist_id,)).fetchall()
        if not rows:
            conn.close()
            raise HTTPException(404, "Watchlist item not found")
    else:
        rows = conn.execute("SELECT * FROM watchlist ORDER BY created_at DESC").fetchall()
    conn.close()

    threshold = settings_router.get_all()["deal_threshold_pct"]
    results, errors = [], []
    for row in rows:
        try:
            results.append(deals_mod.find_deals_for_item(dict(row), threshold))
        except requests.HTTPError as e:
            status = e.response.status_code if e.response is not None else "?"
            errors.append(f"{row['name']}: eBay API error {status}")
        except requests.RequestException as e:
            errors.append(f"{row['name']}: {e}")
    return {"results": results, "errors": errors, "threshold_pct": threshold}
