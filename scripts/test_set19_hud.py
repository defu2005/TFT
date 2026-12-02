import unittest

from hud_ocr import HudReader
from hud_set19 import parse_fields


class Set19HudTests(unittest.TestCase):
    def test_reads_free_roll_and_rejects_conflicting_or_obscured_fields(self):
        self.assertEqual(parse_fields([
            [("33", 94), ("33", 92)],
            [("4-1", 91), ("4-1", 92)],
            [("2/68", 95), ("2/68", 96)],
            [("0", 96), ("0", 92)],
        ]), {"hp": 33, "stage": 4, "round": 1, "xp": {"current": 2, "needed": 68}, "rerollPrice": 0})
        self.assertEqual(parse_fields([
            [("8", 98), ("82", 95)],
            [("4-1", 90), ("", 0)],
            [("68/68", 93), ("68/68", 96)],
            [("", 0), ("", 0)],
        ]), {"hp": None, "stage": None, "round": None, "xp": None, "rerollPrice": None})

    def test_reads_patch_tier_and_leaves_duplicate_names_unknown(self):
        with self.subTest("Set 19 catalog"):
            reader = HudReader(set_number=19)
            try:
                rows = [("49", 95), ("Lvl. 8", 96), ("Draven", 99), ("Akali", 99),
                        ("Sona", 99), ("", 0), ("Ekko", 99)]
                slots = reader.parse(rows)["shopSlots"]
                self.assertEqual([(s["id"], s["cost"]) if s else None for s in slots],
                                 [("draven", 3), None, ("sona", 5), None, ("ekko", 3)])
            finally:
                reader.close()
