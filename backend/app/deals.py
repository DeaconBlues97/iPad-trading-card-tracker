"""Deal finder: eBay Browse API client + market comparison.

Verified against eBay's developer docs (July 2026):
- All Browse API calls need an application access token from the OAuth
  client-credentials grant with scope https://api.ebay.com/oauth/api_scope.
  Tokens come from POST /identity/v1/oauth2/token with HTTP Basic auth using
  your keyset (client id + secret) and live ~2 hours.
- GET /buy/browse/v1/item_summary/search returns itemSummaries with price,
  seller feedback, shippingOptions, condition, and itemWebUrl.

Getting keys: create an eBay developer account at developer.ebay.com, create
an application, and copy the production keyset into .env (EBAY_CLIENT_ID /
EBAY_CLIENT_SECRET). Without keys the watchlist still works; listing search
reports itself as unconfigured. Official API only — no scraping.
"""
from __future__ import annotations

import base64
import time

import requests

from . import config, db
from .carddb import pokemon, scryfall

EBAY_HOSTS = {
    "production": "https://api.ebay.com",
    "sandbox": "https://api.sandbox.ebay.com",
}
OAUTH_SCOPE = "https://api.ebay.com/oauth/api_scope"
CCG_SINGLES_CATEGORY = "183454"  # CCG Individual Cards

_token_cache = {"token": None, "expires": 0.0}

CONDITION_RANK = {"NM": 0, "LP": 1, "MP": 2, "HP": 3, "DMG": 4}


def ebay_configured() -> bool:
    return bool(config.EBAY_CLIENT_ID and config.EBAY_CLIENT_SECRET)


def _host() -> str:
    return EBAY_HOSTS.get(config.EBAY_ENV, EBAY_HOSTS["production"])


def _get_token() -> str:
    if _token_cache["token"] and time.time() < _token_cache["expires"] - 120:
        return _token_cache["token"]
    basic = base64.b64encode(
        f"{config.EBAY_CLIENT_ID}:{config.EBAY_CLIENT_SECRET}".encode()
    ).decode()
    resp = requests.post(
        f"{_host()}/identity/v1/oauth2/token",
        headers={
            "Authorization": f"Basic {basic}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        data={"grant_type": "client_credentials", "scope": OAUTH_SCOPE},
        timeout=30,
    )
    resp.raise_for_status()
    body = resp.json()
    _token_cache["token"] = body["access_token"]
    _token_cache["expires"] = time.time() + int(body.get("expires_in", 7200))
    return _token_cache["token"]


def _guess_condition(title: str, ebay_condition: str | None) -> str | None:
    """Best-effort condition read from listing title/condition text."""
    t = f"{title} {ebay_condition or ''}".lower()
    checks = [
        ("DMG", ["damaged", "dmg", "poor condition"]),
        ("HP", ["heavily played", "heavy play", " hp "]),
        ("MP", ["moderately played", "moderate play", " mp "]),
        ("LP", ["lightly played", "light play", "lightly-played", " lp ", "excellent"]),
        ("NM", ["near mint", "nm-", " nm", "nm/m", "mint", "pack fresh"]),
    ]
    for cond, needles in checks:
        if any(n in t for n in needles):
            return cond
    return None


def search_listings(query: str, limit: int = 25) -> list[dict]:
    """Search active fixed-price listings for a card."""
    token = _get_token()
    resp = requests.get(
        f"{_host()}/buy/browse/v1/item_summary/search",
        headers={
            "Authorization": f"Bearer {token}",
            "X-EBAY-C-MARKETPLACE-ID": "EBAY_US",
            "Accept": "application/json",
        },
        params={
            "q": query,
            "category_ids": CCG_SINGLES_CATEGORY,
            "filter": "buyingOptions:{FIXED_PRICE},priceCurrency:USD",
            "limit": str(min(limit, 50)),
        },
        timeout=30,
    )
    resp.raise_for_status()
    items = resp.json().get("itemSummaries", []) or []
    out = []
    for item in items:
        price = item.get("price") or {}
        if price.get("currency") not in (None, "USD"):
            continue
        shipping = None
        for opt in item.get("shippingOptions", []) or []:
            cost = (opt.get("shippingCost") or {}).get("value")
            if cost is not None:
                cost = float(cost)
                shipping = cost if shipping is None else min(shipping, cost)
        seller = item.get("seller") or {}
        title = item.get("title", "")
        out.append({
            "item_id": item.get("itemId"),
            "title": title,
            "price": float(price.get("value", 0)),
            "shipping": shipping,  # None = unknown
            "total": float(price.get("value", 0)) + (shipping or 0.0),
            "condition": item.get("condition"),
            "condition_guess": _guess_condition(title, item.get("condition")),
            "seller": seller.get("username"),
            "seller_feedback_pct": seller.get("feedbackPercentage"),
            "seller_feedback_score": seller.get("feedbackScore"),
            "image_url": (item.get("image") or {}).get("imageUrl"),
            "url": item.get("itemWebUrl"),
        })
    return out


def market_price(game: str, external_id: str | None, card_id_fallback: int | None = None) -> float | None:
    """Current USD market value for an exact printing.

    Prefers a live lookup by external id; falls back to the newest USD entry
    in price_history if the item is also in the collection.
    """
    try:
        if external_id:
            if game == "mtg":
                prices = scryfall.fetch_prices_by_ids([external_id]).get(external_id)
                if prices:
                    value = prices.get("usd") or prices.get("usd_foil")
                    if value:
                        return float(value)
            elif game == "pokemon":
                card = pokemon.fetch_cards_by_ids([external_id]).get(external_id)
                if card:
                    picked = pokemon.pick_tcgplayer_price(card, "normal")
                    if picked:
                        return picked[0]
    except requests.RequestException:
        pass  # fall through to any cached price
    if card_id_fallback:
        conn = db.collection_db()
        row = conn.execute(
            "SELECT price FROM price_history WHERE card_id = ? AND currency = 'USD' "
            "ORDER BY fetched_at DESC LIMIT 1",
            (card_id_fallback,),
        ).fetchone()
        conn.close()
        if row:
            return row["price"]
    return None


def find_deals_for_item(item: dict, threshold_pct: float) -> dict:
    """Search listings for one watchlist row and annotate vs market value."""
    parts = [item["name"]]
    if item.get("set_code"):
        parts.append(str(item["set_code"]))
    if item.get("collector_number"):
        parts.append(str(item["collector_number"]))
    if item["game"] == "pokemon":
        parts.append("pokemon card")
    else:
        parts.append("mtg")
    query = " ".join(parts)

    market = market_price(item["game"], item.get("external_id"))
    listings = search_listings(query)

    min_rank = CONDITION_RANK.get(item.get("min_condition") or "LP", 1)
    results = []
    for listing in listings:
        guess = listing["condition_guess"]
        if guess is not None and CONDITION_RANK[guess] > min_rank:
            continue  # worse than the minimum acceptable condition
        entry = dict(listing)
        entry["market"] = market
        if market:
            entry["pct_below_market"] = round(100 * (market - entry["total"]) / market, 1)
            entry["is_deal"] = entry["pct_below_market"] >= threshold_pct
        else:
            entry["pct_below_market"] = None
            entry["is_deal"] = False
        if item.get("target_price") is not None:
            entry["under_target"] = entry["total"] <= item["target_price"]
        else:
            entry["under_target"] = None
        results.append(entry)
    results.sort(key=lambda e: (e["pct_below_market"] is None,
                                -(e["pct_below_market"] or 0)))
    return {"watchlist_id": item["id"], "query": query, "market": market,
            "listings": results}
