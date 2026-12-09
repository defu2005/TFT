from pathlib import Path
import sys
import unittest
from PIL import Image, ImageDraw

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tft_local_vision.bench_bars import BenchLayout, visible_bench_slots


class BenchBarTests(unittest.TestCase):
    def test_supported_slots_and_one_row_noise(self):
        im = Image.new("RGB",(1000,500))
        draw = ImageDraw.Draw(im)
        for x,y in [(200,325),(400,331)]:
            draw.rectangle((x-19,y,x+19,y+2), fill=(12,205,38))
        draw.line((280,320,319,320),fill=(12,205,38))
        layout = BenchLayout(.1,.1,.63,.72)
        self.assertEqual(visible_bench_slots(im,layout), [1,3])
        self.assertEqual(visible_bench_slots(Image.new("RGB",im.size),layout), [])
