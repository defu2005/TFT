import sys
import unittest
from pathlib import Path
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tft_local_vision.inspection_evidence import inspection_candidate


class InspectionEvidenceTest(unittest.TestCase):
    def test_unique_outline_and_panel_transition(self):
        before = Image.new("RGB", (1280, 720))
        for x in (420, 500):
            ImageDraw.Draw(before).rectangle((x, 225, x+41, 227), fill="lime")
        onset = before.copy()
        draw = ImageDraw.Draw(onset)
        draw.rectangle((431, 246, 449, 274), outline="cyan", width=3)
        panel = {"id": "olaf", "stars": None}
        self.assertEqual(inspection_candidate(before, onset, None, panel, panel)["position"], [441, 260])
        self.assertIsNone(inspection_candidate(before, onset, panel, panel, panel))
        self.assertIsNone(inspection_candidate(before, onset, None, panel, {"id": "mel", "stars": 2}))
        draw.rectangle((511, 246, 529, 274), outline="cyan", width=3)
        self.assertIsNone(inspection_candidate(before, onset, None, panel, panel))
