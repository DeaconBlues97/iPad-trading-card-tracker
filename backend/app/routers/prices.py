"""Price refresh + dashboard endpoints."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from .. import pricing

router = APIRouter(tags=["prices"])


@router.post("/prices/refresh")
def refresh():
    if not pricing.start_refresh():
        raise HTTPException(409, "A price refresh is already running")
    return {"started": True}


@router.get("/prices/refresh/status")
def refresh_status():
    return pricing.job_state


@router.get("/dashboard")
def dashboard():
    return pricing.dashboard()


@router.get("/cards/{card_id}/history")
def history(card_id: int):
    return pricing.card_history(card_id)
