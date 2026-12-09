from pathlib import Path
import sys
import unittest

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tft_local_vision.inspection_layout import refreshed_target, robin_inspection_layout


class InspectionTests(unittest.TestCase):
    def test_short_green_streak_and_stale_position(self):
        frame = Image.new("RGB", (1280, 720))
        draw = ImageDraw.Draw(frame)
        draw.rectangle((502, 221, 543, 223), fill="lime")
        draw.line((342, 222, 383, 222), fill="lime")
        layout = robin_inspection_layout(frame)
        key, = layout["targets"]
        self.assertEqual(layout["targets"][key], [523, 256])
        self.assertEqual(refreshed_target(layout, layout, key), key)
        for targets in ({"hex:new": [560, 256]},
                        {"hex:new": [524, 256], "hex:other": [520, 256]},
                        {"bench:1": [523, 256]}):
            self.assertIsNone(refreshed_target(layout, dict(layout, targets=targets), key))
