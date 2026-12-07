"""Zero-Tesseract reader for single-digit TFT shop champion prices."""

from __future__ import annotations

from pathlib import Path
import time

from PIL import Image, ImageOps

from .digit_reader import (
    DEFAULT_MODEL_PATH,
    DigitTemplateModel,
    extract_patch,
    segment_glyph_boxes,
)


class LocalShopPriceReader:
    """Read one champion price digit per shop slot using local digit templates."""

    def __init__(
        self,
        *,
        model_path: str | Path | None = DEFAULT_MODEL_PATH,
        model: DigitTemplateModel | None = None,
        min_digit_score: float = 0.62,
        min_margin: float = 0.03,
        fg_threshold: int = 162,
    ) -> None:
        if model is not None:
            self.model = model
        elif model_path is not None and Path(model_path).is_file():
            self.model = DigitTemplateModel.from_file(model_path)
        else:
            self.model = DigitTemplateModel({})
        self.min_digit_score = float(min_digit_score)
        self.min_margin = float(min_margin)
        self.fg_threshold = int(fg_threshold)

    def read_slot_price(self, im: Image.Image) -> tuple[int | None, float | None]:
        """Return a confident TFT price from 1 to 5, or abstain with (None, None)."""
        gray = ImageOps.grayscale(im)
        # Count every digit-height foreground column span before rejecting widths.
        # A thin '1' can be narrower than the segmenter's normal glyph minimum;
        # dropping it first would let a crop containing "12" look like one digit.
        width, height = gray.size
        raw = gray.tobytes()
        spans: list[tuple[int, int]] = []
        in_span = False
        start = 0
        for x in range(width):
            has_foreground = any(
                raw[y * width + x] >= self.fg_threshold for y in range(height)
            )
            if has_foreground and not in_span:
                start = x
                in_span = True
            elif not has_foreground and in_span:
                spans.append((start, x))
                in_span = False
        if in_span:
            spans.append((start, width))
        min_height = max(4, round(height * 0.35))
        digit_height_spans = 0
        for x1, x2 in spans:
            top = height
            bottom = -1
            for y in range(height):
                if any(raw[y * width + x] >= self.fg_threshold for x in range(x1, x2)):
                    top = min(top, y)
                    bottom = max(bottom, y)
            if bottom >= top and bottom - top + 1 >= min_height:
                digit_height_spans += 1
        if digit_height_spans != 1:
            return None, None

        boxes = segment_glyph_boxes(gray, fg_thresh=self.fg_threshold, min_height_ratio=0.35)
        if len(boxes) != 1:
            return None, None
        box = boxes[0]
        width, height = box[2] - box[0], box[3] - box[1]
        if height <= 0 or width > round(height * 1.15):
            return None, None
        digit, confidence = self.model.classify_patch(
            extract_patch(gray, box),
            min_score=self.min_digit_score,
            min_margin=self.min_margin,
        )
        if digit is None or confidence is None or not 1 <= digit <= 5:
            return None, None
        return digit, confidence

    def read_shop_prices(self, slot_images) -> dict:
        """Read each slot and return prices, unknown indices, confidence, and latency."""
        started = time.perf_counter()
        prices: list[int | None] = []
        confidences: list[float | None] = []
        for image in slot_images:
            price, confidence = self.read_slot_price(image)
            prices.append(price)
            confidences.append(confidence)
        return {
            "prices": prices,
            "unknownSlots": [i for i, price in enumerate(prices) if price is None],
            "confidences": confidences,
            "backend": "local-vision",
            "latencyMs": round((time.perf_counter() - started) * 1000.0, 3),
        }
