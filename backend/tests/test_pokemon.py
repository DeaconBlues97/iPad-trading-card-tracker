import json
from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures"


def _ingest_pokemon_fixture(temp_dbs):
    from app import db
    from app.carddb import pokemon
    from app.carddb.scryfall import INSERT_SQL
    data = json.loads((FIXTURES / "pokemon_sample.json").read_text())
    conn = db.catalog_db()
    conn.executemany(INSERT_SQL, [pokemon.card_to_row(c) for c in data["data"]])
    conn.execute(
        "INSERT INTO catalog_meta (key, value) VALUES ('pokemon_ingested_at', datetime('now'))"
    )
    conn.commit()
    conn.close()


def test_card_to_row(temp_dbs):
    from app import db
    _ingest_pokemon_fixture(temp_dbs)
    conn = db.catalog_db()
    row = conn.execute(
        "SELECT * FROM catalog WHERE external_id = 'base1-4'"
    ).fetchone()
    assert row["name"] == "Charizard"
    assert row["set_code"] == "base1"
    assert row["printed_total"] == "102"
    assert row["image_url"].endswith("4_hires.png")


def test_match_pokemon_by_number_slash_total(temp_dbs):
    """'4/102' with no set code should find Base Set Charizard."""
    _ingest_pokemon_fixture(temp_dbs)
    from app.carddb import matcher
    results = matcher.match("pokemon", name="Charizard", collector_number="4/102")
    assert results
    assert results[0]["external_id"] == "base1-4"
    assert results[0]["match_route"] == "number/total"


def test_match_pokemon_leading_zero_number(temp_dbs):
    """'025/185' should match the card stored with number '025'."""
    _ingest_pokemon_fixture(temp_dbs)
    from app.carddb import matcher
    results = matcher.match("pokemon", name="Charizard", collector_number="025/185")
    assert results
    assert results[0]["external_id"] == "swsh4-25"


def test_match_pokemon_fuzzy_name_only(temp_dbs):
    _ingest_pokemon_fixture(temp_dbs)
    from app.carddb import matcher
    results = matcher.match("pokemon", name="Pikachuu")
    assert results and results[0]["name"] == "Pikachu"


def test_pick_tcgplayer_price():
    from app.carddb import pokemon
    data = json.loads((FIXTURES / "pokemon_sample.json").read_text())
    charizard = data["data"][0]
    pikachu = data["data"][1]
    viv = data["data"][2]

    price, variant = pokemon.pick_tcgplayer_price(charizard, "foil")
    assert price == 305.5 and variant == "holofoil"
    # normal-finish request on a holo-only card still finds a price
    price, variant = pokemon.pick_tcgplayer_price(charizard, "normal")
    assert price == 305.5

    price, variant = pokemon.pick_tcgplayer_price(pikachu, "normal")
    assert price == 4.2 and variant == "normal"

    price, variant = pokemon.pick_tcgplayer_price(viv, "reverse")
    assert price == 4.0 and variant == "reverseHolofoil"

    assert pokemon.pick_cardmarket_price(charizard) == 295.3
    assert pokemon.pick_tcgplayer_price({"tcgplayer": {}}, "normal") is None
