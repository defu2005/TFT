"""Zero-Tesseract local reader for HP and stage/round HUD fields."""

from __future__ import annotations

import time
from PIL import Image, ImageOps

from .digit_reader import DigitTemplateModel, extract_patch, segment_glyph_boxes


class LocalHpStageReader:
    """Read numeric HP and S-R stage text using the shared digit templates."""

    def __init__(
        self,
        *,
        model: DigitTemplateModel,
        min_digit_score: float = 0.62,
        min_margin: float = 0.03,
        fg_threshold: int = 162,
    ) -> None:
        self.model = model
        self.min_digit_score = float(min_digit_score)
        self.min_margin = float(min_margin)
        self.fg_threshold = int(fg_threshold)

    def _decode(self, gray: Image.Image, boxes: list[tuple[int, int, int, int]]) -> tuple[str | None, float | None]:
        if not boxes or len(boxes) > 3:
            return None, None
        digits: list[str] = []
        confidences: list[float] = []
        for box in boxes:
            x1, y1, x2, y2 = box
            if y2 <= y1 or x2 - x1 > round((y2 - y1) * 1.15):
                return None, None
            digit, confidence = self.model.classify_patch(
                extract_patch(gray, box),
                min_score=self.min_digit_score,
                min_margin=self.min_margin,
            )
            if digit is None or confidence is None:
                return None, None
            digits.append(str(digit))
            confidences.append(confidence)
        if len(digits) > 1 and digits[0] == "0":
            return None, None
        return "".join(digits), round(min(confidences), 1)

    def read_hp(self, im: Image.Image) -> tuple[int | None, float | None]:
        gray = ImageOps.grayscale(im)
        boxes = segment_glyph_boxes(gray, fg_thresh=self.fg_threshold, min_height_ratio=0.12)
        text, confidence = self._decode(gray, boxes)
        if text is None:
            return None, None
        value = int(text)
        if not 1 <= value <= 100:
            return None, None
        return value, confidence

    def read_stage(self, im: Image.Image) -> tuple[str | None, float | None]:
        gray = ImageOps.grayscale(im)
        boxes = segment_glyph_boxes(gray, fg_thresh=self.fg_threshold, min_height_ratio=0.08)
        if len(boxes) != 3:
            return None, None
        left, sep, right = boxes
        left_h = left[3] - left[1]
        right_h = right[3] - right[1]
        sh = sep[3] - sep[1]
        sw = sep[2] - sep[0]
        if (
            sh <= 0
            or sw < max(3, sh + 1)
            or sh > round(min(left_h, right_h) * 0.45)
        ):
            return None, None
        sep_pixels = list(gray.crop(sep).tobytes())
        if not sep_pixels or (sum(1 for px in sep_pixels if px >= self.fg_threshold) / len(sep_pixels)) < 0.50:
            return None, None
        ltext, lc = self._decode(gray, [left])
        rtext, rc = self._decode(gray, [right])
        if ltext is None or rtext is None or lc is None or rc is None:
            return None, None
        stage, round_num = int(ltext), int(rtext)
        if not 1 <= stage <= 8 or not 1 <= round_num <= 7:
            return None, None
        return f"{stage}-{round_num}", round(min(lc, rc), 1)

    def read(self, im: Image.Image) -> dict:
        start = time.perf_counter()
        hp, hp_conf = self.read_hp(im)
        stage, stage_conf = self.read_stage(im)
        return {
            "hp": hp,
            "stage": stage,
            "hpUnknown": hp is None,
            "stageUnknown": stage is None,
            "confidences": {"hp": hp_conf, "stage": stage_conf},
            "backend": "local-vision",
            "latencyMs": round((time.perf_counter() - start) * 1000.0, 3),
        }
