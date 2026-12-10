"""Cap do phai doc dung khi nhan co tien to 'Lvl.' (M2).

Fixture la khung 1920x1080 trong, chi dan lai vung cap that (profile `level`).
frame353_lvl2.png: nhan 'Lvl. 2'. Tesseract doc 2; bo doc truoc khi sua doc 12,
vi chu 'l' trong 'Lvl.' bi giai ma thanh chu so 1 (mục 84 trong advisor-log.md).
control_lvl5.png: khung cap 5 da doc dung truoc khi sua; phai van doc 5 (khong hoi quy).

Level 2 thi test nay do lo: khong duoc tra ve 12.
"""
import json
import sys
import unittest
from pathlib import Path

from PIL import Image

PKG_ROOT = Path(__file__).resolve().parents[1]
if str(PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(PKG_ROOT))

from tft_local_vision.digit_reader import LocalHudVisionReader  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "level_digits"
CASES = {
    "frame353_lvl2.png": 2,
    "control_lvl5.png": 5,
}


PROFILE = PKG_ROOT.parents[1] / "packages" / "hud-ocr" / "profiles" / "set19-1080p.json"


class LevelLvlPrefixTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reader = LocalHudVisionReader()
        with open(PROFILE, encoding="utf-8") as handle:
            cls.level_roi = json.load(handle)["level"]

    def _level_crop(self, image):
        width, height = image.size
        x0, y0, x1, y1 = self.level_roi
        return image.crop((round(x0 * width), round(y0 * height), round(x1 * width), round(y1 * height)))

    def test_level_crop_matches_hud_label(self):
        for name, want in CASES.items():
            with self.subTest(fixture=name):
                image = Image.open(FIXTURES / name).convert("RGB")
                got, _ = self.reader._read_level_crop(self._level_crop(image))
                self.assertNotEqual(got, 12, f"{name}: 'l' cua 'Lvl.' bi doc thanh chu so 1")
                self.assertEqual(got, want, name)


if __name__ == "__main__":
    unittest.main()
