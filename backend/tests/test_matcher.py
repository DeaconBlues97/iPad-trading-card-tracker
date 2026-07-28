from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures"


def _ingest_fixture(temp_dbs):
    from app.carddb import scryfall
    return scryfall.ingest_file(FIXTURES / "scryfall_sample.json")


def test_ingest_skips_tokens(temp_dbs):
    from app import db
    count = _ingest_fixture(temp_dbs)
    assert count == 4  # token is skipped
    conn = db.catalog_db()
    rows = conn.execute("SELECT * FROM catalog WHERE game='mtg'").fetchall()
    assert len(rows) == 4
    names = {r["name"] for r in rows}
    assert "Soldier Token" not in names


def test_transform_card_uses_front_face_image(temp_dbs):
    from app import db
    _ingest_fixture(temp_dbs)
    conn = db.catalog_db()
    row = conn.execute(
        "SELECT * FROM catalog WHERE name LIKE 'Delver%'"
    ).fetchone()
    assert row["image_url"].endswith("front/1/1/delver.jpg")


def test_match_set_and_number_exact(temp_dbs):
    _ingest_fixture(temp_dbs)
    from app.carddb import matcher
    results = matcher.match("mtg", name="Black Lotus", set_code="LEA", collector_number="232")
    assert results
    assert results[0]["external_id"] == "b0faa7f2-b547-42c4-a810-839da50dadfe"
    assert results[0]["match_route"] == "set+number"
    assert results[0]["score"] > 0.9


def test_match_number_with_leading_zeros(temp_dbs):
    _ingest_fixture(temp_dbs)
    from app.carddb import matcher
    results = matcher.match("mtg", name="Lightning Bolt", set_code="m11", collector_number="0146")
    assert results and results[0]["set_code"] == "m11"


def test_match_falls_back_to_fuzzy_name(temp_dbs):
    _ingest_fixture(temp_dbs)
    from app.carddb import matcher
    # misread OCR-ish name, no usable set code
    results = matcher.match("mtg", name="Lightnng Bolt", set_code=None, collector_number=None)
    assert results
    assert all(r["name"] == "Lightning Bolt" for r in results[:2])
    assert results[0]["match_route"] == "fuzzy-name"


def test_match_prefers_correct_printing_among_same_name(temp_dbs):
    _ingest_fixture(temp_dbs)
    from app.carddb import matcher
    results = matcher.match("mtg", name="Lightning Bolt", set_code="lea", collector_number="161")
    assert results[0]["set_code"] == "lea"
    assert results[0]["collector_number"] == "161"


def test_search(temp_dbs):
    _ingest_fixture(temp_dbs)
    from app.carddb import matcher
    results = matcher.search("mtg", "bolt")
    assert any(r["name"] == "Lightning Bolt" for r in results)


def test_pokemon_number_split():
    from app.carddb.matcher import split_pokemon_number
    assert split_pokemon_number("4/102") == ("4", "102")
    assert split_pokemon_number("004/102") == ("4", "102")
    assert split_pokemon_number("25") == ("25", None)
    assert split_pokemon_number(None) == ("", None)
