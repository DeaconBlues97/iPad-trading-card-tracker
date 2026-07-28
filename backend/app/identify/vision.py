"""Card identification via the Anthropic API (vision).

Sends the preprocessed card photo to claude-sonnet-4-6 and gets back strict
JSON: {game, name, set_code, collector_number, language, foil_guess,
confidence}. Structured outputs (output_config.format) are tried first for a
guaranteed-valid response; if the model/endpoint rejects that parameter, we
fall back to prompt-enforced JSON with defensive parsing.
"""
from __future__ import annotations

import base64
import json
import re

import anthropic

from .. import config

SCHEMA = {
    "type": "object",
    "properties": {
        "game": {"type": ["string", "null"], "enum": ["mtg", "pokemon", None]},
        "name": {"type": ["string", "null"]},
        "set_code": {"type": ["string", "null"]},
        "collector_number": {"type": ["string", "null"]},
        "language": {"type": ["string", "null"]},
        "foil_guess": {"type": ["boolean", "null"]},
        "confidence": {"type": "number"},
    },
    "required": [
        "game", "name", "set_code", "collector_number",
        "language", "foil_guess", "confidence",
    ],
    "additionalProperties": False,
}

PROMPT = """\
Identify this trading card. It is either a Magic: The Gathering card or a Pokemon TCG card.

Read the exact printing information off the card — this matters more than the card name,
because the same card exists in many printings:
- MTG cards print the collector number and set code in small text at the BOTTOM-LEFT of
  the card (e.g. "0123" over "M21 EN" on modern frames; older cards may lack these —
  then use the set symbol and frame style to infer the set, or leave set_code null).
- Pokemon cards print a number like "4/102" at the BOTTOM-RIGHT (modern cards may use
  formats like "025/198"). Report it exactly as printed, including the "/total" part.
  Pokemon cards usually have no set code text; leave set_code null unless a set
  abbreviation is clearly printed.

Fields to return:
- game: "mtg" or "pokemon"
- name: the card's printed name
- set_code: the set code printed on the card (lowercase), or null
- collector_number: exactly as printed (for Pokemon include "/total"), or null
- language: two-letter code of the card's printed language (en, ja, de, ...)
- foil_guess: true only if clearly foil/holo; null if you cannot tell from the photo
- confidence: 0.0-1.0, your overall confidence in the identification

Respond with ONLY a JSON object matching those fields. No prose, no markdown fences.\
"""

_structured_outputs_ok: bool | None = None


def _client() -> anthropic.Anthropic:
    if not config.ANTHROPIC_API_KEY:
        raise RuntimeError(
            "ANTHROPIC_API_KEY is not set. Add it to .env (see .env.example)."
        )
    return anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)


def _parse_loose_json(text: str) -> dict:
    """Parse JSON even if the model wrapped it in fences or stray prose."""
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fence:
        text = fence.group(1)
    else:
        brace = re.search(r"\{.*\}", text, re.DOTALL)
        if brace:
            text = brace.group(0)
    return json.loads(text)


def _normalize(data: dict) -> dict:
    out = {
        "game": data.get("game"),
        "name": data.get("name"),
        "set_code": data.get("set_code"),
        "collector_number": data.get("collector_number"),
        "language": (data.get("language") or "en").lower()[:5],
        "foil_guess": data.get("foil_guess"),
        "confidence": float(data.get("confidence") or 0.0),
    }
    if out["game"] not in ("mtg", "pokemon"):
        out["game"] = None
    if out["set_code"]:
        out["set_code"] = str(out["set_code"]).strip().lower()
    out["confidence"] = max(0.0, min(1.0, out["confidence"]))
    return out


def identify_image(jpeg_bytes: bytes) -> dict:
    """Send one preprocessed card image to the model; return normalized fields."""
    global _structured_outputs_ok
    client = _client()
    content = [
        {
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": "image/jpeg",
                "data": base64.standard_b64encode(jpeg_bytes).decode("ascii"),
            },
        },
        {"type": "text", "text": PROMPT},
    ]
    kwargs: dict = {
        "model": config.VISION_MODEL,
        "max_tokens": 1024,
        "messages": [{"role": "user", "content": content}],
    }

    if _structured_outputs_ok is not False:
        try:
            resp = client.messages.create(
                **kwargs,
                output_config={"format": {"type": "json_schema", "schema": SCHEMA}},
            )
            _structured_outputs_ok = True
            text = next(b.text for b in resp.content if b.type == "text")
            return _normalize(json.loads(text))
        except anthropic.BadRequestError:
            # Model/endpoint doesn't accept output_config here — remember and
            # fall through to the prompt-enforced path.
            _structured_outputs_ok = False

    resp = client.messages.create(**kwargs)
    text = next(b.text for b in resp.content if b.type == "text")
    return _normalize(_parse_loose_json(text))
