"""Collection CRUD, filtering, and CSV import/export."""
from __future__ import annotations

import csv
import io

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from .. import config, db

router = APIRouter(tags=["cards"])

# cards joined with each card's most recent price snapshot
CARDS_SQL = """
SELECT c.*, p.price AS latest_price, p.fetched_at AS latest_price_at,
       p.source AS price_source
FROM cards c
LEFT JOIN (
    SELECT card_id, price, fetched_at, source,
           ROW_NUMBER() OVER (PARTITION BY card_id ORDER BY fetched_at DESC, id DESC) AS rn
    FROM price_history
) p ON p.card_id = c.id AND p.rn = 1
"""

SORTS = {
    "name": "c.name COLLATE NOCASE",
    "set": "c.set_name COLLATE NOCASE, c.collector_number",
    "value": "COALESCE(p.price, 0) * c.quantity",
    "price": "COALESCE(p.price, 0)",
    "quantity": "c.quantity",
    "added": "c.created_at",
    "condition": "c.condition",
}


@router.get("/cards")
def list_cards(
    game: str | None = None,
    set_code: str | None = None,
    rarity: str | None = None,
    condition: str | None = None,
    finish: str | None = None,
    search: str | None = None,
    sort: str = "added",
    dir: str = "desc",
):
    where, params = [], []
    if game:
        where.append("c.game = ?"); params.append(game)
    if set_code:
        where.append("c.set_code = ?"); params.append(set_code)
    if rarity:
        where.append("c.rarity = ?"); params.append(rarity)
    if condition:
        where.append("c.condition = ?"); params.append(condition)
    if finish:
        where.append("c.finish = ?"); params.append(finish)
    if search:
        where.append("(c.name LIKE ? OR c.set_name LIKE ?)")
        params += [f"%{search}%", f"%{search}%"]
    sql = CARDS_SQL
    if where:
        sql += " WHERE " + " AND ".join(where)
    order = SORTS.get(sort, SORTS["added"])
    direction = "ASC" if dir.lower() == "asc" else "DESC"
    sql += f" ORDER BY {order} {direction}"

    conn = db.collection_db()
    rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
    conn.close()
    return rows


@router.get("/cards/facets")
def facets():
    conn = db.collection_db()
    sets = conn.execute(
        "SELECT DISTINCT game, set_code, set_name FROM cards "
        "WHERE set_code IS NOT NULL ORDER BY set_name"
    ).fetchall()
    rarities = conn.execute(
        "SELECT DISTINCT rarity FROM cards WHERE rarity IS NOT NULL ORDER BY rarity"
    ).fetchall()
    conn.close()
    return {
        "sets": [dict(r) for r in sets],
        "rarities": [r["rarity"] for r in rarities],
        "conditions": config.CONDITIONS,
        "finishes": config.FINISHES,
    }


class CardUpdate(BaseModel):
    name: str | None = None
    set_name: str | None = None
    set_code: str | None = None
    collector_number: str | None = None
    rarity: str | None = None
    finish: str | None = None
    condition: str | None = None
    language: str | None = None
    quantity: int | None = None
    purchase_price: float | None = None
    purchase_date: str | None = None
    notes: str | None = None


@router.put("/cards/{card_id}")
def update_card(card_id: int, payload: CardUpdate):
    fields = {k: v for k, v in payload.model_dump(exclude_unset=True).items()}
    if not fields:
        raise HTTPException(400, "No fields to update")
    if fields.get("quantity") is not None and fields["quantity"] < 0:
        raise HTTPException(400, "quantity must be >= 0")
    conn = db.collection_db()
    sets = ", ".join(f"{k} = ?" for k in fields)
    cur = conn.execute(
        f"UPDATE cards SET {sets}, updated_at = datetime('now') WHERE id = ?",
        [*fields.values(), card_id],
    )
    conn.commit()
    if cur.rowcount == 0:
        conn.close()
        raise HTTPException(404, "Card not found")
    row = conn.execute(CARDS_SQL + " WHERE c.id = ?", (card_id,)).fetchone()
    conn.close()
    return dict(row)


@router.delete("/cards/{card_id}")
def delete_card(card_id: int):
    conn = db.collection_db()
    cur = conn.execute("DELETE FROM cards WHERE id = ?", (card_id,))
    conn.commit()
    conn.close()
    if cur.rowcount == 0:
        raise HTTPException(404, "Card not found")
    return {"deleted": card_id}


CSV_COLUMNS = [
    "game", "name", "set_name", "set_code", "collector_number", "rarity",
    "finish", "condition", "language", "quantity", "purchase_price",
    "purchase_date", "notes", "external_id", "image_url",
]


@router.get("/cards/export.csv")
def export_csv():
    conn = db.collection_db()
    rows = conn.execute("SELECT * FROM cards ORDER BY game, set_name, name").fetchall()
    conn.close()
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=CSV_COLUMNS, extrasaction="ignore")
    writer.writeheader()
    for r in rows:
        writer.writerow({k: r[k] for k in CSV_COLUMNS})
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=collection.csv"},
    )


@router.post("/cards/import")
async def import_csv(file: UploadFile = File(...)):
    text = (await file.read()).decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames or "name" not in reader.fieldnames:
        raise HTTPException(400, "CSV needs a header row with at least 'game' and 'name'")
    conn = db.collection_db()
    created, errors = 0, []
    for i, row in enumerate(reader, start=2):
        game = (row.get("game") or "").strip().lower()
        name = (row.get("name") or "").strip()
        if game not in ("mtg", "pokemon") or not name:
            errors.append(f"line {i}: need game (mtg|pokemon) and name")
            continue
        try:
            qty = max(0, int(float(row.get("quantity") or 1)))
        except ValueError:
            qty = 1
        price_raw = row.get("purchase_price")
        try:
            price = float(price_raw) if price_raw not in (None, "") else None
        except ValueError:
            price = None
        conn.execute(
            "INSERT INTO cards (game, name, set_name, set_code, collector_number, rarity, "
            "finish, condition, language, quantity, purchase_price, purchase_date, notes, "
            "external_id, image_url) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                game, name,
                row.get("set_name") or None, row.get("set_code") or None,
                row.get("collector_number") or None, row.get("rarity") or None,
                (row.get("finish") or "normal").lower(),
                (row.get("condition") or "NM").upper(),
                (row.get("language") or "en").lower(),
                qty, price,
                row.get("purchase_date") or None, row.get("notes") or None,
                row.get("external_id") or None, row.get("image_url") or None,
            ),
        )
        created += 1
    conn.commit()
    conn.close()
    return {"created": created, "errors": errors}
