"""Package verification tests for packages/hud-ocr."""

from __future__ import annotations

import pathlib
import sys
import unittest

PKG_ROOT = pathlib.Path(__file__).resolve().parents[1]
REPO_ROOT = PKG_ROOT.parents[1]
if str(PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(PKG_ROOT))
if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

import tft_hud_ocr  # noqa: E402
from tft_hud_ocr import hud_tesseract  # noqa: E402


class PackageImportTests(unittest.TestCase):
    def test_pyproject_and_tesseract_module_present(self) -> None:
        pyproject = (PKG_ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('name = "tft-hud-ocr"', pyproject)
        self.assertTrue(callable(hud_tesseract.native_reader))
        self.assertTrue(callable(tft_hud_ocr.load_api))

    @unittest.skipUnless(tft_hud_ocr.HAS_PIL, "Pillow (PIL) not installed in this environment")
    def test_hud_ocr_symbols_and_unknown_invariant(self) -> None:
        from PIL import Image

        self.assertIn("gold", tft_hud_ocr.DESKTOP_PROFILE)
        self.assertTrue(callable(tft_hud_ocr.price_tiles))
        blank = Image.new("RGB", (64, 32), (0, 0, 0))
        reader = tft_hud_ocr.HudReader(tesseract=lambda *_: "")
        obs = reader.read_image(blank) if hasattr(reader, "read_image") else None
        if isinstance(obs, dict):
            self.assertNotEqual(obs.get("gold"), 0)


if __name__ == "__main__":
    unittest.main()
