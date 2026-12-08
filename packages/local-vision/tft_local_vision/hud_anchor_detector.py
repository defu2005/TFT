"""Pillow-only detection of the TFT shop HUD anchor."""

from __future__ import annotations

import math
from typing import Any

from PIL import Image


VALID_EVIDENCE_KINDS = frozenset({"real", "synthetic", "unknown"})
ROI = tuple[float, float, float, float]
UNKNOWN_POLICY = "unknown != 0"


def _validated_box(box: tuple[float, float, float, float]) -> ROI:
    try:
        if len(box) != 4 or any(isinstance(value, bool) for value in box):
            raise ValueError
        x1, y1, x2, y2 = (float(value) for value in box)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("shop_box_norm must contain four finite coordinates") from exc
    if not all(math.isfinite(v) for v in (x1, y1, x2, y2)):
        raise ValueError("shop_box_norm coordinates must be finite")
    if not (0.0 <= x1 < x2 <= 1.0 and 0.0 <= y1 < y2 <= 1.0):
        raise ValueError("shop_box_norm must be ordered and lie within [0, 1]")
    return x1, y1, x2, y2


def _clamp_box(box: tuple[float, float, float, float]) -> ROI:
    x1, y1, x2, y2 = box
    x1, y1 = max(0.0, min(1.0, x1)), max(0.0, min(1.0, y1))
    x2, y2 = max(0.0, min(1.0, x2)), max(0.0, min(1.0, y2))
    if x2 <= x1:
        if x1 >= 1.0:
            x1 = 1.0 - 1e-6
        x2 = min(1.0, x1 + 1e-6)
    if y2 <= y1:
        if y1 >= 1.0:
            y1 = 1.0 - 1e-6
        y2 = min(1.0, y1 + 1e-6)
    return x1, y1, x2, y2


def derive_hud_boxes_from_shop_anchor(
    shop_box_norm: tuple[float, float, float, float],
) -> dict[str, ROI]:
    """Derive normalized shop, slot, gold, and level regions from the shop band."""
    sx1, sy1, sx2, sy2 = _validated_box(shop_box_norm)
    width, height = sx2 - sx1, sy2 - sy1
    boxes: dict[str, ROI] = {"shop": (sx1, sy1, sx2, sy2)}
    for index in range(5):
        left = sx1 + width * index / 5.0
        right = sx1 + width * (index + 1) / 5.0
        boxes[f"shopSlot{index}"] = _clamp_box((left, sy1, right, sy2))

    # Gold sits just above the right side of the shop band in the bottom HUD.
    boxes["gold"] = _clamp_box((sx1 + width * 0.70, sy1 - height * 0.62,
                                sx1 + width * 0.98, sy1 - height * 0.08))
    # Level controls occupy the compact area left of the shop, above the XP bar.
    boxes["level"] = _clamp_box((sx1 - width * 0.20, sy1 - height * 0.48,
                                 sx1 - width * 0.015, sy1 + height * 0.08))
    return boxes


def _abstain(evidence_kind: str) -> dict[str, Any]:
    return {
        "detected": False,
        "shop_box_norm": None,
        "anchor_confidence": 0.0,
        "derived_boxes": {},
        "evidence_kind": evidence_kind,
        "unknown_policy": UNKNOWN_POLICY,
    }


def _build_integral(pixels: list[int], width: int, height: int) -> list[list[int]]:
    """Build 2D prefix sums for O(1) rectangular luma queries."""
    sat = [[0] * (width + 1) for _ in range(height + 1)]
    for y in range(height):
        row_acc = 0
        row_offset = y * width
        prev_row = sat[y]
        cur_row = sat[y + 1]
        for x in range(width):
            row_acc += pixels[row_offset + x]
            cur_row[x + 1] = prev_row[x + 1] + row_acc
    return sat


def _rect_mean(sat: list[list[int]], x1: int, y1: int, x2: int, y2: int) -> float:
    area = (x2 - x1) * (y2 - y1)
    if area <= 0:
        return 0.0
    total = sat[y2][x2] - sat[y1][x2] - sat[y2][x1] + sat[y1][x1]
    return total / area


def detect_shop_band_anchor(
    im: Image.Image,
    *,
    evidence_kind: str = "unknown",
    min_contrast: float = 12.0,
) -> dict[str, Any]:
    """Find a centered dark TFT shop strip in the lower HUD band, or abstain.

    Compares vertically-averaged candidate lower-band windows against both the
    arena strip directly above and the left/right flanking regions, which handles
    bright champion portrait splatters inside the shop without breaking width runs.
    """
    if evidence_kind not in VALID_EVIDENCE_KINDS:
        raise ValueError(f"invalid evidence_kind: {evidence_kind!r}")
    if isinstance(min_contrast, bool):
        raise ValueError("min_contrast must be a finite positive number")
    try:
        min_contrast = float(min_contrast)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("min_contrast must be a finite positive number") from exc
    if not math.isfinite(min_contrast) or min_contrast <= 0:
        raise ValueError("min_contrast must be a finite positive number")

    width, height = im.size
    if width <= 0 or height <= 0:
        return _abstain(evidence_kind)

    gray = im.convert("L")
    scale = min(1.0, 320.0 / width, 180.0 / height)
    if scale < 1.0:
        gray = gray.resize((max(1, round(width * scale)), max(1, round(height * scale))), Image.Resampling.BILINEAR)
    sw, sh = gray.size
    if sw < 40 or sh < 40:
        return _abstain(evidence_kind)

    flattened = gray.get_flattened_data() if hasattr(gray, "get_flattened_data") else gray.getdata()
    pixels = list(flattened)
    if not pixels or max(pixels) - min(pixels) < min_contrast:
        return _abstain(evidence_kind)

    y_lower = max(0, int(0.72 * sh))
    lower_pixels = pixels[y_lower * sw:]
    if not lower_pixels or max(lower_pixels) - min(lower_pixels) < min_contrast:
        return _abstain(evidence_kind)

    sat = _build_integral(pixels, sw, sh)
    canonical_w = sh * (16.0 / 9.0)
    span_widths = [
        max(16, min(sw - 4, int(round(canonical_w * frac))))
        for frac in (0.50, 0.56, 0.62, 0.68)
    ]
    span_widths = sorted(set(span_widths))
    y_tops = [y for y in range(int(0.80 * sh), int(0.90 * sh), max(1, sh // 60))]
    heights = sorted(set(max(8, int(round(sh * frac))) for frac in (0.12, 0.145, 0.17)))

    best_score = -1.0
    best_cand: tuple[int, int, int, int, float, float, float] | None = None
    step_x = max(2, sw // 64)
    upper_pad = max(6, int(round(sh * 0.08)))
    flank_pad = max(6, int(round(sw * 0.08)))

    for cand_w in span_widths:
        if cand_w >= sw - 2 * flank_pad:
            continue
        x_min = max(2, int(sw * 0.06))
        x_max = min(sw - cand_w - 2, int(sw * 0.94) - cand_w)
        if x_max < x_min:
            continue
        for cand_h in heights:
            for y1 in y_tops:
                y2 = min(sh, y1 + cand_h)
                if y2 - y1 < max(8, int(sh * 0.09)):
                    continue
                up_y1 = max(int(0.68 * sh), y1 - upper_pad)
                for x1 in range(x_min, x_max + 1, step_x):
                    x2 = x1 + cand_w
                    center = (x1 + x2) / (2.0 * sw)
                    if abs(center - 0.5) > 0.22:
                        continue
                    box_mean = _rect_mean(sat, x1, y1, x2, y2)
                    up_mean = _rect_mean(sat, x1, up_y1, x2, y1)
                    left_mean = _rect_mean(sat, max(0, x1 - flank_pad), y1, x1, y2)
                    right_mean = _rect_mean(sat, x2, y1, min(sw, x2 + flank_pad), y2)
                    flank_mean = 0.5 * (left_mean + right_mean)
                    up_drop = up_mean - box_mean
                    flank_drop = flank_mean - box_mean
                    # Require BOTH an upper arena border drop AND darker center vs side flanks.
                    if up_drop < max(16.0, min_contrast * 1.35):
                        continue
                    if flank_drop < max(10.0, min_contrast * 0.85):
                        continue
                    # Guard against one-sided deep shadow / occluded flank distortion.
                    if min(left_mean, right_mean) - box_mean < -25.0:
                        continue
                    center_bonus = max(0.0, 1.0 - abs(center - 0.5) / 0.22)
                    score = min(up_drop, 120.0) * 0.55 + min(flank_drop, 90.0) * 0.45 + center_bonus * 12.0
                    if score > best_score:
                        best_score = score
                        best_cand = (x1, y1, x2, y2, up_drop, flank_drop, center_bonus)

    if best_cand is None:
        return _abstain(evidence_kind)

    x1, y1, x2, y2, up_drop, flank_drop, center_bonus = best_cand
    contrast_norm = min(1.0, (up_drop + flank_drop) / max(60.0, min_contrast * 5.0))
    confidence = max(0.0, min(1.0, 0.75 * contrast_norm + 0.25 * center_bonus))
    if confidence < 0.55:
        return _abstain(evidence_kind)

    box = (x1 / sw, y1 / sh, x2 / sw, y2 / sh)
    return {
        "detected": True,
        "shop_box_norm": box,
        "anchor_confidence": round(confidence, 4),
        "derived_boxes": derive_hud_boxes_from_shop_anchor(box),
        "evidence_kind": evidence_kind,
        "unknown_policy": UNKNOWN_POLICY,
    }
