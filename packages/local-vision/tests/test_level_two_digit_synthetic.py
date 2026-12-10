"""Cap 10-12 (hai chu so) doc dung khi khe giua hai chu so <= 8 px (M2, mục 91).

Anh tong hop: tien to 'Lvl. ' cat tu fixture cap 2 that; glyph chu so la mat na nhi phan (nguong 120)
cua chu so trong fixture vang that, dan o dung toa do y cua chu so cap (y=5 o 1080p). Glyph vang la
proxy font; khe that cua cap chua do. Khe 0-8 px phai doc dung 10/11/12.
Khe >= 9 px la gioi han da biet cua nguong 0.45 * chieu cao glyph (18 px): test khong khang dinh
khe lon hon, chi ghi nhan gioi han.
"""
import json
import sys
import unittest
from pathlib import Path

from PIL import Image, ImageOps

PKG_ROOT = Path(__file__).resolve().parents[1]
if str(PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(PKG_ROOT))

from tft_local_vision.digit_reader import LocalHudVisionReader, segment_glyph_boxes  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures"
PROFILE = PKG_ROOT.parents[1] / "packages" / "hud-ocr" / "profiles" / "set19-1080p.json"


def _roi(img, box):
    width, height = img.size
    x0, y0, x1, y1 = box
    return img.crop((round(x0 * width), round(y0 * height), round(x1 * width), round(y1 * height)))


def _glyphs(crop):
    gray = ImageOps.grayscale(crop)
    return gray, segment_glyph_boxes(gray, fg_thresh=120, min_height_ratio=0.32)


def _ink(gray, box):
    return gray.crop(box).point(lambda p: 255 if p > 120 else 0)


class TwoDigitSyntheticTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reader = LocalHudVisionReader()
        with open(PROFILE, encoding="utf-8") as handle:
            prof = json.load(handle)
        lvl = Image.open(FIX / "level_digits" / "frame353_lvl2.png").convert("RGB")
        cls.level_crop = _roi(lvl, prof["level"])
        lg, lb = _glyphs(cls.level_crop)
        cls.bg = lg.getpixel((1, 1))
        cls.x2 = lb[-1][0]
        cls.h = lg.height
        cls.prefix = cls.level_crop.crop((0, 0, cls.x2, cls.h))
        cls.two = _ink(lg, lb[-1])
        cls.top = lb[-1][1]
        g11, b11 = _glyphs(_roi(Image.open(FIX / "gold_digits" / "frame1102_gold11.png").convert("RGB"), prof["gold"]))
        g100, b100 = _glyphs(_roi(Image.open(FIX / "gold_digits" / "frame2636_gold100.png").convert("RGB"), prof["gold"]))
        cls.one = _ink(g11, b11[0])
        cls.zero = _ink(g100, b100[1])

    def _compose(self, d1, d2, gap):
        w1 = d1.width
        width = self.x2 + w1 + gap + d2.width + 4
        canvas = Image.new("RGB", (width, self.h), (self.bg, self.bg, self.bg))
        canvas.paste(self.prefix, (0, 0))
        for mask, x in ((d1, self.x2), (d2, self.x2 + w1 + gap)):
            ink = Image.merge("RGB", (mask, mask, mask))
            canvas.paste(ink, (x, self.top), mask)
        return canvas

    def test_two_digit_levels_read_exactly_when_gap_is_at_most_8px(self):
        cases = {"10": (self.one, self.zero), "11": (self.one, self.one), "12": (self.one, self.two)}
        for label, (d1, d2) in cases.items():
            for gap in range(0, 9):
                with self.subTest(level=label, gap=gap):
                    val, _ = self.reader._read_level_crop(self._compose(d1, d2, gap))
                    self.assertEqual(val, int(label))

    def test_real_level_two_still_reads_two(self):
        val, _ = self.reader._read_level_crop(self.level_crop)
        self.assertEqual(val, 2)


if __name__ == "__main__":
    unittest.main()
