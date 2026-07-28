"""Match extracted card fields against the local catalog.

Strategy (per game):
1. Exact match on set_code + collector_number (the most reliable signal —
   printings are uniquely identified by it).
2. Pokemon numbers often arrive as "4/102": match on number + printed_total
   when the set code is unknown.
3. Fall back to fuzzy name matching (rapidfuzz) across the whole game catalog.

Every candidate gets a score in [0, 1] combining match route and name
similarity, and results carry the catalog fields incl. a reference image URL.
"""
from __future__ import annotations

import re
import sqlite3
from functools import lru_cache

from rapidfuzz import fuzz, process

from .. import db


def normalize_number(num: str | None) -> str:
    if not num:
        return ""
    n = str(num).strip().lower()
    # "4/102" -> "4" (the printed_total part is handled separately)
    if "/" in n:
        n = n.split("/", 1)[0].strip()
    n = n.lstrip("#").strip()
    # strip leading zeros but keep suffixes like "123a" or "…star"
    m = re.match(r"^0*(\d+)(.*)$", n)
    if m:
        n = m.group(1) + m.group(2)
    return n


def split_pokemon_number(num: str | None) -> tuple[str, str | None]:
    """'4/102' -> ('4', '102'); '4' -> ('4', None)."""
    if not num:
        return "", None
    raw = str(num).strip()
    if "/" in raw:
        left, right = raw.split("/", 1)
        return normalize_number(left), right.strip().lstrip("0") or None
    return normalize_number(raw), None


def normalize_set_code(code: str | None) -> str:
    return (code or "").strip().lower()


def _norm_name(name: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", "", name.lower()).strip()


def _row_to_candidate(row: sqlite3.Row, score: float, route: str) -> dict:
    return {
        "external_id": row["external_id"],
        "game": row["game"],
        "name": row["name"],
        "set_code": row["set_code"],
        "set_name": row["set_name"],
        "collector_number": row["collector_number"],
        "rarity": row["rarity"],
        "lang": row["lang"],
        "image_url": row["image_url"],
        "released_at": row["released_at"],
        "score": round(min(score, 1.0), 3),
        "match_route": route,
    }


@lru_cache(maxsize=4)
def _name_index(game: str, cache_key: str) -> list[tuple[str, str]]:
    """[(normalized_name, name)] of distinct names for fuzzy search."""
    conn = db.catalog_db()
    rows = conn.execute(
        "SELECT DISTINCT name FROM catalog WHERE game = ?", (game,)
    ).fetchall()
    conn.close()
    return [(_norm_name(r["name"]), r["name"]) for r in rows]


def _catalog_version(conn: sqlite3.Connection) -> str:
    row = conn.execute(
        "SELECT value FROM catalog_meta WHERE key IN ('mtg_ingested_at', 'pokemon_ingested_at') "
        "ORDER BY key"
    ).fetchall()
    return "|".join(r["value"] for r in row) if row else "empty"


def _dedupe_keep_best(cands: list[dict], limit: int) -> list[dict]:
    seen: set[str] = set()
    out = []
    for c in sorted(cands, key=lambda c: c["score"], reverse=True):
        if c["external_id"] in seen:
            continue
        seen.add(c["external_id"])
        out.append(c)
        if len(out) >= limit:
            break
    return out


def match(
    game: str,
    name: str | None = None,
    set_code: str | None = None,
    collector_number: str | None = None,
    base_confidence: float = 1.0,
    limit: int = 3,
) -> list[dict]:
    """Return up to `limit` candidate printings, best first."""
    conn = db.catalog_db()
    candidates: list[dict] = []
    code = normalize_set_code(set_code)
    if game == "pokemon":
        number, printed_total = split_pokemon_number(collector_number)
    else:
        number, printed_total = normalize_number(collector_number), None
    norm_name = _norm_name(name) if name else ""

    def name_score(row_name: str) -> float:
        if not norm_name:
            return 0.85  # no name to compare; trust the number match moderately
        return fuzz.ratio(norm_name, _norm_name(row_name)) / 100.0

    # Route 1: set code + collector number
    if code and number:
        rows = conn.execute(
            "SELECT * FROM catalog WHERE game = ? AND lower(set_code) = ? "
            "AND lower(collector_number) = ?",
            (game, code, number),
        ).fetchall()
        # Pokemon set ids ("base1") differ from ptcgo codes ("BS"); also try
        # matching set codes loosely by prefix.
        if not rows and game == "pokemon":
            rows = conn.execute(
                "SELECT * FROM catalog WHERE game = ? AND lower(set_code) LIKE ? "
                "AND lower(collector_number) = ?",
                (game, code + "%", number),
            ).fetchall()
        for r in rows:
            candidates.append(_row_to_candidate(r, 0.6 + 0.4 * name_score(r["name"]), "set+number"))

    # Route 2 (pokemon): number + printed total, when set code missing/wrong
    if game == "pokemon" and number and printed_total and len(candidates) < limit:
        rows = conn.execute(
            "SELECT * FROM catalog WHERE game = 'pokemon' AND lower(collector_number) = ? "
            "AND printed_total = ?",
            (number, printed_total),
        ).fetchall()
        for r in rows:
            candidates.append(
                _row_to_candidate(r, 0.55 + 0.4 * name_score(r["name"]), "number/total")
            )

    # Route 3: fuzzy name
    if norm_name and len(candidates) < limit:
        index = _name_index(game, _catalog_version(conn))
        matches = process.extract(
            norm_name, [n for n, _ in index], scorer=fuzz.ratio, limit=5, score_cutoff=60
        )
        for _, score, idx in matches:
            display_name = index[idx][1]
            params: list = [game, display_name]
            sql = "SELECT * FROM catalog WHERE game = ? AND name = ?"
            if number:
                sql += " AND lower(collector_number) = ?"
                params.append(number)
            rows = conn.execute(sql + " ORDER BY released_at DESC LIMIT 3", params).fetchall()
            if not rows and number:
                rows = conn.execute(
                    "SELECT * FROM catalog WHERE game = ? AND name = ? "
                    "ORDER BY released_at DESC LIMIT 3",
                    (game, display_name),
                ).fetchall()
            for r in rows:
                candidates.append(_row_to_candidate(r, 0.75 * score / 100.0, "fuzzy-name"))

    conn.close()
    results = _dedupe_keep_best(candidates, limit)
    for c in results:
        c["score"] = round(c["score"] * base_confidence, 3)
    return results


def search(game: str, query: str, limit: int = 20) -> list[dict]:
    """Manual search box: substring + fuzzy name search."""
    conn = db.catalog_db()
    q = f"%{query.strip()}%"
    rows = conn.execute(
        "SELECT * FROM catalog WHERE game = ? AND name LIKE ? "
        "ORDER BY released_at DESC LIMIT ?",
        (game, q, limit),
    ).fetchall()
    results = [_row_to_candidate(r, 1.0, "search") for r in rows]
    if len(results) < limit:
        index = _name_index(game, _catalog_version(conn))
        matches = process.extract(
            _norm_name(query), [n for n, _ in index], scorer=fuzz.WRatio,
            limit=limit, score_cutoff=70,
        )
        have = {r["external_id"] for r in results}
        for _, score, idx in matches:
            rows = conn.execute(
                "SELECT * FROM catalog WHERE game = ? AND name = ? "
                "ORDER BY released_at DESC LIMIT 2",
                (game, index[idx][1]),
            ).fetchall()
            for r in rows:
                if r["external_id"] not in have:
                    have.add(r["external_id"])
                    results.append(_row_to_candidate(r, score / 100.0, "search-fuzzy"))
    conn.close()
    return results[:limit]
