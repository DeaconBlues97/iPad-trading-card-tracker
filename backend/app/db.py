"""SQLite helpers for the collection DB and the catalog DB."""
import sqlite3
from pathlib import Path

from . import config

COLLECTION_SCHEMA = """
CREATE TABLE IF NOT EXISTS cards (
    id INTEGER PRIMARY KEY,
    game TEXT NOT NULL CHECK (game IN ('pokemon', 'mtg')),
    name TEXT NOT NULL,
    set_name TEXT,
    set_code TEXT,
    collector_number TEXT,
    rarity TEXT,
    finish TEXT NOT NULL DEFAULT 'normal',
    condition TEXT NOT NULL DEFAULT 'NM',
    language TEXT NOT NULL DEFAULT 'en',
    quantity INTEGER NOT NULL DEFAULT 1,
    purchase_price REAL,
    purchase_date TEXT,
    notes TEXT,
    external_id TEXT,
    image_url TEXT,
    photo_path TEXT,
    identified_confidence REAL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS price_history (
    id INTEGER PRIMARY KEY,
    card_id INTEGER NOT NULL REFERENCES cards(id) ON DELETE CASCADE,
    source TEXT NOT NULL,
    price REAL NOT NULL,
    currency TEXT NOT NULL DEFAULT 'USD',
    fetched_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_price_history_card ON price_history(card_id, fetched_at);

CREATE TABLE IF NOT EXISTS watchlist (
    id INTEGER PRIMARY KEY,
    game TEXT NOT NULL CHECK (game IN ('pokemon', 'mtg')),
    name TEXT NOT NULL,
    set_code TEXT,
    collector_number TEXT,
    external_id TEXT,
    image_url TEXT,
    target_price REAL,
    min_condition TEXT NOT NULL DEFAULT 'LP',
    notes TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS identify_cache (
    image_hash TEXT PRIMARY KEY,
    result_json TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

CATALOG_SCHEMA = """
CREATE TABLE IF NOT EXISTS catalog (
    game TEXT NOT NULL,
    external_id TEXT NOT NULL,
    name TEXT NOT NULL,
    set_code TEXT,
    set_name TEXT,
    collector_number TEXT,
    printed_total TEXT,
    rarity TEXT,
    lang TEXT,
    image_url TEXT,
    released_at TEXT,
    PRIMARY KEY (game, external_id)
);
CREATE INDEX IF NOT EXISTS idx_catalog_setnum
    ON catalog(game, set_code, collector_number);
CREATE INDEX IF NOT EXISTS idx_catalog_num
    ON catalog(game, collector_number);
CREATE INDEX IF NOT EXISTS idx_catalog_name ON catalog(game, name);

CREATE TABLE IF NOT EXISTS catalog_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def _connect(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def collection_db() -> sqlite3.Connection:
    conn = _connect(config.COLLECTION_DB)
    conn.executescript(COLLECTION_SCHEMA)
    return conn


def catalog_db() -> sqlite3.Connection:
    conn = _connect(config.CATALOG_DB)
    conn.executescript(CATALOG_SCHEMA)
    return conn


def get_setting(conn: sqlite3.Connection, key: str, default: str | None = None) -> str | None:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO settings (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )
    conn.commit()
