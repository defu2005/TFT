"""Zero-Tesseract local Vision HUD digit and level reader using NCC glyph templates."""

from __future__ import annotations

import json
import math
from pathlib import Path
import time
from PIL import Image, ImageOps

try:
    import numpy as np  # type: ignore
except ImportError:  # pragma: no cover - pure stdlib fallback used on minimal environments
    np = None  # type: ignore[assignment]

PATCH_W = 16
PATCH_H = 24
PATCH_DIM = PATCH_W * PATCH_H
# Lề trái thêm cho ô vàng, tính ở độ rộng khung 1920 px (profile set19-1080p); đổi theo độ phân giải thật.
GOLD_LEFT_PAD_PX = 7
GOLD_PAD_REF_WIDTH = 1920

DEFAULT_MODEL_PATH = Path(__file__).resolve().parent / "models" / "set19-digits-v1.json"
DEFAULT_PROFILE_PATH = Path(__file__).resolve().parents[2] / "hud-ocr" / "profiles" / "set19-1080p.json"
DESKTOP_BOXES = {
    "viewport": [0, 0, 1, 1],
    "gold": [0.473, 590 / 720, 635 / 1280, 614 / 720],
    "level": [159 / 1280, 587 / 720, 211 / 1280, 606 / 720],
}


def _zero_mean_unit_l2(values: list[float]) -> list[float]:
    n = len(values)
    if n == 0:
        return []
    mean = sum(values) / n
    centered = [v - mean for v in values]
    norm = math.sqrt(sum(v * v for v in centered))
    if norm <= 1e-6:
        return [0.0] * n
    inv = 1.0 / norm
    return [round(v * inv, 5) for v in centered]


def extract_patch(gray: Image.Image, box: tuple[int, int, int, int]) -> list[float]:
    """Crop, resize to 16x24, and zero-mean unit-L2 normalize a glyph bounding box."""
    crop = gray.crop(box).resize((PATCH_W, PATCH_H), Image.Resampling.BICUBIC)
    vals = [float(b) for b in crop.tobytes()]
    return _zero_mean_unit_l2(vals)


def segment_glyph_boxes(
    gray: Image.Image,
    *,
    fg_thresh: int = 160,
    min_height_ratio: float = 0.25,
    split_wide: bool = True,
) -> list[tuple[int, int, int, int]]:
    """Segment bright foreground glyph bounding boxes via vertical/horizontal projections."""
    w, h = gray.size
    if w < 4 or h < 6:
        return []
    raw = gray.tobytes()
    col_counts = [0] * w
    for y in range(h):
        row_off = y * w
        for x in range(w):
            if raw[row_off + x] >= fg_thresh:
                col_counts[x] += 1

    # Detect foreground column spans
    spans: list[tuple[int, int]] = []
    in_span = False
    start = 0
    for x, count in enumerate(col_counts):
        if count >= 1 and not in_span:
            in_span = True
            start = x
        elif count == 0 and in_span:
            spans.append((start, x))
            in_span = False
    if in_span:
        spans.append((start, w))

    # Optional split of merged wide glyph pairs at minimum-density valley near center
    refined_spans: list[tuple[int, int]] = []
    min_h = max(4, round(h * min_height_ratio))
    for x1, x2 in spans:
        bw = x2 - x1
        if split_wide and bw >= max(10, round(h * 0.82)):
            lo = x1 + max(3, bw // 4)
            hi = x2 - max(3, bw // 4)
            if lo < hi:
                split_x = min(range(lo, hi), key=lambda cx: col_counts[cx])
                if col_counts[split_x] <= max(2, h // 6):
                    refined_spans.append((x1, split_x))
                    refined_spans.append((split_x + (1 if col_counts[split_x] == 0 else 0), x2))
                    continue
        refined_spans.append((x1, x2))

    boxes: list[tuple[int, int, int, int]] = []
    for x1, x2 in refined_spans:
        if x2 - x1 < 2:
            continue
        top = h
        bottom = -1
        for y in range(h):
            row_off = y * w
            for x in range(x1, x2):
                if raw[row_off + x] >= fg_thresh:
                    if y < top:
                        top = y
                    if y > bottom:
                        bottom = y
                    break
        if bottom < top:
            continue
        y1 = max(0, top - 1)
        y2 = min(h, bottom + 2)
        if (y2 - y1) < min_h:
            continue
        boxes.append((max(0, x1 - 1), y1, min(w, x2 + 1), y2))
    return boxes


class DigitTemplateModel:
    """Multi-prototype normalized cross-correlation (NCC) classifier for digits 0..9."""

    def __init__(self, templates: dict[str, list[list[float]]]) -> None:
        cleaned: dict[str, list[list[float]]] = {}
        for digit in (str(d) for d in range(10)):
            protos = templates.get(digit) or []
            normed = [_zero_mean_unit_l2([float(x) for x in p]) for p in protos if len(p) == PATCH_DIM]
            normed = [p for p in normed if any(p)]
            if normed:
                cleaned[digit] = normed
        self.templates = cleaned
        self._flat_labels: list[str] = []
        flat_vecs: list[list[float]] = []
        for digit, protos in self.templates.items():
            for proto in protos:
                self._flat_labels.append(digit)
                flat_vecs.append(proto)
        self._np_matrix = np.asarray(flat_vecs, dtype=np.float32) if (np is not None and flat_vecs) else None

    @classmethod
    def from_file(cls, path: str | Path) -> "DigitTemplateModel":
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("Digit template model JSON payload must be an object")
        templates = payload.get("templates", {})
        if not isinstance(templates, dict):
            raise ValueError("Digit template model 'templates' field must be an object")
        return cls(templates)

    def classify_patch(
        self,
        vec: list[float],
        *,
        min_score: float = 0.56,
        min_margin: float = 0.03,
    ) -> tuple[int | None, float | None]:
        """Classify a single 16x24 patch; return (digit, conf_pct) or (None, None)."""
        if not self.templates or len(vec) != PATCH_DIM:
            return None, None
        vec = _zero_mean_unit_l2(vec)
        if not any(vec):
            return None, None

        per_digit_best: dict[str, float] = {}
        if self._np_matrix is not None and np is not None:
            q = np.asarray(vec, dtype=np.float32)
            scores = self._np_matrix @ q
            for idx, digit in enumerate(self._flat_labels):
                s = float(scores[idx])
                if s > per_digit_best.get(digit, -2.0):
                    per_digit_best[digit] = s
        else:
            for digit, protos in self.templates.items():
                best = max(sum(a * b for a, b in zip(vec, p)) for p in protos)
                per_digit_best[digit] = best

        ranked = sorted(per_digit_best.items(), key=lambda kv: kv[1], reverse=True)
        best_digit, best_score = ranked[0]
        second_score = ranked[1][1] if len(ranked) > 1 else -1.0

        if best_score < min_score:
            return None, None
        if len(ranked) >= 2 and (best_score - second_score) < min_margin:
            return None, None
        conf = round(min(100.0, max(0.0, best_score * 100.0)), 1)
        return int(best_digit), conf


def _pixel_box(roi: list[float] | tuple[float, float, float, float], size: tuple[int, int]) -> tuple[int, int, int, int]:
    w, h = size
    return (
        max(0, round(roi[0] * w)),
        max(0, round(roi[1] * h)),
        min(w, round(roi[2] * w)),
        min(h, round(roi[3] * h)),
    )


class LocalHudVisionReader:
    """Zero-Tesseract fast local HUD gold & level reader with desktop geometry fallback."""

    def __init__(
        self,
        *,
        model_path: str | Path | None = DEFAULT_MODEL_PATH,
        model: DigitTemplateModel | None = None,
        profile_path: str | Path | None = DEFAULT_PROFILE_PATH,
        min_digit_score: float = 0.62,
        min_margin: float = 0.03,
        fg_threshold: int = 162,
        fallback_thresholds: tuple[int, ...] = (140, 180),
        fallback_min_score: float = 0.68,
        fallback_min_margin: float = 0.04,
        single_field_min_conf: float = 92.0,
    ) -> None:
        if model is not None:
            self.model = model
        elif model_path is not None and Path(model_path).is_file():
            self.model = DigitTemplateModel.from_file(model_path)
        else:
            self.model = DigitTemplateModel({})

        self.profile = dict(DESKTOP_BOXES)
        if profile_path is not None and Path(profile_path).is_file():
            overrides = json.loads(Path(profile_path).read_text(encoding="utf-8"))
            for key in ("viewport", "gold", "level", "fallback_profile"):
                if key in overrides:
                    self.profile[key] = overrides[key]
        self.fallback_profile = (
            dict(DESKTOP_BOXES) if self.profile.get("fallback_profile") == "desktop" else None
        )
        self.min_digit_score = float(min_digit_score)
        self.min_margin = float(min_margin)
        self.fg_threshold = int(fg_threshold)
        self.fallback_thresholds = tuple(int(t) for t in fallback_thresholds)
        self.fallback_min_score = float(fallback_min_score)
        self.fallback_min_margin = float(fallback_min_margin)
        self.single_field_min_conf = float(single_field_min_conf)

    def _threshold_passes(self) -> list[tuple[int, float, float]]:
        passes = [(self.fg_threshold, self.min_digit_score, self.min_margin)]
        fb_score = max(self.min_digit_score, self.fallback_min_score)
        fb_margin = max(self.min_margin, self.fallback_min_margin)
        for thresh in self.fallback_thresholds:
            if thresh != self.fg_threshold:
                passes.append((thresh, fb_score, fb_margin))
        return passes

    def _decode_digit_sequence(
        self,
        gray: Image.Image,
        boxes: list[tuple[int, int, int, int]],
        *,
        max_digits: int,
        allow_zero: bool,
        min_score: float | None = None,
        min_margin: float | None = None,
    ) -> tuple[int | None, float | None]:
        if not boxes or len(boxes) > max_digits:
            return None, None
        eff_min_score = self.min_digit_score if min_score is None else min_score
        eff_min_margin = self.min_margin if min_margin is None else min_margin
        digits: list[int] = []
        confs: list[float] = []
        for box in boxes:
            bw = box[2] - box[0]
            bh = box[3] - box[1]
            # Reject wide banners / non-digit glyphs
            if bh <= 0 or bw > round(bh * 1.15):
                return None, None
            patch = extract_patch(gray, box)
            d, c = self.model.classify_patch(
                patch, min_score=eff_min_score, min_margin=eff_min_margin
            )
            if d is None or c is None:
                return None, None
            digits.append(d)
            confs.append(c)
        if len(digits) >= 2 and digits[0] == 0:
            return None, None
        value = int("".join(str(d) for d in digits))
        if not allow_zero and value == 0:
            return None, None
        return value, round(min(confs), 1)

    def _read_gold_crop(
        self,
        crop_im: Image.Image,
        *,
        passes: list[tuple[int, float, float]] | None = None,
    ) -> tuple[int | None, float | None]:
        gray = ImageOps.grayscale(crop_im)
        for fg_thresh, min_score, min_margin in (passes if passes is not None else self._threshold_passes()):
            full_digits = 0
            for left_trim in (0.0, 0.18):
                sub = gray if left_trim == 0.0 else gray.crop((round(gray.width * left_trim), 0, gray.width, gray.height))
                boxes = segment_glyph_boxes(sub, fg_thresh=fg_thresh, min_height_ratio=0.35)
                # Filter out tiny noise ticks before/after digits if rightmost cluster is clean
                digit_boxes = [b for b in boxes if (b[3] - b[1]) >= max(6, round(sub.height * 0.40))]
                if left_trim == 0.0:
                    full_digits = len(digit_boxes)
                elif len(digit_boxes) < full_digits:
                    # Cat mep trai lam mat chu so dau: ket qua cat co it chu so hon crop day du la so sai, bo qua.
                    continue
                val, conf = self._decode_digit_sequence(
                    sub,
                    digit_boxes,
                    max_digits=3,
                    allow_zero=True,
                    min_score=min_score,
                    min_margin=min_margin,
                )
                if val is not None and 0 <= val <= 999:
                    return val, conf
        return None, None

    def _read_level_crop(
        self,
        crop_im: Image.Image,
        *,
        passes: list[tuple[int, float, float]] | None = None,
    ) -> tuple[int | None, float | None]:
        gray = ImageOps.grayscale(crop_im)
        h = gray.height
        for fg_thresh, min_score, min_margin in (passes if passes is not None else self._threshold_passes()):
            boxes = segment_glyph_boxes(gray, fg_thresh=fg_thresh, min_height_ratio=0.32)
            if len(boxes) < 2:
                # Must have prefix label (e.g. Lvl/Lv/Cap) + level digits
                continue
            # Inspect rightmost 1 or 2 boxes as candidate level number (1..12)
            right_boxes = [b for b in boxes if (b[3] - b[1]) >= max(6, round(h * 0.35))]
            if len(right_boxes) < 2:
                continue

            for k in (2, 1):
                if len(right_boxes) <= k:
                    continue
                cand = right_boxes[-k:]
                prefix = right_boxes[:-k]
                # Prefix must sit left of level digits; skip if separator gap looks like fraction noise inside digits
                if prefix[-1][2] > cand[0][0]:
                    continue
                # Reject XP fraction pattern like "8/20" when k == 2 and the two digits span separated sides of '/'.
                # Chieu cao dung la chieu cao glyph (18 px o 1080p), khong phai chieu cao crop (28 px): voi crop 28 px
                # nguong 13 px cho phep chu 'l' cua 'Lvl.' (cach '2' 11 px) lot vao lam chu so 1 -> doc 12 thay vi 2.
                # Chu so lien nhau tren gold 3 chu so cach 0-4 px.
                glyph_h = cand[0][3] - cand[0][1]
                if k == 2 and (cand[1][0] - cand[0][2]) > round(glyph_h * 0.45):
                    continue
                val, conf = self._decode_digit_sequence(
                    gray,
                    cand,
                    max_digits=2,
                    allow_zero=False,
                    min_score=min_score,
                    min_margin=min_margin,
                )
                if val is not None and 1 <= val <= 12:
                    return val, conf
        return None, None

    def _is_detected(
        self,
        gold: int | None,
        gold_conf: float | None,
        level: int | None,
        level_conf: float | None,
    ) -> bool:
        """Confirm HUD when both fields decode OR a single field hits ultra-high confidence."""
        return (
            (gold is not None and level is not None)
            or (gold is not None and (gold_conf or 0.0) >= self.single_field_min_conf)
            or (level is not None and (level_conf or 0.0) >= self.single_field_min_conf)
        )

    def _crop_profile_rois(self, im: Image.Image, prof: dict) -> tuple[Image.Image, Image.Image]:
        vp = prof["viewport"]
        if vp != [0, 0, 1, 1]:
            im = im.crop(_pixel_box(vp, im.size))
        x0, y0, x1, y1 = _pixel_box(prof["gold"], im.size)
        # Vang ba chu so (>= 100) bi cat mep trai o o cu: chu so dau nam ngoai crop, doc thanh 16/13 hoac None.
        # Noi lề 7 px (o 1920 px) sang trai: tren 706 dong chi muc doi 26 gia tri vang, deu la khoi phuc chu so dau
        # (16->116, 61->161, 13->113, None->100/103). Pad 7 dua dong xu vao crop cua so 1 chu so; nhanh cat bo dong xu
        # nhung dieu kien dem loai no, nen 25 dong chi giam do tin cay 100.0->99.9, gia tri giu nguyen (xem goal.md, M2).
        pad = round(GOLD_LEFT_PAD_PX * im.width / GOLD_PAD_REF_WIDTH)
        gold = im.crop((max(0, x0 - pad), y0, x1, y1))
        return gold, im.crop(_pixel_box(prof["level"], im.size))

    def _read_with_profile(
        self,
        im: Image.Image,
        prof: dict,
        *,
        passes: list[tuple[int, float, float]] | None = None,
    ) -> tuple[bool, int | None, float | None, int | None, float | None]:
        gold_crop, level_crop = self._crop_profile_rois(im, prof)
        gold, gold_conf = self._read_gold_crop(gold_crop, passes=passes)
        level, level_conf = self._read_level_crop(level_crop, passes=passes)
        detected = self._is_detected(gold, gold_conf, level, level_conf)
        return detected, gold, gold_conf, level, level_conf

    def read(self, im: Image.Image) -> dict:
        """Extract canonical HUD state + latency telemetry without calling Tesseract."""
        t0 = time.perf_counter()
        all_passes = self._threshold_passes()
        primary_passes = all_passes[:1]
        fallback_passes = all_passes[1:]
        profiles = [self.profile] + ([self.fallback_profile] if self.fallback_profile is not None else [])

        best: tuple[bool, int | None, float | None, int | None, float | None] = (False, None, None, None, None)
        primary_state: list[tuple[Image.Image, Image.Image, int | None, float | None, int | None, float | None]] = []

        # Tier 1: try primary threshold across all profiles first; return immediately on dual-field hit.
        for prof in profiles:
            gold_crop, level_crop = self._crop_profile_rois(im, prof)
            g, gc = self._read_gold_crop(gold_crop, passes=primary_passes)
            l, lc = self._read_level_crop(level_crop, passes=primary_passes)
            det = self._is_detected(g, gc, l, lc)
            if det and g is not None and l is not None:
                best = (det, g, gc, l, lc)
                break
            if det and not best[0]:
                best = (det, g, gc, l, lc)
            primary_state.append((gold_crop, level_crop, g, gc, l, lc))
        else:
            # Tier 2: fill any missing field(s) per profile with fallback thresholds, merging across tiers.
            if fallback_passes:
                for gold_crop, level_crop, g, gc, l, lc in primary_state:
                    if g is None:
                        g, gc = self._read_gold_crop(gold_crop, passes=fallback_passes)
                    if l is None:
                        l, lc = self._read_level_crop(level_crop, passes=fallback_passes)
                    det = self._is_detected(g, gc, l, lc)
                    if det and g is not None and l is not None:
                        best = (det, g, gc, l, lc)
                        break
                    if det and not best[0]:
                        best = (det, g, gc, l, lc)

        detected, gold, gold_conf, level, level_conf = best
        latency_ms = (time.perf_counter() - t0) * 1000.0

        return {
            "hudDetected": detected,
            "gold": gold if detected else None,
            "level": level if detected else None,
            "confidences": {
                "gold": gold_conf if detected else None,
                "level": level_conf if detected else None,
            },
            "latencyMs": round(latency_ms, 3),
            "backend": "local-vision",
        }
