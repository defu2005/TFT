"""Synthetic Pillow tests for shop HUD anchor detection."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

from PIL import Image, ImageDraw

PKG_ROOT = Path(__file__).resolve().parents[1]
if str(PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(PKG_ROOT))

from tft_local_vision.hud_anchor_detector import (  # noqa: E402
    derive_hud_boxes_from_shop_anchor,
    detect_shop_band_anchor,
)


def _shop_scene(size: tuple[int, int]) -> tuple[Image.Image, tuple[float, float, float, float]]:
    width, height = size
    image = Image.new("RGB", size, (82, 112, 98))
    draw = ImageDraw.Draw(image)
    # Board texture keeps the background from looking like a flat test card.
    for y in range(int(height * 0.73), height, max(5, height // 90)):
        shade = 75 + (y % 31)
        draw.line((0, y, width, y), fill=(shade, shade + 14, shade + 5), width=1)
    canonical_width = height * 16.0 / 9.0
    band_w = int(canonical_width * 0.62)
    band_h = int(height * 0.15)
    left = (width - band_w) // 2
    top = int(height * 0.815)
    right, bottom = left + band_w, top + band_h
    draw.rectangle((left, top, right, bottom), fill=(27, 29, 35), outline=(205, 151, 65), width=max(2, height // 360))
    gap = max(3, band_w // 120)
    slot_w = (band_w - 2 * gap) // 5
    for index in range(5):
        x1 = left + gap + index * slot_w
        x2 = left + gap + (index + 1) * slot_w - gap
        draw.rectangle((x1, top + gap, x2, bottom - gap), fill=(47 + index * 3, 48, 57), outline=(105, 87, 61), width=2)
        draw.line((x1 + 5, top + 8, x2 - 5, top + 8), fill=(195, 148, 67), width=2)
    return image, (left / width, top / height, right / width, bottom / height)


class HudAnchorDetectorTests(unittest.TestCase):
    def test_blank_and_flat_images_abstain(self) -> None:
        for image in (
            Image.new("RGB", (640, 360), "black"),
            Image.new("RGB", (640, 360), "white"),
            Image.new("RGB", (640, 360), (118, 118, 118)),
        ):
            with self.subTest(color=image.getpixel((0, 0))):
                result = detect_shop_band_anchor(image)
                self.assertFalse(result["detected"])
                self.assertIsNone(result["shop_box_norm"])
                self.assertEqual(result["derived_boxes"], {})
                self.assertEqual(result["unknown_policy"], "unknown != 0")

    def test_detects_centered_shop_in_16_9_and_21_9(self) -> None:
        for size in ((1280, 720), (2560, 1080)):
            with self.subTest(size=size):
                image, actual = _shop_scene(size)
                result = detect_shop_band_anchor(image, evidence_kind="synthetic")
                self.assertTrue(result["detected"], result)
                found = result["shop_box_norm"]
                self.assertIsNotNone(found)
                # Overlap and center checks tolerate trim and thumbnail rounding.
                ix1, iy1 = max(actual[0], found[0]), max(actual[1], found[1])
                ix2, iy2 = min(actual[2], found[2]), min(actual[3], found[3])
                intersection = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
                area_a = (actual[2] - actual[0]) * (actual[3] - actual[1])
                area_b = (found[2] - found[0]) * (found[3] - found[1])
                self.assertGreater(intersection / (area_a + area_b - intersection), 0.55)
                self.assertAlmostEqual((found[0] + found[2]) / 2, 0.5, delta=0.025)
                self.assertEqual(result["evidence_kind"], "synthetic")
                self.assertIn("gold", result["derived_boxes"])
                self.assertIn("level", result["derived_boxes"])
                for index in range(5):
                    self.assertIn(f"shopSlot{index}", result["derived_boxes"])

    def test_derive_validates_and_clamps_edges(self) -> None:
        for invalid in ((0.5, 0.5, 0.4, 0.8), (-0.1, 0.2, 0.3, 0.8), (0, 0, 1, float("inf"))):
            with self.subTest(box=invalid), self.assertRaises(ValueError):
                derive_hud_boxes_from_shop_anchor(invalid)
        boxes = derive_hud_boxes_from_shop_anchor((0.0, 0.0, 0.2, 0.12))
        for box in boxes.values():
            self.assertTrue(0.0 <= box[0] < box[2] <= 1.0, box)
            self.assertTrue(0.0 <= box[1] < box[3] <= 1.0, box)

    def test_invalid_evidence_kind_raises(self) -> None:
        with self.assertRaises(ValueError):
            detect_shop_band_anchor(Image.new("RGB", (32, 32)), evidence_kind="estimated")

    def test_dark_occluded_lower_hud_abstains_even_with_bright_board(self) -> None:
        # Bright upper board + pitch-dark occluded lower HUD with minor edge glare still abstains.
        im = Image.new("RGB", (1280, 720), (160, 175, 165))
        draw = ImageDraw.Draw(im)
        draw.rectangle((0, 515, 1280, 720), fill=(4, 4, 4))
        draw.rectangle((0, 520, 40, 720), fill=(35, 35, 35))
        res = detect_shop_band_anchor(im, evidence_kind="synthetic")
        self.assertFalse(res["detected"])
        self.assertIsNone(res["shop_box_norm"])
        with self.assertRaises(ValueError):
            detect_shop_band_anchor(im, min_contrast=False)


if __name__ == "__main__":
    unittest.main()
