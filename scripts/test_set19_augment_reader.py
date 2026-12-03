import unittest

from PIL import Image

from set19_augment_reader import AugmentReader


class AugmentReaderTests(unittest.TestCase):
    def setUp(self):
        boxes = [(i / 8, 0, (i + 1) / 8, 1) for i in range(8)]

        def signatures(color):
            return [bytes(color * 64).hex()]

        self.profile = {
            "size": [64, 8], "max_error": 5, "min_margin": 2,
            "anchors": [{"box": box, "signatures": signatures([200, 200, 200])} for box in boxes[:2]],
            "slots": [{"card": {"box": boxes[2 + i * 2], "templates": {"Sword Overflow": signatures([0, 100, 200])}},
                       "reroll": {"box": boxes[3 + i * 2], "templates": {
                           "enabled": signatures([200, 100, 0]), "disabled": signatures([10, 20, 30]),
                       }}} for i in range(3)],
        }
        self.image = Image.new("RGB", (64, 8), (200, 200, 200))
        for i in range(3):
            self.patch(2 + i * 2, (0, 100, 200))
            self.patch(3 + i * 2, (200, 100, 0) if i < 2 else (10, 20, 30))

    def patch(self, region, color):
        self.image.paste(color, (8 * region, 0, 8 * (region + 1), 8))

    def test_reads_cards_and_disabled_button_as_separate_observations(self):
        offers = AugmentReader(self.profile).read(self.image, "frame-5")
        self.assertEqual(offers["evidence_ids"], ["frame-5"])
        self.assertEqual([s["identity"]["value"]["display_name"] for s in offers["value"]], ["Sword Overflow"] * 3)
        self.assertEqual([s["reroll_available"]["value"] for s in offers["value"]], [True, True, False])

    def test_unknown_button_does_not_turn_into_disabled(self):
        self.patch(3, (130, 130, 130))
        offers = AugmentReader(self.profile).read(self.image, "frame-5")["value"]
        self.assertEqual(offers[0]["reroll_available"]["status"], "untested")
        self.assertIsNone(offers[0]["reroll_available"]["value"])

    def test_unconfirmed_panel_or_resolution_has_no_slot_values(self):
        reader = AugmentReader(self.profile)
        self.patch(1, (0, 0, 0))
        self.assertIsNone(reader.read(self.image, "frame-5")["value"])
        self.assertIsNone(reader.read(Image.new("RGB", (32, 8)), "frame-6")["value"])
