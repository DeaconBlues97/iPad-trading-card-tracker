"""Photo identification + confirmation endpoints."""
from __future__ import annotations

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

from .. import db
from ..carddb import matcher
from ..identify import pipeline

router = APIRouter(tags=["identify"])


@router.post("/identify")
async def identify_photo(
    file: UploadFile = File(...),
    game_hint: str | None = Form(default=None),
):
    raw = await file.read()
    if not raw:
        raise HTTPException(400, "Empty upload")
    try:
        return pipeline.identify_bytes(raw, game_hint=game_hint,
                                       filename=file.filename or "photo.jpg")
    except ValueError as e:
        raise HTTPException(400, str(e))
    except RuntimeError as e:  # e.g. missing API key
        raise HTTPException(503, str(e))


class ConfirmPayload(BaseModel):
    # Either increment an existing row...
    increment_card_id: int | None = None
    # ...or create a new one from a chosen candidate / manual entry.
    game: str | None = None
    external_id: str | None = None
    name: str | None = None
    set_code: str | None = None
    set_name: str | None = None
    collector_number: str | None = None
    rarity: str | None = None
    image_url: str | None = None
    finish: str = "normal"
    condition: str = "NM"
    language: str = "en"
    quantity: int = 1
    purchase_price: float | None = None
    purchase_date: str | None = None
    notes: str | None = None
    photo_path: str | None = None
    identified_confidence: float | None = None


@router.post("/identify/confirm")
def confirm(payload: ConfirmPayload):
    conn = db.collection_db()
    try:
        if payload.increment_card_id is not None:
            row = conn.execute(
                "SELECT id, quantity FROM cards WHERE id = ?",
                (payload.increment_card_id,),
            ).fetchone()
            if not row:
                raise HTTPException(404, "Card to increment not found")
            conn.execute(
                "UPDATE cards SET quantity = quantity + ?, updated_at = datetime('now'), "
                "photo_path = COALESCE(?, photo_path) WHERE id = ?",
                (payload.quantity, payload.photo_path, payload.increment_card_id),
            )
            conn.commit()
            new_qty = row["quantity"] + payload.quantity
            return {"card_id": payload.increment_card_id, "action": "incremented",
                    "quantity": new_qty}

        if not payload.game or not payload.name:
            raise HTTPException(400, "game and name are required to add a card")
        cur = conn.execute(
            "INSERT INTO cards (game, name, set_name, set_code, collector_number, rarity, "
            "finish, condition, language, quantity, purchase_price, purchase_date, notes, "
            "external_id, image_url, photo_path, identified_confidence) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                payload.game, payload.name, payload.set_name, payload.set_code,
                payload.collector_number, payload.rarity, payload.finish,
                payload.condition, payload.language, payload.quantity,
                payload.purchase_price, payload.purchase_date, payload.notes,
                payload.external_id, payload.image_url, payload.photo_path,
                payload.identified_confidence,
            ),
        )
        conn.commit()
        return {"card_id": cur.lastrowid, "action": "created", "quantity": payload.quantity}
    finally:
        conn.close()


@router.get("/catalog/search")
def catalog_search(game: str, q: str, limit: int = 20):
    if game not in ("mtg", "pokemon"):
        raise HTTPException(400, "game must be mtg or pokemon")
    if not q.strip():
        return []
    return matcher.search(game, q, limit=min(limit, 50))


@router.get("/catalog/status")
def catalog_status():
    conn = db.catalog_db()
    meta = {r["key"]: r["value"] for r in conn.execute("SELECT * FROM catalog_meta")}
    counts = {
        r["game"]: r["n"]
        for r in conn.execute("SELECT game, COUNT(*) AS n FROM catalog GROUP BY game")
    }
    conn.close()
    return {"meta": meta, "counts": counts}
