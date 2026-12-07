"""Pillow-only synthetic tests for the zero-Tesseract shop price reader."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

from PIL import Image, ImageDraw

PKG_ROOT = Path(__file__).resolve().parents[1]
if str(PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(PKG_ROOT))

from tft_local_vision.digit_reader import DigitTemplateModel, extract_patch, segment_glyph_boxes  # noqa: E402
from tft_local_vision.shop_price_reader import LocalShopPriceReader  # noqa: E402


def _glyph(digit: int) -> Image.Image:
    im = Image.new("L", (24, 34), 0)
    draw = ImageDraw.Draw(im)
    segs = {
        "a": (5, 4, 18, 7), "b": (16, 6, 19, 16), "c": (16, 18, 19, 28),
        "d": (5, 27, 18, 30), "e": (4, 18, 7, 28), "f": (4, 6, 7, 16),
        "g": (5, 15, 18, 18),
    }
    digits = {
        0: "abcdef", 1: "bc", 2: "abged", 3: "abgcd", 4: "fgbc",
        5: "afgcd", 6: "afedcg", 7: "abc", 8: "abcdefg", 9: "abfgcd",
    }
    for segment in digits[digit]:
        draw.rectangle(segs[segment], fill=245)
    return im


def _model() -> DigitTemplateModel:
    templates: dict[str, list[list[float]]] = {}
    for digit in range(10):
        glyph = _glyph(digit)
        box = segment_glyph_boxes(glyph, fg_thresh=150, split_wide=False)[0]
        templates[str(digit)] = [extract_patch(glyph, box)]
    return DigitTemplateModel(templates)


class LocalShopPriceReaderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.reader = LocalShopPriceReader(
            model=_model(), min_digit_score=0.70, min_margin=0.04, fg_threshold=150
        )

    def test_reads_only_single_digit_prices_one_through_five(self) -> None:
        for price in range(1, 6):
            value, confidence = self.reader.read_slot_price(_glyph(price))
            self.assertEqual(value, price)
            self.assertIsNotNone(confidence)
        for invalid in (0, 6, 7, 8, 9):
            self.assertEqual(self.reader.read_slot_price(_glyph(invalid)), (None, None))

    def test_rejects_blank_multidigit_and_low_confidence_images(self) -> None:
        self.assertEqual(self.reader.read_slot_price(Image.new("RGB", (60, 40), "black")), (None, None))
        multi = Image.new("L", (52, 34), 0)
        multi.paste(_glyph(1), (0, 0))
        multi.paste(_glyph(2), (28, 0))
        self.assertEqual(self.reader.read_slot_price(multi), (None, None))
        uncertain = LocalShopPriceReader(model=_model(), min_digit_score=1.01)
        self.assertEqual(uncertain.read_slot_price(_glyph(1)), (None, None))
        glyph = _glyph(1)
        box = segment_glyph_boxes(glyph, fg_thresh=150, split_wide=False)[0]
        duplicate = extract_patch(glyph, box)
        tied_model = DigitTemplateModel({"1": [duplicate], "2": [duplicate]})
        tied = LocalShopPriceReader(model=tied_model, min_digit_score=0.70, min_margin=0.04, fg_threshold=150)
        self.assertEqual(tied.read_slot_price(glyph), (None, None))

    def test_read_shop_prices_reports_unknown_slots_confidences_and_latency(self) -> None:
        result = self.reader.read_shop_prices([_glyph(1), Image.new("L", (24, 34), 0), _glyph(5)])
        self.assertEqual(result["prices"], [1, None, 5])
        self.assertEqual(result["unknownSlots"], [1])
        self.assertEqual(len(result["confidences"]), 3)
        self.assertEqual(result["confidences"][1], None)
        self.assertEqual(result["backend"], "local-vision")
        self.assertGreaterEqual(result["latencyMs"], 0.0)


if __name__ == "__main__":
    unittest.main()
