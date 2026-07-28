"""End-to-end identification: preprocess -> cache check -> vision -> match.

Results are cached in identify_cache keyed by the SHA-256 of the original
image bytes, so re-processing the same photo costs nothing.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from .. import config, db
from ..carddb import matcher
from . import preprocess, vision


def _save_photo(raw_bytes: bytes, image_hash: str, suffix: str = ".jpg") -> str:
    config.PHOTOS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d")
    path = config.PHOTOS_DIR / f"{stamp}_{image_hash[:16]}{suffix}"
    if not path.exists():
        path.write_bytes(raw_bytes)
    return str(path.relative_to(config.PROJECT_ROOT))


def identify_bytes(raw_bytes: bytes, game_hint: str | None = None,
                   filename: str = "photo.jpg") -> dict:
    """Identify a card photo. Returns extraction, candidates, and bookkeeping."""
    jpeg, card_detected, image_hash = preprocess.prepare_image(raw_bytes)
    suffix = Path(filename).suffix.lower() or ".jpg"
    if suffix not in (".jpg", ".jpeg", ".png", ".webp", ".heic"):
        suffix = ".jpg"
    photo_path = _save_photo(raw_bytes, image_hash, suffix)

    conn = db.collection_db()
    cached = conn.execute(
        "SELECT result_json FROM identify_cache WHERE image_hash = ?", (image_hash,)
    ).fetchone()
    if cached:
        extraction = json.loads(cached["result_json"])
        from_cache = True
    else:
        extraction = vision.identify_image(jpeg)
        conn.execute(
            "INSERT OR REPLACE INTO identify_cache (image_hash, result_json) VALUES (?, ?)",
            (image_hash, json.dumps(extraction)),
        )
        conn.commit()
        from_cache = False

    game = game_hint or extraction.get("game") or "mtg"
    candidates = matcher.match(
        game=game,
        name=extraction.get("name"),
        set_code=extraction.get("set_code"),
        collector_number=extraction.get("collector_number"),
        base_confidence=extraction.get("confidence", 0.0) or 0.5,
    )

    # If the collection already holds this printing, surface it so the UI can
    # offer "increment quantity" instead of creating a duplicate row.
    existing = None
    if candidates:
        top = candidates[0]
        row = conn.execute(
            "SELECT id, name, set_code, collector_number, quantity, finish, condition "
            "FROM cards WHERE external_id = ? AND game = ?",
            (top["external_id"], top["game"]),
        ).fetchone()
        if row:
            existing = dict(row)
    conn.close()

    return {
        "image_hash": image_hash,
        "photo_path": photo_path,
        "card_detected": card_detected,
        "from_cache": from_cache,
        "extraction": extraction,
        "game": game,
        "candidates": candidates,
        "existing_card": existing,
    }


def identify_photo(path: str, game_hint: str | None = None) -> dict:
    return identify_bytes(Path(path).read_bytes(), game_hint=game_hint,
                          filename=Path(path).name)
