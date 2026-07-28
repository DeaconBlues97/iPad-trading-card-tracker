import cv2
import numpy as np


def _synthetic_card_photo(angle_deg: float = 8.0) -> bytes:
    """A dark background with a rotated white card-shaped rectangle."""
    img = np.full((900, 1200, 3), 40, dtype=np.uint8)
    card_w, card_h = 378, 528  # 63:88
    box = cv2.boxPoints((
        (600, 450), (card_w, card_h), angle_deg
    )).astype(np.int32)
    cv2.fillConvexPoly(img, box, (235, 235, 230))
    cv2.rectangle(img, (520, 300), (680, 340), (60, 90, 200), -1)  # fake art
    ok, buf = cv2.imencode(".jpg", img)
    assert ok
    return buf.tobytes()


def test_crop_and_deskew_detects_card():
    from app.identify.preprocess import crop_and_deskew
    raw = _synthetic_card_photo()
    img = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
    card, detected = crop_and_deskew(img)
    assert detected
    h, w = card.shape[:2]
    assert h > w  # portrait
    assert 0.6 < w / h < 0.82  # near the 63:88 card ratio


def test_fallback_when_no_card():
    from app.identify.preprocess import crop_and_deskew
    rng = np.random.default_rng(42)
    for img in (
        np.full((400, 600, 3), 128, dtype=np.uint8),  # featureless
        rng.integers(0, 255, (400, 600, 3), dtype=np.uint8).astype(np.uint8),  # noise
    ):
        card, detected = crop_and_deskew(img)
        assert not detected
        assert card.shape == img.shape


def test_prepare_image_downscales_and_hashes():
    from app.identify.preprocess import prepare_image, MAX_LONG_EDGE
    raw = _synthetic_card_photo()
    jpeg, detected, image_hash = prepare_image(raw)
    assert detected
    assert len(image_hash) == 64
    out = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
    assert max(out.shape[:2]) <= MAX_LONG_EDGE
    # same input bytes -> same hash (cache key stability)
    assert prepare_image(raw)[2] == image_hash


def test_parse_loose_json():
    from app.identify.vision import _parse_loose_json
    obj = {"game": "mtg", "name": "Black Lotus", "confidence": 0.97}
    import json
    assert _parse_loose_json(json.dumps(obj)) == obj
    fenced = "```json\n" + json.dumps(obj) + "\n```"
    assert _parse_loose_json(fenced) == obj
    prosey = "Here is the result:\n" + json.dumps(obj) + "\nHope that helps!"
    assert _parse_loose_json(prosey) == obj


def test_normalize_clamps_and_validates():
    from app.identify.vision import _normalize
    out = _normalize({"game": "yugioh", "confidence": 1.7, "set_code": " M21 "})
    assert out["game"] is None
    assert out["confidence"] == 1.0
    assert out["set_code"] == "m21"
