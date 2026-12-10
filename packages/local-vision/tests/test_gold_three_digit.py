"""Vang ba chu so (>= 100) phai doc dung hoac tra None, khong bao gio tra so sai (M2).

Fixture la khung 1920x1080 trong, chi dan lai vung vang va vung cap that cua frame
(co le 14 px), doc qua profile that. Nhan la gia tri HUD ghi cho khung do trong
frame_index.json; ca 5 fixture da duoc xac nhan bang mat tren crop (5, 11, 113, 116, 100).
"""
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

PKG_ROOT = Path(__file__).resolve().parents[1]
if str(PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(PKG_ROOT))

from tft_local_vision import digit_reader  # noqa: E402
from tft_local_vision.digit_reader import LocalHudVisionReader  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "gold_digits"
NAME = re.compile(r"frame\d+_gold(\d+)\.png$")


def _cases():
    out = []
    for path in sorted(FIXTURES.glob("frame*_gold*.png")):
        match = NAME.search(path.name)
        if match:
            out.append((path, int(match.group(1))))
    return out


class GoldDigitsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reader = LocalHudVisionReader()
        cls.cases = _cases()

    def test_fixtures_present(self):
        self.assertGreaterEqual(len(self.cases), 5)

    def test_gold_is_never_a_wrong_number(self):
        for path, truth in self.cases:
            with self.subTest(fixture=path.name):
                with Image.open(path) as im:
                    gold = self.reader.read(im.convert("RGB")).get("gold")
                self.assertIn(gold, (None, truth))

    def test_three_digit_gold_is_read_exactly(self):
        three = [(p, t) for p, t in self.cases if t >= 100]
        self.assertGreaterEqual(len(three), 3)
        for path, truth in three:
            with self.subTest(fixture=path.name):
                with Image.open(path) as im:
                    gold = self.reader.read(im.convert("RGB")).get("gold")
                self.assertEqual(gold, truth)

    def test_cut_crop_never_returns_a_wrong_number(self):
        # Khi bo lo trai (pad 0), nhanh cat 18% khong duoc bien "mat chu so" thanh so sai.
        with mock.patch.object(digit_reader, "GOLD_LEFT_PAD_PX", 0):
            reader = LocalHudVisionReader()
            for path, truth in self.cases:
                with self.subTest(fixture=path.name):
                    with Image.open(path) as im:
                        gold = reader.read(im.convert("RGB")).get("gold")
                    self.assertIn(gold, (None, truth))

    def test_one_and_two_digit_gold_still_read_exactly(self):
        small = [(p, t) for p, t in self.cases if t < 100]
        self.assertGreaterEqual(len(small), 2)
        for path, truth in small:
            with self.subTest(fixture=path.name):
                with Image.open(path) as im:
                    gold = self.reader.read(im.convert("RGB")).get("gold")
                self.assertEqual(gold, truth)


if __name__ == "__main__":
    unittest.main()
