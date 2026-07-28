import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(temp_dbs):
    from app.main import app
    return TestClient(app)


def test_watchlist_crud(client):
    resp = client.post("/api/watchlist", json={
        "game": "mtg", "name": "Black Lotus", "set_code": "lea",
        "collector_number": "232", "target_price": 100.0, "min_condition": "MP",
    })
    assert resp.status_code == 200
    item = resp.json()
    assert item["min_condition"] == "MP"

    resp = client.put(f"/api/watchlist/{item['id']}", json={"target_price": 80.0})
    assert resp.json()["target_price"] == 80.0

    assert len(client.get("/api/watchlist").json()) == 1
    assert client.delete(f"/api/watchlist/{item['id']}").status_code == 200
    assert client.get("/api/watchlist").json() == []


def test_watchlist_validates(client):
    assert client.post("/api/watchlist", json={"game": "yugioh", "name": "x"}).status_code == 400
    assert client.post("/api/watchlist", json={
        "game": "mtg", "name": "x", "min_condition": "SP"
    }).status_code == 400


def test_deals_unconfigured_reports_clearly(client, monkeypatch):
    from app import config
    monkeypatch.setattr(config, "EBAY_CLIENT_ID", "")
    resp = client.get("/api/deals")
    assert resp.status_code == 503
    assert "developer.ebay.com" in resp.json()["detail"]


def test_condition_guess():
    from app.deals import _guess_condition
    assert _guess_condition("Charizard Base Set NEAR MINT", None) == "NM"
    assert _guess_condition("Black Lotus heavily played", "Used") == "HP"
    assert _guess_condition("Bolt LP light play", None) == "LP"
    assert _guess_condition("Charizard 4/102 holo", None) is None


def test_find_deals_for_item_math(monkeypatch):
    from app import deals

    listings = [
        {"item_id": "1", "title": "Charizard NM", "price": 80.0, "shipping": 4.0,
         "total": 84.0, "condition": None, "condition_guess": "NM",
         "seller": "a", "seller_feedback_pct": "99.5", "seller_feedback_score": 1000,
         "image_url": None, "url": "https://ebay.com/itm/1"},
        {"item_id": "2", "title": "Charizard damaged", "price": 20.0, "shipping": 0.0,
         "total": 20.0, "condition": None, "condition_guess": "DMG",
         "seller": "b", "seller_feedback_pct": "97", "seller_feedback_score": 50,
         "image_url": None, "url": "https://ebay.com/itm/2"},
        {"item_id": "3", "title": "Charizard holo", "price": 120.0, "shipping": None,
         "total": 120.0, "condition": None, "condition_guess": None,
         "seller": "c", "seller_feedback_pct": "100", "seller_feedback_score": 10,
         "image_url": None, "url": "https://ebay.com/itm/3"},
    ]
    monkeypatch.setattr(deals, "search_listings", lambda q, limit=25: listings)
    monkeypatch.setattr(deals, "market_price", lambda *a, **k: 100.0)

    item = {"id": 1, "game": "pokemon", "name": "Charizard", "set_code": "base1",
            "collector_number": "4", "external_id": "base1-4",
            "min_condition": "LP", "target_price": 90.0}
    out = deals.find_deals_for_item(item, threshold_pct=15.0)

    ids = [l["item_id"] for l in out["listings"]]
    assert "2" not in ids  # DMG worse than min LP -> excluded
    top = out["listings"][0]
    assert top["item_id"] == "1"  # 16% below market, sorted first
    assert top["pct_below_market"] == 16.0
    assert top["is_deal"] is True
    assert top["under_target"] is True
    overpriced = next(l for l in out["listings"] if l["item_id"] == "3")
    assert overpriced["pct_below_market"] == -20.0
    assert overpriced["is_deal"] is False
