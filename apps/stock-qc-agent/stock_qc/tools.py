"""Deterministic image-inspection and metadata tools for the Stock QC agent.

The tools compute measurements; the model judges them against the six
tightened QC rules (see README.md). The tools never decide pass/fail.
"""

from __future__ import annotations

import json
import math
import os
import re

import cv2
import numpy as np
from openminion import tool

# Read-only inputs. By default only this project's demo-input/ folder;
# set STOCK_QC_INPUT_ROOTS (os.pathsep-separated) to QC your own batches.
_PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ALLOWED_INPUT_ROOTS = tuple(
    os.path.abspath(os.path.expanduser(r))
    for r in os.environ.get(
        "STOCK_QC_INPUT_ROOTS", os.path.join(_PROJECT_DIR, "demo-input")
    ).split(os.pathsep)
    if r.strip()
)

OUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "out")

_HAND_WORDS = ("hand", "handshake", "finger", "glove", "palm")


def _load_gray(path: str) -> np.ndarray:
    img = cv2.imread(path, cv2.IMREAD_COLOR)
    if img is None:  # webp or unusual codec: fall back to Pillow
        from PIL import Image

        with Image.open(path) as pil:
            img = cv2.cvtColor(np.asarray(pil.convert("RGB")), cv2.COLOR_RGB2BGR)
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)


def _lap_var(gray: np.ndarray) -> float:
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def _tenengrad(gray: np.ndarray) -> float:
    gx = cv2.Sobel(gray, cv2.CV_64F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_64F, 0, 1, ksize=3)
    return float(np.mean(np.sqrt(gx * gx + gy * gy)))


def _empty_centre_fraction(gray: np.ndarray) -> float:
    """Fraction of 32x32 blocks in the central 50% with almost no edges."""
    h, w = gray.shape
    cx0, cx1 = w // 4, 3 * w // 4
    cy0, cy1 = h // 4, 3 * h // 4
    centre = gray[cy0:cy1, cx0:cx1]
    edges = cv2.Canny(centre, 50, 150)
    blocks, empty = 0, 0
    for y in range(0, edges.shape[0] - 31, 32):
        for x in range(0, edges.shape[1] - 31, 32):
            blocks += 1
            if float(np.mean(edges[y : y + 32, x : x + 32] > 0)) < 0.005:
                empty += 1
    return round(empty / max(blocks, 1), 3)


def _hero_contours(gray: np.ndarray) -> dict:
    edges = cv2.Canny(gray, 50, 150)
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    h, w = gray.shape
    area = h * w
    big = sorted(
        (float(cv2.contourArea(c)) / area for c in contours if cv2.contourArea(c) > 0.04 * area),
        reverse=True,
    )
    return {
        "large_contour_count": len(big),
        "largest_contour_fraction": round(big[0], 3) if big else 0.0,
    }


def _colorfulness(bgr_path: str) -> float:
    img = cv2.imread(bgr_path, cv2.IMREAD_COLOR)
    if img is None:
        return 0.0
    b, g, r = cv2.split(img.astype("float32"))
    rg, yb = r - g, 0.5 * (r + g) - b
    return round(float(math.sqrt(rg.std() ** 2 + yb.std() ** 2) + 0.3 * abs(rg.mean() - yb.mean())), 1)


@tool(min_scope="READ_ONLY", idempotent=True)
def inspect_image(path: str) -> str:
    """Measure one stock image for QC: sharpness, empty centre, exposure, hero-subject evidence.

    Returns JSON measurements. Does NOT decide pass/fail; the agent judges
    the numbers against the six QC rules. Laplacian variance alone does not
    separate pass from fail (accepted b2-38: 21.5, rejected b2-35: 21.5), so
    always weigh it together with Tenengrad, centre sharpness and composition.
    """
    apath = os.path.abspath(os.path.expanduser(path))
    if not any(apath.startswith(root) for root in ALLOWED_INPUT_ROOTS):
        return json.dumps({"error": f"refusing to read outside allowed roots: {apath}"})
    if not os.path.isfile(apath):
        return json.dumps({"error": f"file not found: {apath}"})
    gray = _load_gray(apath)
    h, w = gray.shape
    centre = gray[h // 4 : 3 * h // 4, w // 4 : 3 * w // 4]
    heroes = _hero_contours(gray)
    report = {
        "file": os.path.basename(apath),
        "width": int(w),
        "height": int(h),
        "megapixels": round(w * h / 1e6, 1),
        "file_kb": round(os.path.getsize(apath) / 1024, 1),
        "laplacian_variance_full": round(_lap_var(gray), 1),
        "laplacian_variance_centre": round(_lap_var(centre), 1),
        "tenengrad_full": round(_tenengrad(gray), 1),
        "tenengrad_centre": round(_tenengrad(centre), 1),
        "centre_local_contrast_std": round(float(centre.std()), 1),
        "empty_centre_fraction": _empty_centre_fraction(gray),
        "mean_brightness": round(float(gray.mean()), 1),
        "pct_near_black": round(float(np.mean(gray < 8)) * 100, 2),
        "pct_near_white": round(float(np.mean(gray > 247)) * 100, 2),
        "colorfulness": _colorfulness(apath),
        **heroes,
        "hands_possible": any(k in os.path.basename(apath).lower() for k in _HAND_WORDS),
        "hand_detector": "none: if the image shows hands or a handshake, flag REVIEW, never auto-PASS",
    }
    return json.dumps(report, indent=2)


def _clean_keywords(raw: str, cap: int, single_words: bool) -> list[str]:
    seen: list[str] = []
    for chunk in raw.split(","):
        words = chunk.strip().lower().split() if single_words else [chunk.strip().lower()]
        for word in words:
            word = re.sub(r"[^a-z0-9\- ]", "", word).strip()
            if word and word not in seen:
                seen.append(word)
    return seen[:cap]


@tool(idempotent=True)
def write_metadata(image_id: str, title: str, keywords: str) -> str:
    """Write Adobe + Dreamstime metadata JSON for one image that passed QC.

    Enforces the real caps: Adobe max 49 keywords, Dreamstime max 25
    single-word keywords (multi-word phrases are split into words).
    Writes only inside this project's out/ directory.
    """
    safe_id = re.sub(r"[^A-Za-z0-9_-]", "_", image_id)[:64]
    if not safe_id:
        return json.dumps({"error": "image_id must contain letters, digits, - or _"})
    title = " ".join(title.split())
    adobe_kw = _clean_keywords(keywords, 49, single_words=False)
    dreamstime_kw = _clean_keywords(keywords, 25, single_words=True)
    payload = {
        "image_id": safe_id,
        "title": title,
        "title_chars": len(title),
        "title_warning": "title over 200 chars" if len(title) > 200 else None,
        "adobe": {"keywords": adobe_kw, "count": len(adobe_kw), "cap": 49},
        "dreamstime": {"keywords": dreamstime_kw, "count": len(dreamstime_kw), "cap": 25},
    }
    os.makedirs(OUT_DIR, exist_ok=True)
    out_path = os.path.join(OUT_DIR, f"metadata-{safe_id}.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    payload["written_to"] = out_path
    return json.dumps(payload, indent=2)
