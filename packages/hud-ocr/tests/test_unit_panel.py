import unittest
from unittest.mock import Mock
from PIL import Image,ImageDraw
from tft_hud_ocr.unit_panel import read_unit_panel


class PanelTests(unittest.TestCase):
    def test_no_anchor_abstains_before_ocr(self):
        reader=Mock()
        self.assertIsNone(read_unit_panel(Image.new("RGB",(1280,720)),reader))
        reader.read_line.assert_not_called()

    def test_title_disagreement_is_unknown(self):
        image=Image.new("RGB",(1920,1080))
        ImageDraw.Draw(image).rectangle((1680,378,1919,398),fill=(10,115,12))
        reader=Mock(min_confidence=60,roster={"olaf":{"id":"olaf"}})
        reader.read_line.side_effect=[("Olaf",95),("Other",95)]
        self.assertIsNone(read_unit_panel(image,reader))
        reader.read_line.side_effect=[("Olaf",95),("Olaf",95)]
        self.assertEqual(read_unit_panel(image,reader)["stars"],None)
