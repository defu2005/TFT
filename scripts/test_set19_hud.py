import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

from hud_ocr import HudReader, pixel_box
from hud_set19 import Set19HudReader, parse_fields


class Set19HudTests(unittest.TestCase):
    def test_hp_row_requires_unique_portrait_and_badge_after_moving(self):
        portrait = bytes(([20] * 4 + [240] * 4) * 8)
        badge = bytes([20] * 32 + [240] * 32)
        profile = {
            **dict.fromkeys(("stage_round", "xp", "reroll_price"), [0, 0, .25, .5]),
            "hp": [.25, 0, .5, .5],
            "hp_rank_rows": {
                "anchor_row": 1, "row_count": 2, "row_step": .5,
                "portrait": {"box": [.5, 0, .75, .5], "signature": portrait.hex()},
                "badge": {"box": [.75, 0, 1, .5], "signature": badge.hex()},
            },
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "profile.json"
            path.write_text(json.dumps(profile))
            reader = Set19HudReader(path)
            self.addCleanup(reader.close)
            image = Image.new("L", (32, 16), 40)
            image.paste(230, (10, 1, 13, 7))
            image.paste(230, (10, 9, 13, 15))

            def show_rank(row):
                image.paste(Image.frombytes("L", (8, 8), portrait), (16, row * 8))
                image.paste(Image.frombytes("L", (8, 8), badge), (24, row * 8))

            output = {"hudDetected": True, "shopSlots": [None] * 5}
            with patch.object(HudReader, "read_crops", return_value=output), \
                    patch.object(reader, "recognize", side_effect=lambda _, count, **kwargs: [("33", 99)] * count):
                show_rank(0)
                self.assertEqual(reader.read(image)["hpObservation"], {"rankRow": 1, "reason": "confirmed"})
                show_rank(1)
                duplicate = reader.read(image)
                self.assertIsNone(duplicate["hp"])
                self.assertEqual(duplicate["hpObservation"]["reason"], "ambiguous_row")
                image.paste(40, (16, 0, 32, 8))
                moved = reader.read(image)
                self.assertEqual(moved["hpObservation"], {"rankRow": 2, "reason": "confirmed"})
                self.assertEqual(moved["hp"], 33)
                image.paste(40, (8, 8, 16, 16))
                image.paste(230, (13, 9, 15, 15))
                obscured = reader.read(image)
                self.assertIsNone(obscured["hp"])
                self.assertEqual(obscured["hpObservation"], {"rankRow": 2, "reason": "digits_off_center"})
                image.paste(40, (24, 8, 32, 16))
                self.assertIsNone(reader.read(image)["hp"])
                output["hudDetected"] = False
                unobserved = reader.read(image)
                self.assertIsNone(unobserved["hp"])
                self.assertEqual(unobserved["hpObservation"]["reason"], "hud_unobserved")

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

    def test_next_configured_bench_slot_requires_its_own_visible_signature(self):
        tile = bytes(range(64))
        profile = {
            **dict.fromkeys(("hp", "stage_round", "xp", "reroll_price"), [0, 0, 1, 1]),
            "bench_empty": [
                {"box": [0, 0, .5, 1], "slot": 9, "signature": tile.hex()},
                {"box": [.5, 0, 1, 1], "slot": 4, "signature": tile[::-1].hex()},
            ],
        }
        output = {"hudDetected": True, "shopSlots": [None] * 5}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "profile.json"
            path.write_text(json.dumps(profile))
            reader = Set19HudReader(path)
            self.addCleanup(reader.close)
            image = Image.new("L", (16, 8), 30)
            with patch.object(HudReader, "read_crops", return_value=output):
                self.assertIsNone(reader.read(image)["benchFreeSlot"])
                image.paste(Image.frombytes("L", (8, 8), tile[::-1]), (8, 0))
                self.assertEqual(reader.read(image)["benchFreeSlot"], 4)
                image.paste(Image.frombytes("L", (8, 8), tile), (0, 0))
                self.assertEqual(reader.read(image)["benchFreeSlot"], 9)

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
        icon = bytes([9] * 26 + [18] * 4 + [9] * 4 + [18] * 4 + [9] * 26)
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
        # The 8x8 grayscale crops record the same icon with Kai'Sa lifted
        # across its top edge and then with the slot empty after purchase.
        lifted = bytes.fromhex(
            "09090909101d1f2009090909090909090a0a0a0e100b0a0a0a0a0c13140f0a0a"
            "0a0a0d0d100e0b0a0a0a0f0f0e120b0a0a0a0b0e0c0d0a0a090a0a0a0a0a0909"
        )
        purchased = bytes.fromhex(
            "090909090909090909090909090909090a0a0a0e100b0a0a0a0a0d1314100a0a"
            "0a0a0e0d100f0b0a0a0a0f0f0e120b0a0a0a0b0e0c0d0a0a090a0a0a0a0a0909"
        )
        root = Path(__file__).resolve().parent
        reader = Set19HudReader(root / "hud-campaign/k3soju-2947165302-set19-holdout.json")
        self.addCleanup(reader.close)
        size = (1920, 1080)
        left, top, right, bottom = pixel_box(reader.empty_boxes[2], size)
        output = {"hudDetected": True, "shopSlots": [None] * 5}
        with patch.object(HudReader, "read_crops", return_value=output):
            for label, pixels, expected in (("lifted", lifted, None), ("purchased", purchased, {"kind": "empty"})):
                with self.subTest(label=label):
                    image = Image.new("L", size)
                    tile = Image.frombytes("L", (8, 8), pixels)
                    image.paste(tile.resize((right - left, bottom - top), Image.Resampling.NEAREST), (left, top))
                    self.assertEqual(reader.read(image)["shopSlots"][2], expected)

    def test_far_lift_clears_only_its_plausible_vacancy(self):
        root = Path(__file__).resolve().parent
        reader = Set19HudReader(root / "hud-campaign/k3soju-2947165302-set19-holdout.json")
        self.addCleanup(reader.close)
        size = (1920, 1080)
        bought = Image.new("L", size, 20)
        for slot in (0, 2):
            left, top, right, bottom = pixel_box(reader.empty_boxes[slot], size)
            icon = Image.frombytes("L", (8, 8), reader.empty_signature)
            bought.paste(icon.resize((right - left, bottom - top), Image.Resampling.NEAREST), (left, top))
        lifted = bought.copy()
        # A detached title bar above and to the right of slot three leaves
        # its icon unchanged and partially overlaps the occupied slot four.
        ImageDraw.Draw(lifted).rectangle((1099, 866, 1290, 899), fill=52, outline=135, width=2)
        hidden = bought.copy()
        ImageDraw.Draw(hidden).line((1099, 899, 1290, 899), fill=135, width=2)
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
