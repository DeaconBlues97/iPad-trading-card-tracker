import io

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(temp_dbs):
    from app.main import app
    return TestClient(app)


def _add_card(client, **overrides):
    payload = {
        "game": "mtg", "name": "Lightning Bolt", "set_code": "m11",
        "set_name": "Magic 2011", "collector_number": "146", "rarity": "common",
        "external_id": "aa9c4d55", "quantity": 1,
    }
    payload.update(overrides)
    resp = client.post("/api/identify/confirm", json=payload)
    assert resp.status_code == 200, resp.text
    return resp.json()["card_id"]


def test_add_list_update_delete(client):
    card_id = _add_card(client)
    rows = client.get("/api/cards").json()
    assert len(rows) == 1 and rows[0]["name"] == "Lightning Bolt"

    resp = client.put(f"/api/cards/{card_id}", json={"condition": "LP", "quantity": 3})
    assert resp.status_code == 200
    assert resp.json()["condition"] == "LP"
    assert resp.json()["quantity"] == 3

    assert client.delete(f"/api/cards/{card_id}").status_code == 200
    assert client.get("/api/cards").json() == []


def test_increment_existing(client):
    card_id = _add_card(client)
    resp = client.post("/api/identify/confirm", json={
        "increment_card_id": card_id, "quantity": 2,
    })
    assert resp.json() == {"card_id": card_id, "action": "incremented", "quantity": 3}


def test_filters(client):
    _add_card(client)
    _add_card(client, game="pokemon", name="Charizard", set_code="base1",
              collector_number="4", rarity="Rare Holo", external_id="base1-4")
    assert len(client.get("/api/cards?game=pokemon").json()) == 1
    assert len(client.get("/api/cards?search=chariz").json()) == 1
    assert len(client.get("/api/cards?condition=NM").json()) == 2


def test_csv_roundtrip(client):
    _add_card(client)
    _add_card(client, game="pokemon", name="Charizard", set_code="base1",
              collector_number="4", external_id="base1-4")
    csv_text = client.get("/api/cards/export.csv").text
    assert "Lightning Bolt" in csv_text and "Charizard" in csv_text

    # wipe and re-import
    for row in client.get("/api/cards").json():
        client.delete(f"/api/cards/{row['id']}")
    resp = client.post(
        "/api/cards/import",
        files={"file": ("collection.csv", io.BytesIO(csv_text.encode()), "text/csv")},
    )
    body = resp.json()
    assert body["created"] == 2 and body["errors"] == []
    assert len(client.get("/api/cards").json()) == 2


def test_csv_import_rejects_bad_rows(client):
    bad = "game,name,quantity\nmtg,Good Card,2\nyugioh,Bad Game,1\nmtg,,1\n"
    resp = client.post(
        "/api/cards/import",
        files={"file": ("x.csv", io.BytesIO(bad.encode()), "text/csv")},
    )
    body = resp.json()
    assert body["created"] == 1
    assert len(body["errors"]) == 2
