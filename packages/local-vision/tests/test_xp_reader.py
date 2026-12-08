"""Pillow-only synthetic tests for the zero-Tesseract XP reader."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw, ImageFilter

PKG_ROOT = Path(__file__).resolve().parents[1]
if str(PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(PKG_ROOT))

from tft_local_vision.digit_reader import DigitTemplateModel, extract_patch, segment_glyph_boxes  # noqa: E402
from tft_local_vision.xp_reader import LEGAL_XP_TARGETS, LocalXpReader  # noqa: E402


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


def _xp(text: str) -> Image.Image:
    # The slash is a separate, narrow diagonal component between the two numbers.
    widths = [24 if char.isdigit() else 12 for char in text]
    im = Image.new("L", (sum(widths) + 4 * (len(text) - 1), 40), 0)
    draw = ImageDraw.Draw(im)
    x = 0
    for char, width in zip(text, widths):
        if char.isdigit():
            im.paste(_glyph(int(char)), (x, 3))
        else:
            draw.line((x + 3, 29, x + width - 4, 8), fill=245, width=3)
        x += width + 4
    return im


class LocalXpReaderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.reader = LocalXpReader(
            model=_model(), min_digit_score=0.70, min_margin=0.04, fg_threshold=150
        )

    def _read_threshold_candidates(self, candidates: dict[int, tuple[int, int, float]]) -> dict:
        """Exercise selection with already-decoded, threshold-specific candidates."""
        thresholds = tuple(candidates)
        reader = LocalXpReader(
            model=_model(), fg_threshold=thresholds[0], fallback_thresholds=thresholds[1:]
        )

        def boxes_for_threshold(_gray, *, fg_thresh, **_kwargs):
            return [(fg_thresh, 0, fg_thresh + 1, 1)]

        def splits_for_threshold(_gray, boxes):
            threshold = boxes[0][0]
            return [([(threshold, 0)], [(threshold, 1)])]

        def decode_group(_gray, boxes):
            threshold, side = boxes[0]
            current, target, confidence = candidates[threshold]
            return (current if side == 0 else target), confidence

        with (
            patch("tft_local_vision.xp_reader.segment_glyph_boxes", side_effect=boxes_for_threshold),
            patch.object(reader, "_candidate_splits", side_effect=splits_for_threshold),
            patch.object(reader, "_decode_group", side_effect=decode_group),
        ):
            return reader.read_xp(Image.new("L", (80, 40), 0))

    def test_legal_xp_targets_include_34_and_58(self) -> None:
        self.assertTrue({34, 58}.issubset(LEGAL_XP_TARGETS))
        for text in ("6/34", "6/58"):
            with self.subTest(text=text):
                result = self.reader.read_xp(_xp(text))
                self.assertEqual(result["xp_text"], text)
                self.assertFalse(result["xpUnknown"])

    def test_clean_high_threshold_beats_bloomed_low_threshold(self) -> None:
        result = self._read_threshold_candidates({145: (6, 84, 78.0), 185: (6, 34, 71.0)})
        self.assertEqual(result["xp_text"], "6/34")

        # Repeated high-threshold reads should beat a high-confidence bloom that
        # survives at only one of the high thresholds.
        result = self._read_threshold_candidates(
            {
                145: (6, 84, 78.0),
                160: (6, 84, 70.0),
                172: (6, 34, 66.0),
                185: (6, 34, 65.0),
                200: (6, 34, 65.0),
            }
        )
        self.assertEqual(result["xp_text"], "6/34")

    def test_complete_leading_one_beats_clipped_single_digit(self) -> None:
        result = self._read_threshold_candidates({160: (0, 68, 76.0), 185: (10, 68, 64.0)})
        self.assertEqual(result["xp_text"], "10/68")

    def test_left_of_slash_recovery_rescues_dim_leading_one(self) -> None:
        # Build "16/36" with dim leading '1' (135) and halo around '/'+'3' that bridges below t=160.
        base = _xp("16/36")
        pix = base.load()
        for y in range(base.height):
            for x in range(base.width):
                if x < 24 and pix[x, y] > 0:
                    pix[x, y] = 135
        # Bridge slash to '3' weakly at intensity 145 so only t>=160 separates them.
        ImageDraw.Draw(base).line((56, 20, 68, 20), fill=145, width=2)
        strict_reader = LocalXpReader(
            model=_model(),
            min_digit_score=0.56,
            min_margin=0.02,
            fg_threshold=120,
            fallback_thresholds=(120, 145, 160, 185),
        )
        res = strict_reader.read_xp(base)
        self.assertEqual(res["xp_text"], "16/36")

    def test_reads_common_xp_fractions(self) -> None:
        for text in ("2/10", "4/10", "16/36", "0/2"):
            with self.subTest(text=text):
                result = self.reader.read_xp(_xp(text))
                current, target = map(int, text.split("/"))
                self.assertEqual(result["xp_text"], text)
                self.assertEqual(result["xp_current"], current)
                self.assertEqual(result["xp_target"], target)
                self.assertFalse(result["xpUnknown"])
                self.assertGreaterEqual(result["confidence"], 0.0)
                self.assertLessEqual(result["confidence"], 100.0)

    def test_normalizes_dim_gamma_shifted_xp(self) -> None:
        for text in ("13/68", "2/68"):
            with self.subTest(text=text):
                image = _xp(text).point(lambda value: 38 if value == 0 else 160)
                result = self.reader.read_xp(image)
                self.assertEqual(result["xp_text"], text)
                self.assertFalse(result["xpUnknown"])

    def test_low_contrast_dark_and_noisy_crops_abstain(self) -> None:
        uniform = Image.new("L", (120, 40), 38)
        low_contrast = _xp("2/68").point(lambda value: 38 if value == 0 else 70)
        blurred_noisy = _xp("16/36").filter(ImageFilter.GaussianBlur(radius=8)).point(
            lambda value: min(80, 28 + value // 8)
        )
        for image in (uniform, low_contrast, blurred_noisy):
            with self.subTest(image=image):
                result = self.reader.read_xp(image)
                self.assertTrue(result["xpUnknown"])
                self.assertIsNone(result["xp_text"])
        dim_slashless = _xp("24").point(lambda value: 38 if value == 0 else 160)
        res_slashless = self.reader.read_xp(dim_slashless)
        self.assertTrue(res_slashless["xpUnknown"])
        self.assertIsNone(res_slashless["xp_text"])

    def test_dark_and_occluded_images_abstain(self) -> None:
        dark = self.reader.read_xp(Image.new("RGB", (120, 40), "black"))
        occluded_image = _xp("4/10")
        ImageDraw.Draw(occluded_image).rectangle((0, 0, 120, 39), fill=0)
        occluded = self.reader.read_xp(occluded_image)
        for result in (dark, occluded):
            self.assertIsNone(result["xp_current"])
            self.assertIsNone(result["xp_target"])
            self.assertIsNone(result["confidence"])
            self.assertTrue(result["xpUnknown"])
            self.assertIsNone(result["xp_text"])

    def test_heavily_blurred_noisy_image_abstains(self) -> None:
        image = _xp("16/36").filter(ImageFilter.GaussianBlur(radius=8))
        pixels = image.load()
        for y in range(image.height):
            for x in range(image.width):
                pixels[x, y] = max(0, min(255, pixels[x, y] + ((x * 31 + y * 17) % 101) - 50))
        result = self.reader.read_xp(image)
        self.assertIsNone(result["xp_current"])
        self.assertIsNone(result["xp_target"])
        self.assertTrue(result["xpUnknown"])

    def test_rejects_bad_fraction_and_illegal_target(self) -> None:
        for text in ("12/10", "2/13"):
            with self.subTest(text=text):
                result = self.reader.read_xp(_xp(text))
                self.assertIsNone(result["xp_current"])
                self.assertIsNone(result["xp_target"])
                self.assertTrue(result["xpUnknown"])

    def test_rejects_slashless_multidigit_integer(self) -> None:
        for text in ("24", "16", "216"):
            with self.subTest(text=text):
                result = self.reader.read_xp(_xp(text))
                self.assertTrue(result["xpUnknown"])
                self.assertIsNone(result["xp_text"])

    def test_rejects_leading_zero_in_multidigit_group(self) -> None:
        result = self.reader.read_xp(_xp("04/10"))
        self.assertIsNone(result["xp_current"])
        self.assertIsNone(result["xp_target"])
        self.assertTrue(result["xpUnknown"])

    def test_custom_legal_targets_and_unrestricted_targets(self) -> None:
        strict = LocalXpReader(model=_model(), legal_targets=frozenset({10}))
        self.assertTrue(strict.read_xp(_xp("2/13"))["xpUnknown"])
        permissive = LocalXpReader(model=_model(), legal_targets=None)
        self.assertEqual(permissive.read_xp(_xp("2/13"))["xp_target"], 13)

    def test_reads_xp_from_frame_with_custom_box_and_validates_arguments(self) -> None:
        frame = Image.new("RGB", (400, 200), "black")
        crop = _xp("4/10")
        box = (0.25, 0.25, 0.75, 0.75)
        frame.paste(crop.convert("RGB").resize((200, 100)), (100, 50))
        result = self.reader.read_xp_from_frame(frame, xp_box=box, evidence_kind="synthetic")
        self.assertEqual(result["xp_text"], "4/10")
        self.assertEqual(result["evidence_kind"], "synthetic")
        self.assertEqual(result["xp_box"], box)
        with self.assertRaises(ValueError):
            self.reader.read_xp_from_frame(frame, evidence_kind="guessed")
        with self.assertRaises(ValueError):
            self.reader.read_xp_from_frame(frame, xp_box=(0.5, 0.5, 0.4, 0.8))


if __name__ == "__main__":
    unittest.main()
