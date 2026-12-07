"""Pillow-only synthetic tests for the zero-Tesseract HP/stage reader."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

from PIL import Image, ImageDraw

PKG_ROOT = Path(__file__).resolve().parents[1]
if str(PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(PKG_ROOT))

from tft_local_vision.digit_reader import DigitTemplateModel, extract_patch, segment_glyph_boxes  # noqa: E402
from tft_local_vision.hp_stage_reader import LocalHpStageReader  # noqa: E402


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
        5: "af gcd".replace(" ", ""), 6: "afedcg", 7: "abc",
        8: "abcdefg", 9: "abfgcd",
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


def _text(*items: int | str) -> Image.Image:
    # Items are glyphs with a small black gap; '-' is a bright horizontal separator.
    widths = [24 if isinstance(item, int) else 10 for item in items]
    im = Image.new("L", (sum(widths) + (len(items) - 1) * 4, 40), 0)
    x = 0
    for item, width in zip(items, widths):
        if isinstance(item, int):
            im.paste(_glyph(item), (x, 3))
        else:
            ImageDraw.Draw(im).rectangle((x + 1, 17, x + width - 2, 22), fill=245)
        x += width + 4
    return im


class LocalHpStageReaderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.reader = LocalHpStageReader(model=_model(), min_digit_score=0.70, min_margin=0.04, fg_threshold=150)

    def test_hp_reads_one_to_three_digits_and_rejects_out_of_range(self) -> None:
        self.assertEqual(self.reader.read_hp(_text(1)), (1, 100.0))
        value, confidence = self.reader.read_hp(_text(1, 0, 0))
        self.assertEqual(value, 100)
        self.assertIsNotNone(confidence)
        self.assertEqual(self.reader.read_hp(_text(0)), (None, None))
        self.assertEqual(self.reader.read_hp(_text(1, 0, 1)), (None, None))
        self.assertEqual(self.reader.read_hp(Image.new("RGB", (100, 40), "black")), (None, None))

    def test_stage_requires_separator_and_valid_stage_round(self) -> None:
        stage, confidence = self.reader.read_stage(_text(4, "-", 2))
        self.assertEqual(stage, "4-2")
        self.assertIsNotNone(confidence)
        self.assertEqual(self.reader.read_stage(_text(4, 2)), (None, None))
        self.assertEqual(self.reader.read_stage(_text(1, "-", 2, 3)), (None, None))
        self.assertEqual(self.reader.read_stage(_text(9, "-", 2)), (None, None))
        self.assertEqual(self.reader.read_stage(_text(4, "-", 8)), (None, None))
        self.assertEqual(self.reader.read_stage(Image.new("L", (100, 40), 0)), (None, None))

        # A '+' separator with identical bounding box must not be treated as '-'
        plus_im = _text(4, "-", 2)
        draw = ImageDraw.Draw(plus_im)
        # Clear '-' box at x in [29..36] and draw a thin cross '+' inside it
        draw.rectangle((28, 12, 38, 28), fill=0)
        draw.rectangle((29, 19, 37, 20), fill=245)
        draw.rectangle((32, 16, 34, 23), fill=245)
        self.assertEqual(self.reader.read_stage(plus_im), (None, None))

    def test_aggregate_read_reports_unknowns_confidence_and_backend(self) -> None:
        result = self.reader.read(_text(5, "-", 3))
        self.assertEqual(result["stage"], "5-3")
        # A stage separator must make read_hp abstain cleanly rather than coagulating into 53.
        self.assertIsNone(result["hp"])
        self.assertTrue(result["hpUnknown"])
        self.assertFalse(result["stageUnknown"])
        self.assertEqual(result["backend"], "local-vision")
        self.assertEqual(set(result["confidences"]), {"hp", "stage"})
        self.assertGreaterEqual(result["latencyMs"], 0.0)

        hp_only = self.reader.read(_text(5, 3))
        self.assertEqual(hp_only["hp"], 53)
        self.assertFalse(hp_only["hpUnknown"])
        self.assertIsNone(hp_only["stage"])
        self.assertTrue(hp_only["stageUnknown"])


if __name__ == "__main__":
    unittest.main()
