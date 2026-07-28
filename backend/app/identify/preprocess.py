"""Image preprocessing: detect the card, crop/deskew it, downscale, hash.

OpenCV contour detection finds the largest 4-sided contour that looks like a
card (aspect ratio near 63:88) and applies a perspective transform. If nothing
plausible is found, the raw image is used as-is (per spec).
"""
from __future__ import annotations

import hashlib

import cv2
import numpy as np

CARD_ASPECT = 63.0 / 88.0  # standard TCG card, portrait
MAX_LONG_EDGE = 1000


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _order_corners(pts: np.ndarray) -> np.ndarray:
    """Order 4 points as top-left, top-right, bottom-right, bottom-left."""
    pts = pts.reshape(4, 2).astype(np.float32)
    s = pts.sum(axis=1)
    d = np.diff(pts, axis=1).ravel()
    return np.array(
        [pts[np.argmin(s)], pts[np.argmin(d)], pts[np.argmax(s)], pts[np.argmax(d)]],
        dtype=np.float32,
    )


def _find_card_quad(img: np.ndarray) -> np.ndarray | None:
    h, w = img.shape[:2]
    scale = 800.0 / max(h, w)
    small = cv2.resize(img, None, fx=scale, fy=scale) if scale < 1 else img.copy()
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    gray = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(gray, 40, 140)
    edges = cv2.dilate(edges, np.ones((3, 3), np.uint8), iterations=2)

    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    img_area = small.shape[0] * small.shape[1]
    best = None
    best_area = 0.0
    for cnt in contours:
        area = cv2.contourArea(cnt)
        # card should fill a decent part of the frame but not be the whole frame
        # (a quad covering ~everything is usually noise, not a card)
        if not img_area * 0.08 <= area <= img_area * 0.95:
            continue
        peri = cv2.arcLength(cnt, True)
        approx = cv2.approxPolyDP(cnt, 0.02 * peri, True)
        if len(approx) != 4 or not cv2.isContourConvex(approx):
            continue
        quad = _order_corners(approx)
        w_top = np.linalg.norm(quad[1] - quad[0])
        h_left = np.linalg.norm(quad[3] - quad[0])
        if min(w_top, h_left) < 1:
            continue
        ratio = min(w_top, h_left) / max(w_top, h_left)
        # accept anything vaguely card-shaped (0.716 ideal, allow slack)
        if not 0.55 <= ratio <= 0.9:
            continue
        if area > best_area:
            best_area = area
            best = quad
    if best is None:
        return None
    if scale < 1:
        best = best / scale
    return best


def crop_and_deskew(img: np.ndarray) -> tuple[np.ndarray, bool]:
    """Return (card image, detected). Falls back to the raw image."""
    quad = _find_card_quad(img)
    if quad is None:
        return img, False
    w_top = np.linalg.norm(quad[1] - quad[0])
    w_bottom = np.linalg.norm(quad[2] - quad[3])
    h_left = np.linalg.norm(quad[3] - quad[0])
    h_right = np.linalg.norm(quad[2] - quad[1])
    out_w = int(max(w_top, w_bottom))
    out_h = int(max(h_left, h_right))
    dst = np.array(
        [[0, 0], [out_w - 1, 0], [out_w - 1, out_h - 1], [0, out_h - 1]], dtype=np.float32
    )
    matrix = cv2.getPerspectiveTransform(quad, dst)
    card = cv2.warpPerspective(img, matrix, (out_w, out_h))
    # cards are portrait; rotate if we grabbed it sideways
    if card.shape[1] > card.shape[0]:
        card = cv2.rotate(card, cv2.ROTATE_90_CLOCKWISE)
    return card, True


def downscale(img: np.ndarray, max_edge: int = MAX_LONG_EDGE) -> np.ndarray:
    h, w = img.shape[:2]
    long_edge = max(h, w)
    if long_edge <= max_edge:
        return img
    scale = max_edge / long_edge
    return cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)


def prepare_image(raw_bytes: bytes) -> tuple[bytes, bool, str]:
    """Full preprocessing: returns (jpeg_bytes_for_api, card_detected, image_hash).

    The hash is computed over the ORIGINAL bytes so re-uploads of the same
    photo hit the identify cache regardless of preprocessing changes.
    """
    image_hash = sha256_bytes(raw_bytes)
    arr = np.frombuffer(raw_bytes, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Could not decode image")
    card, detected = crop_and_deskew(img)
    card = downscale(card)
    ok, jpeg = cv2.imencode(".jpg", card, [cv2.IMWRITE_JPEG_QUALITY, 88])
    if not ok:
        raise ValueError("Could not re-encode image")
    return jpeg.tobytes(), detected, image_hash
