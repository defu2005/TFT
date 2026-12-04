import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

from hud_ocr import HudReader, pixel_box
from hud_set19 import Set19HudReader, parse_fields


EMPTY_ICON = bytes([9] * 26 + [18] * 4 + [9] * 4 + [18] * 4 + [9] * 26)


class Set19HudTests(unittest.TestCase):
    def shop_reader(self):
        size = (400, 260)
        starts = range(20, 360, 68)

        def box(left, top, right, bottom):
            return [left / size[0], top / size[1], right / size[0], bottom / size[1]]

        names = [box(x, 180, x + 68, 215) for x in starts]
        icons = [box(x + 24, 225, x + 48, 249) for x in starts]
        profile = {
            **dict.fromkeys(("hp", "stage_round", "xp", "reroll_price"), box(0, 0, 16, 16)),
            "shop": names,
            "shop_empty": {"boxes": icons, "signature": EMPTY_ICON.hex(), "lift_search": [0, 0, 1, 1]},
        }
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "profile.json"
        path.write_text(json.dumps(profile))
        reader = Set19HudReader(path)
        self.addCleanup(reader.close)
        return reader, size

    def test_bench_vacancy_requires_visible_tile_pattern(self):
        tile = bytes(range(64))
        box = [0, 0, 1, 1]
        profile = {
            **dict.fromkeys(("hp", "stage_round", "xp", "reroll_price"), box),
            "bench_empty": {"box": box, "slot": 4, "signature": tile.hex()},
        }
        output = {"hudDetected": True, "shopSlots": [None] * 5}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "profile.json"
            path.write_text(json.dumps(profile))
            reader = Set19HudReader(path)
            try:
                with patch.object(HudReader, "read_crops", return_value=output):
                    visible = Image.frombytes("L", (8, 8), tile)
                    self.assertEqual(reader.read(visible)["benchFreeSlot"], 4)
                    self.assertIsNone(reader.read(Image.new("L", (8, 8), 32))["benchFreeSlot"])
                    self.assertIsNone(reader.read(Image.frombytes("L", (8, 8), tile[::-1]))["benchFreeSlot"])
            finally:
                reader.close()

    def test_shop_text_crops_can_differ_from_detector_geometry(self):
        fields = dict.fromkeys(("hp", "stage_round", "xp", "reroll_price"), [0, 0, 1, 1])
        detector = [[slot / 5, 0, (slot + 1) / 5, 1] for slot in range(5)]
        text_boxes = [[left, 0.75, right, 1] for left, _, right, _ in detector]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "profile.json"
            path.write_text(json.dumps({**fields, "shop": detector, "shop_text": text_boxes}))
            reader = Set19HudReader(path)
            try:
                self.assertEqual(reader.hud_boxes()[2:7], text_boxes)
                self.assertEqual(reader.profile["shop"], detector)
            finally:
                reader.close()

    def test_empty_icon_is_distinct_from_unreadable_offers_and_flat_panels(self):
        icon = EMPTY_ICON
        boxes = [[slot / 5, 0, (slot + 1) / 5, 1] for slot in range(5)]
        image = Image.new("L", (40, 8), 11)
        image.paste(Image.frombytes("L", (8, 8), icon), (0, 0))
        image.paste(Image.new("L", (8, 8), 65), (16, 0))
        image.paste(Image.frombytes("L", (8, 8), icon), (24, 0))
        offer = {"id": "ekko", "cost": 3, "price": 2}
        output = {"hudDetected": True, "shop": None, "shopSlots": [None, None, None, offer, None]}
        profile = {
            **dict.fromkeys(("hp", "stage_round", "xp", "reroll_price"), boxes[0]),
            "shop_empty": {"boxes": boxes, "signature": icon.hex()},
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "profile.json"
            path.write_text(json.dumps(profile))
            reader = Set19HudReader(path)
            try:
                with patch.object(HudReader, "read_crops", return_value=output):
                    result = reader.read(image)
                    self.assertEqual(result["shopSlots"], [{"kind": "empty"}, None, None, offer, None])
                    output["hudDetected"] = False
                    self.assertEqual(reader.read(image)["shopSlots"], output["shopSlots"])
            finally:
                reader.close()

    def test_lifted_card_overlap_keeps_slot_unknown(self):
        # A small occlusion changes the icon's edge without changing its mean much.
        lifted = EMPTY_ICON[:4] + bytes([24] * 4) + EMPTY_ICON[8:]
        reader, size = self.shop_reader()
        left, top, right, bottom = pixel_box(reader.empty_boxes[2], size)
        output = {"hudDetected": True, "shopSlots": [None] * 5}
        with patch.object(HudReader, "read_crops", return_value=output):
            for label, pixels, expected in (("lifted", lifted, None), ("purchased", EMPTY_ICON, {"kind": "empty"})):
                with self.subTest(label=label):
                    image = Image.new("L", size)
                    tile = Image.frombytes("L", (8, 8), pixels)
                    image.paste(tile.resize((right - left, bottom - top), Image.Resampling.NEAREST), (left, top))
                    self.assertEqual(reader.read(image)["shopSlots"][2], expected)

    def test_far_lift_clears_only_its_plausible_vacancy(self):
        reader, size = self.shop_reader()
        bought = Image.new("L", size, 20)
        for slot in (0, 2):
            left, top, right, bottom = pixel_box(reader.empty_boxes[slot], size)
            icon = Image.frombytes("L", (8, 8), reader.empty_signature)
            bought.paste(icon.resize((right - left, bottom - top), Image.Resampling.NEAREST), (left, top))
        lifted = bought.copy()
        # A detached title bar above and to the right of slot three leaves
        # its icon unchanged and partially overlaps the occupied slot four.
        ImageDraw.Draw(lifted).rectangle((190, 80, 251, 113), fill=52, outline=135, width=2)
        hidden = bought.copy()
        ImageDraw.Draw(hidden).line((190, 113, 251, 113), fill=135, width=2)
        empty = {"kind": "empty"}
        offer = {"id": "karthus", "cost": 2, "price": 2}
        with patch.object(HudReader, "read_crops", return_value={
            "hudDetected": True, "shopSlots": [None, offer, None, offer, offer],
        }):
            self.assertEqual(reader.read(lifted)["shopSlots"], [empty, offer, None, offer, offer])
            self.assertEqual(reader.read(bought)["shopSlots"], [empty, offer, empty, offer, offer])
            self.assertEqual(reader.read(hidden)["shopSlots"], [empty, offer, empty, offer, offer])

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
