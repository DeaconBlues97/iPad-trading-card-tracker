import time


def _insert_card(conn, **kw):
    defaults = dict(game="mtg", name="Card", set_code="xxx", collector_number="1",
                    finish="normal", quantity=1, external_id=None, purchase_price=None)
    defaults.update(kw)
    cur = conn.execute(
        "INSERT INTO cards (game, name, set_code, collector_number, finish, quantity, "
        "external_id, purchase_price) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (defaults["game"], defaults["name"], defaults["set_code"],
         defaults["collector_number"], defaults["finish"], defaults["quantity"],
         defaults["external_id"], defaults["purchase_price"]),
    )
    return cur.lastrowid


def test_mtg_price_from_block():
    from app.pricing import _mtg_price_from_block
    prices = {"usd": "1.50", "usd_foil": "4.00", "usd_etched": None}
    assert _mtg_price_from_block(prices, "normal") == 1.5
    assert _mtg_price_from_block(prices, "foil") == 4.0
    assert _mtg_price_from_block(prices, "etched") == 4.0  # falls back to foil
    assert _mtg_price_from_block({"usd": None}, "normal") is None


def test_refresh_appends_history_never_overwrites(temp_dbs, monkeypatch):
    from app import db, pricing

    conn = db.collection_db()
    card_id = _insert_card(conn, external_id="sf-1", name="Bolt")
    conn.commit()

    fake_prices = {"sf-1": {"usd": "2.00"}}
    monkeypatch.setattr(pricing.scryfall, "fetch_prices_by_ids",
                        lambda ids: fake_prices)

    assert pricing.start_refresh()
    for _ in range(100):
        if not pricing.job_state["running"]:
            break
        time.sleep(0.05)
    assert not pricing.job_state["running"]
    assert pricing.job_state["updated"] == 1

    fake_prices["sf-1"] = {"usd": "3.00"}
    assert pricing.start_refresh()
    for _ in range(100):
        if not pricing.job_state["running"]:
            break
        time.sleep(0.05)

    rows = conn.execute(
        "SELECT price FROM price_history WHERE card_id = ? ORDER BY id", (card_id,)
    ).fetchall()
    conn.close()
    assert [r["price"] for r in rows] == [2.0, 3.0]  # appended, not overwritten


def test_refresh_source_failure_keeps_stale_prices(temp_dbs, monkeypatch):
    from app import db, pricing

    conn = db.collection_db()
    card_id = _insert_card(conn, external_id="sf-1")
    conn.execute(
        "INSERT INTO price_history (card_id, source, price, currency) VALUES (?, 'scryfall', 9.99, 'USD')",
        (card_id,),
    )
    conn.commit()

    def boom(ids):
        raise RuntimeError("network down")

    monkeypatch.setattr(pricing.scryfall, "fetch_prices_by_ids", boom)
    assert pricing.start_refresh()
    for _ in range(100):
        if not pricing.job_state["running"]:
            break
        time.sleep(0.05)
    assert pricing.job_state["errors"]

    # stale price still present and reported by the dashboard
    dash = pricing.dashboard()
    assert dash["total_usd"] == 9.99
    assert dash["last_refresh"] is not None
    conn.close()


def test_dashboard_totals_movers_and_series(temp_dbs):
    from app import db, pricing

    conn = db.collection_db()
    a = _insert_card(conn, name="A", external_id="a", quantity=2, purchase_price=1.0)
    b = _insert_card(conn, name="B", game="pokemon", external_id="b")
    c = _insert_card(conn, name="C", external_id="c")  # EUR-only priced

    rows = [
        (a, "scryfall", 5.0, "USD", "2026-07-01 00:00:00"),
        (b, "tcgplayer", 10.0, "USD", "2026-07-01 00:00:00"),
        (a, "scryfall", 8.0, "USD", "2026-07-02 00:00:00"),
        (b, "tcgplayer", 6.0, "USD", "2026-07-02 00:00:00"),
        (c, "cardmarket", 3.0, "EUR", "2026-07-02 00:00:00"),
    ]
    conn.executemany(
        "INSERT INTO price_history (card_id, source, price, currency, fetched_at) "
        "VALUES (?, ?, ?, ?, ?)", rows,
    )
    conn.commit()
    conn.close()

    dash = pricing.dashboard()
    assert dash["total_usd"] == 8.0 * 2 + 6.0  # 22.0
    assert dash["total_eur"] == 3.0
    assert dash["by_game"] == {"mtg": 16.0, "pokemon": 6.0}
    assert dash["cost_basis"] == 2.0
    assert dash["value_of_costed"] == 16.0

    assert dash["gainers"][0]["name"] == "A"
    assert dash["gainers"][0]["delta"] == 3.0
    assert dash["losers"][0]["name"] == "B"
    assert dash["losers"][0]["delta"] == -4.0

    series = {p["date"]: p["value"] for p in dash["value_over_time"]}
    assert series["2026-07-01"] == 5.0 * 2 + 10.0  # 20.0
    assert series["2026-07-02"] == 22.0
