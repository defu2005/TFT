"""Pillow-only stress coverage for IconIndex on synthetic icons."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from PIL import Image, ImageDraw, ImageEnhance

PKG_ROOT = Path(__file__).resolve().parents[1]
if str(PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(PKG_ROOT))
SCRIPTS_DIR = PKG_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from benchmark_icon_matcher import _synthetic_icon
from tft_local_vision.icon_matcher import IconIndex


class IconStressTests(unittest.TestCase):
    def test_sixty_templates_match_clean_crop_and_brightness_queries(self) -> None:
        index = IconIndex()
        templates = {f"icon_{i:02d}": _synthetic_icon(i + 101) for i in range(60)}
        for label, image in templates.items():
            index.add(label, image)
        self.assertEqual(len(index), 60)

        for i, (label, template) in enumerate(templates.items()):
            crop = template.crop((1, 1, 63, 63)).resize((64, 64), Image.Resampling.BILINEAR)
            bright = ImageEnhance.Brightness(template).enhance(1.04)
            for query in (template.copy(), crop, bright):
                with self.subTest(label=label, query_size=query.size):
                    self.assertEqual(index.match(query)[0], label)

    def test_occluded_and_blank_queries_abstain_without_coercion(self) -> None:
        index = IconIndex()
        for i in range(60):
            index.add(f"icon_{i:02d}", _synthetic_icon(i + 201))
        negatives = [Image.new("RGB", (64, 64), (18, 18, 18))]
        for i in range(12):
            query = _synthetic_icon(i + 201)
            ImageDraw.Draw(query).rectangle((0, 0, 63, 49), fill=(0, 0, 0))
            negatives.append(query)

        coercions = 0
        for query in negatives:
            match = index.match(query)
            if match != (None, None):
                coercions += 1
            self.assertEqual(match, (None, None))
        self.assertEqual(coercions, 0)

    def test_near_duplicate_templates_abstain_on_small_margin(self) -> None:
        index = IconIndex()
        base = _synthetic_icon(991)
        variant = base.copy()
        ImageDraw.Draw(variant).point((31, 31), fill=(255, 0, 255))
        index.add("near_a", base)
        index.add("near_b", variant)
        self.assertEqual(index.match(base, min_score=0.5, min_margin=0.04), (None, None))


if __name__ == "__main__":
    unittest.main()
