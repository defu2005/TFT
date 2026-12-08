"""Zero-Tesseract local reader for TFT XP current/target HUD text."""

from __future__ import annotations

import math
from typing import Any
from PIL import Image, ImageOps

from .digit_reader import DigitTemplateModel, extract_patch, segment_glyph_boxes
from .dirty_region import _normalized_pixel_box

# Bottom-left HUD XP fraction ("2/10", "26/68") right beside "Lv. x" on 1920x1080 TFT overlays.
DEFAULT_XP_BOX_1080P: tuple[float, float, float, float] = (0.238, 0.818, 0.275, 0.842)
LEGAL_XP_TARGETS = frozenset({2, 4, 6, 10, 12, 16, 20, 24, 32, 36, 40, 48, 56, 60, 64, 68, 72, 76, 80, 84, 88, 100})
_VALID_EVIDENCE_KINDS = frozenset({"real", "synthetic", "unknown"})


def _finite_float(value: Any, name: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a finite number")
    try:
        out = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{name} must be a finite number") from exc
    if not math.isfinite(out):
        raise ValueError(f"{name} must be a finite number")
    return out


def _valid_thresh(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 255:
        raise ValueError(f"{name} must be an integer in [0, 255]")
    return value


class LocalXpReader:
    """Read XP current/target text from an already-cropped Pillow image."""

    def __init__(
        self,
        *,
        model: DigitTemplateModel,
        min_digit_score: float = 0.56,
        min_margin: float = 0.02,
        fg_threshold: int = 120,
        fallback_thresholds: tuple[int, ...] = (120, 110, 145, 185, 200),
        legal_targets: frozenset[int] | None = LEGAL_XP_TARGETS,
    ) -> None:
        self.model = model
        self.min_digit_score = _finite_float(min_digit_score, "min_digit_score")
        if not 0.0 <= self.min_digit_score <= 1.0:
            raise ValueError("min_digit_score must lie within [0, 1]")
        self.min_margin = _finite_float(min_margin, "min_margin")
        if not 0.0 <= self.min_margin <= 1.0:
            raise ValueError("min_margin must lie within [0, 1]")
        self.fg_threshold = _valid_thresh(fg_threshold, "fg_threshold")
        try:
            self.fallback_thresholds = tuple(
                _valid_thresh(value, "fallback_thresholds entry") for value in fallback_thresholds
            )
        except TypeError as exc:
            raise ValueError("fallback_thresholds must be a sequence of integers") from exc
        if legal_targets is None:
            self.legal_targets = None
        else:
            try:
                parsed: set[int] = set()
                for t in legal_targets:
                    if isinstance(t, bool) or not isinstance(t, int) or t <= 0:
                        raise ValueError("legal_targets entries must be positive integers")
                    parsed.add(t)
                self.legal_targets = frozenset(parsed)
            except TypeError as exc:
                raise ValueError("legal_targets must be None or an iterable of positive integers") from exc

    @staticmethod
    def _unknown() -> dict[str, Any]:
        return {
            "schema": "tft.local_vision.xp.v1",
            "unknown_policy": "unknown != 0",
            "xp_text": None,
            "xp_current": None,
            "xp_target": None,
            "confidence": None,
            "xpUnknown": True,
        }

    def _classify_box(self, gray: Image.Image, box: tuple[int, int, int, int]) -> tuple[int | None, float | None]:
        patch = extract_patch(gray, box)
        digit, score = self.model.classify_patch(
            patch,
            min_score=self.min_digit_score,
            min_margin=self.min_margin,
        )
        if (
            digit is not None
            and not isinstance(score, bool)
            and isinstance(score, (int, float))
            and math.isfinite(float(score))
        ):
            return int(digit), float(score)

        # Robust consensus fallback when multi-prototype libraries contain a single
        # cross-class outlier prototype (uses mean of top-3 prototype similarities).
        templates = getattr(self.model, "templates", None)
        if not isinstance(templates, dict) or not templates:
            return None, None
        from .digit_reader import PATCH_DIM, _zero_mean_unit_l2  # noqa: PLC0415

        if len(patch) != PATCH_DIM:
            return None, None
        vec = _zero_mean_unit_l2(patch)
        if not any(vec):
            return None, None
        ranked: list[tuple[str, float]] = []
        for dig, protos in templates.items():
            if len(protos) < 3:
                return None, None
            sims = sorted((sum(a * b for a, b in zip(vec, p)) for p in protos), reverse=True)
            k = min(3, len(sims))
            ranked.append((dig, sum(sims[:k]) / k))
        ranked.sort(key=lambda kv: kv[1], reverse=True)
        if not ranked:
            return None, None
        best_dig, best_sim = ranked[0]
        second_sim = ranked[1][1] if len(ranked) > 1 else -1.0
        req_score = max(self.min_digit_score, 0.62)
        req_margin = max(self.min_margin, 0.04)
        if best_sim < req_score or (len(ranked) >= 2 and (best_sim - second_sim) < req_margin):
            return None, None
        return int(best_dig), round(min(100.0, max(0.0, best_sim * 100.0)), 1)

    def _decode_group(
        self, gray: Image.Image, boxes: list[tuple[int, int, int, int]]
    ) -> tuple[int | None, float | None]:
        if not 1 <= len(boxes) <= 3:
            return None, None
        digits: list[str] = []
        scores: list[float] = []
        for x1, y1, x2, y2 in boxes:
            width, height = x2 - x1, y2 - y1
            if height <= 0 or width < 2 or width > round(height * 1.15):
                return None, None
            digit, score = self._classify_box(gray, (x1, y1, x2, y2))
            if digit is None or score is None:
                return None, None
            digits.append(str(digit))
            scores.append(score)
        if len(digits) > 1 and digits[0] == "0":
            return None, None
        return int("".join(digits)), min(scores)

    def _candidate_splits(
        self, gray: Image.Image, boxes: list[tuple[int, int, int, int]]
    ) -> list[tuple[list[tuple[int, int, int, int]], list[tuple[int, int, int, int]]]]:
        candidates: list[tuple[list[tuple[int, int, int, int]], list[tuple[int, int, int, int]]]] = []
        if len(boxes) < 2:
            return candidates

        # Prefer explicit segmented slash separator over raw gap splitting so a slashless
        # two-digit integer ("24") is never fabricated into a fake "2/4" fraction.
        sep_indices: list[int] = []
        for idx in range(1, len(boxes) - 1):
            box = boxes[idx]
            width, height = box[2] - box[0], box[3] - box[1]
            digit, score = self._classify_box(gray, box)
            score_val = (
                float(score)
                if isinstance(score, (int, float)) and not isinstance(score, bool) and math.isfinite(float(score))
                else 0.0
            )
            center = (box[0] + box[2]) / 2
            centered = gray.width * 0.20 <= center <= gray.width * 0.80
            # Never discard a legitimate recognized digit like narrow '1' as a slash.
            slanted_slash_like = (digit is None or score is None) or (
                digit == 7 and width <= max(3, round(height * 0.50)) and score_val < 75.0
            )
            # Require explicit separator box (slash or thin unrecognized '/' glyph).
            # Pure digit-only sequences without a slash separator must never be hallucinated
            # into fractions (e.g. '216' must never become '2/16').
            if centered and slanted_slash_like:
                candidates.append((boxes[:idx], boxes[idx + 1 :]))
        return candidates

    def read_xp(self, im: Image.Image) -> dict[str, Any]:
        """Decode an XP fraction, abstaining whenever the visual evidence is uncertain."""
        if im.width <= 0 or im.height <= 0:
            return self._unknown()
        gray = ImageOps.grayscale(im)
        thresholds = [self.fg_threshold]
        thresholds.extend(value for value in self.fallback_thresholds if value not in thresholds)
        valid: list[tuple[float, int, int]] = []

        for threshold in thresholds:
            boxes = segment_glyph_boxes(
                gray, fg_thresh=threshold, min_height_ratio=0.08, split_wide=True
            )
            for left_boxes, right_boxes in self._candidate_splits(gray, boxes):
                current, current_score = self._decode_group(gray, left_boxes)
                target, target_score = self._decode_group(gray, right_boxes)
                if current is None or target is None or current_score is None or target_score is None:
                    continue
                if not (0 <= current <= target and target > 0):
                    continue
                if self.legal_targets is not None and target not in self.legal_targets:
                    continue
                valid.append((min(current_score, target_score), current, target))

        if not valid:
            return self._unknown()
        confidence, current, target = max(valid, key=lambda entry: entry[0])
        return {
            "schema": "tft.local_vision.xp.v1",
            "unknown_policy": "unknown != 0",
            "xp_text": f"{current}/{target}",
            "xp_current": current,
            "xp_target": target,
            "confidence": round(confidence, 1),
            "xpUnknown": False,
        }

    def read_xp_from_frame(
        self,
        im: Image.Image,
        *,
        xp_box: tuple[float, float, float, float] = DEFAULT_XP_BOX_1080P,
        evidence_kind: str = "unknown",
    ) -> dict[str, Any]:
        """Crop a normalized XP region from a frame and add its evidence metadata."""
        if not isinstance(evidence_kind, str) or evidence_kind not in _VALID_EVIDENCE_KINDS:
            raise ValueError(
                f"evidence_kind must be one of {sorted(_VALID_EVIDENCE_KINDS)}, got {evidence_kind!r}"
            )
        if im.width <= 0 or im.height <= 0:
            raise ValueError("frame image must have positive width and height")
        try:
            raw_box = tuple(xp_box)
        except TypeError:
            raise ValueError("xp_box must contain four normalized coordinates") from None
        if len(raw_box) != 4:
            raise ValueError("xp_box must contain four normalized coordinates")
        normalized_box = tuple(_finite_float(value, "xp_box coordinate") for value in raw_box)
        x1, y1, x2, y2 = normalized_box
        if not (0.0 <= x1 < x2 <= 1.0 and 0.0 <= y1 < y2 <= 1.0):
            raise ValueError(f"Invalid normalized xp_box coordinates: {normalized_box!r}")

        px_box = _normalized_pixel_box(normalized_box, im.size)
        if px_box[2] <= px_box[0] or px_box[3] <= px_box[1]:
            res = self._unknown()
        else:
            res = self.read_xp(im.crop(px_box))
        res["evidence_kind"] = evidence_kind
        res["xp_box"] = normalized_box
        return res
