"""Runtime-tunable settings, stored in the settings table."""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from .. import config, db

router = APIRouter(tags=["settings"])

DEFAULTS = {
    "auto_confirm_threshold": str(config.DEFAULT_AUTO_CONFIRM_THRESHOLD),
    "deal_threshold_pct": str(config.DEFAULT_DEAL_THRESHOLD_PCT),
}


def get_all() -> dict:
    conn = db.collection_db()
    stored = {r["key"]: r["value"] for r in conn.execute("SELECT * FROM settings")}
    conn.close()
    merged = {**DEFAULTS, **stored}
    return {
        "auto_confirm_threshold": float(merged["auto_confirm_threshold"]),
        "deal_threshold_pct": float(merged["deal_threshold_pct"]),
        "has_anthropic_key": bool(config.ANTHROPIC_API_KEY),
        "has_pokemontcg_key": bool(config.POKEMONTCG_API_KEY),
        "has_ebay_keys": bool(config.EBAY_CLIENT_ID and config.EBAY_CLIENT_SECRET),
    }


@router.get("/settings")
def read_settings():
    return get_all()


class SettingsPayload(BaseModel):
    auto_confirm_threshold: float | None = None
    deal_threshold_pct: float | None = None


@router.put("/settings")
def update_settings(payload: SettingsPayload):
    conn = db.collection_db()
    if payload.auto_confirm_threshold is not None:
        value = max(0.0, min(1.0, payload.auto_confirm_threshold))
        db.set_setting(conn, "auto_confirm_threshold", str(value))
    if payload.deal_threshold_pct is not None:
        db.set_setting(conn, "deal_threshold_pct", str(max(0.0, payload.deal_threshold_pct)))
    conn.close()
    return get_all()
