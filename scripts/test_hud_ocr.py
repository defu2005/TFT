"""OCR regression tests. Set TFT_SET18_ART_ZIP to the asset archive in docs/hud-reader.md."""

from io import BytesIO
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from PIL import Image, ImageDraw, ImageFont, ImageOps

from hud_ocr import DESKTOP_PROFILE, HudReader, price_tiles


class HudParsingTests(unittest.TestCase):
    def test_does_not_invent_data_for_missing_or_uncertain_fields(self):
        reader = HudReader()
        rows = [("0", 95), ("Lvl. 10", 96), ("Ornn", 99), ("Karma", 15),
                ("Other season", 99), ("", 0), ("Varus", 90)]
        result = reader.parse(rows)
        self.assertTrue(result["hudDetected"])
        self.assertEqual((result["gold"], result["level"]), (0, 10))
        self.assertIsNone(result["shop"])
        self.assertEqual([s["id"] if s else None for s in result["shopSlots"]],
                         ["DA_18_Ornn", None, None, None, "DA_18_Varus"])
        rows[1] = ("Buy XP 4", 99)
        partial = reader.parse(rows)
        self.assertTrue(partial["hudDetected"])
        self.assertEqual(partial["gold"], 0)
        self.assertIsNone(partial["level"])
        self.assertEqual(partial["shopSlots"], result["shopSlots"])
        rows[-1] = ("", 0)
        result = reader.parse(rows)
        self.assertFalse(result["hudDetected"])
        self.assertIsNone(result["gold"])
        self.assertEqual(result["shopSlots"], [None] * 5)

    def test_agreement_recovers_level_and_conflicting_digits_stay_unknown(self):
        reader = HudReader()
        rows = [("4", 90), ("Lvl. 7", 34), ("Karma", 80), ("Varus", 85),
                ("Revenge", 96), ("", 0), ("", 0), ("Lvl.7", 31)]
        result = reader.parse(rows)
        self.assertEqual(result["level"], 7)
        self.assertEqual(result["gold"], 4)
        self.assertIsNone(result["shopSlots"][2])
        rows[-1] = ("Lvl. 1", 88)
        result = reader.parse(rows)
        self.assertIsNone(result["level"])
        self.assertEqual(result["gold"], 4)
        rows[0] = ("", 0)
        rows[-1] = ("Lvl.7", 85)
        result = reader.parse(rows)
        self.assertTrue(result["hudDetected"])
        self.assertEqual(result["level"], 7)
        self.assertIsNone(result["gold"])

    def test_retry_requires_consistent_level_evidence(self):
        reader = HudReader()
        primary = [("Lvl. 5", 1), ("Lvi. 5", 48)]
        self.assertEqual(reader.recover_level(primary, [("Lvl. 5", 31)]), 5)
        self.assertIsNone(reader.recover_level(primary, [("Lvl. 6", 91)]))
        self.assertIsNone(reader.read_gold(("S2", 98), 60))
        self.assertEqual(reader.read_gold(("0", 93), 82), 0)

    def test_gold_retry_confirms_a_low_confidence_number(self):
        reader = HudReader()
        self.addCleanup(reader.close)
        region = Image.new("L", (23, 24))
        weak = ("17", 57)
        with patch.object(reader, "recognize", return_value=[("17", 40), ("17", 96), ("17", 94)]):
            self.assertEqual(reader.retry_gold(region, weak), 17)
        with patch.object(reader, "recognize", return_value=[("17", 40), ("17", 96), ("7", 96)]):
            self.assertIsNone(reader.retry_gold(region, weak))
        with patch.object(reader, "recognize", return_value=[("17", 95), ("7", 90), ("7", 90)]):
            self.assertEqual(reader.retry_gold(region, weak), 17)
        with patch.object(reader, "read_line", return_value=("", 0)), patch.object(
                reader, "recognize", return_value=[("", 0), ("1", 96), ("1", 94)]):
            self.assertIsNone(reader.retry_gold(region, ("J", 44)))
            self.assertEqual(reader.retry_gold(region, ("J", 44), corroborated=True), 1)

    def test_gold_retry_uses_level_recovered_during_the_same_frame(self):
        reader = HudReader()
        self.addCleanup(reader.close)
        image = Image.new("RGB", (1280, 720), "#14212b")
        rows = [("S", 26), ("Lvl. 8", 40), ("Karma", 95), ("Varus", 94),
                ("Ornn", 96), ("", 0), ("", 0), ("Lvl. 8", 0)]
        level_readings = [("Lvl. 8", 78)] * 3
        with patch.object(reader, "recognize", side_effect=[rows, level_readings]), \
                patch.object(reader, "retry_gold", side_effect=[None, 5]) as retry:
            result = reader.read(image)
        self.assertEqual((result["gold"], result["level"]), (5, 8))
        self.assertFalse(retry.call_args_list[0].args[2])
        self.assertTrue(retry.call_args_list[1].kwargs["corroborated"])

    def test_price_uses_digit_width_and_resolves_conflicting_masks(self):
        reader = HudReader()
        self.assertEqual(reader.accept_price([("3", 96), ("3", 95), ("4", 83)], False, 75), 3)
        self.assertIsNone(reader.accept_price([("3", 96), ("4", 83)], False, 75))
        self.assertIsNone(reader.accept_price([("5", 97)], True, 75))
        self.assertEqual(reader.accept_price([("15", 95)], True, 75), 15)
        self.assertEqual(reader.accept_price([("0", 95)], False, 75), 0)

    def test_cropped_gold_retry_needs_hud_and_agreeing_digits(self):
        reader = HudReader()
        self.addCleanup(reader.close)
        region = Image.new("RGB", (23, 24))
        ImageDraw.Draw(region).rectangle((9, 3, 14, 16), fill="white")
        primary = ("$1", 68)
        failed_full_crop = [("", 0), ("51", 41), ("1", 45)]
        with patch.object(reader, "recognize", side_effect=[failed_full_crop, [("51", 94), ("51", 93)]]):
            self.assertEqual(reader.retry_gold(region, primary, corroborated=True), 51)
        with patch.object(reader, "recognize", side_effect=[failed_full_crop, [("51", 94), ("31", 93)]]):
            self.assertIsNone(reader.retry_gold(region, primary, corroborated=True))
        with patch.object(reader, "recognize", return_value=[("", 0)]) as recognize:
            self.assertIsNone(reader.retry_gold(region, primary))
            self.assertEqual(recognize.call_count, 1)

    def test_price_retry_requires_two_confident_votes(self):
        reader = HudReader()
        self.addCleanup(reader.close)
        self.assertIsNone(reader.accept_price([("3", 97), ("3", 75)], False, 85, minimum_votes=2))
        self.assertIsNone(reader.accept_price([("3", 97), ("4", 95)], False, 85, minimum_votes=2))
        self.assertEqual(reader.accept_price([("3", 97), ("3", 95)], False, 85, minimum_votes=2), 3)

    def test_price_rejects_a_glyph_cut_off_by_the_crop(self):
        reader = HudReader()
        self.addCleanup(reader.close)
        price = Image.new("RGB", (21, 12), "#14212b")
        ImageDraw.Draw(price).rectangle((14, 2, 17, 9), fill="white")
        clipped = price.crop((0, 0, 21, 9))
        with patch.object(reader, "cached_prices",
                          side_effect=lambda groups, retry=False: [3 if tiles else None for tiles, _ in groups]):
            self.assertEqual(reader.read_prices([price, clipped]), [3, None])

    def test_shop_option_requires_matching_title_and_retries_its_own_price(self):
        reader = HudReader()
        self.addCleanup(reader.close)
        image = Image.new("RGB", (200, 40), "#14212b")
        ImageDraw.Draw(image).rectangle((5, 7, 35, 21), fill="white")
        boxes = [None, None, (0, 0, 152, 30), None, None, None, None, (153, 8, 183, 23)]
        rows = [("6", 97), ("Lvl. 5", 95), ("Phantom Armor", 96)]
        slots = [None] * 5
        prices = [None] * 5
        with patch.object(reader, "recognize", return_value=[("Phantom Armor", 95), ("Fertilize", 95)]):
            self.assertEqual(reader.read_shop_options(image, boxes, rows, slots, prices), {})
        with patch.object(reader, "recognize", return_value=[("Phantom Armor.", 42), ("Phantom Armor", 95)]), \
                patch.object(reader, "read_prices", return_value=[2]) as read_prices:
            self.assertEqual(reader.read_shop_options(image, boxes, rows, slots, prices),
                             {1: {"id": "phantom_armor", "name": "Phantom Armor", "price": 2}})
        self.assertEqual(read_prices.call_args.args[0][0].size, (30, 17))
        self.assertIsNone(slots[0])

    def test_native_price_reads_only_unresolved_masks_after_the_first_batch(self):
        reader = HudReader()
        self.addCleanup(reader.close)
        masks = [Image.new("L", (10, 10), color) for color in range(6)]
        groups = [(masks[:3], False), (masks[3:], False)]
        first_batch = [("3", 95), ("3", 95), ("4", 95), ("5", 95)]
        with patch.object(reader, "native", object()), patch.object(
                reader, "recognize", side_effect=[first_batch, [("5", 95)]]) as recognize:
            self.assertEqual(reader.cached_prices(groups), [3, 5])
            self.assertEqual(reader.cached_prices(groups), [3, 5])
        self.assertEqual([call.args[1] for call in recognize.call_args_list], [4, 1])

    def test_title_retry_confirms_the_name_with_a_highlight_or_cursor(self):
        reader = HudReader()
        self.addCleanup(reader.close)
        cases = [("Xayah _", "Xayah", "xayah", (145, 28, 151, 29)),
                 ("Kog'Maw S", "Kog'Maw", "kogmaw", (130, 0, 147, 23))]
        for text, title, name, artifact in cases:
            with self.subTest(text=text):
                tile = Image.new("RGB", (152, 30), "#202b32")
                draw = ImageDraw.Draw(tile)
                draw.rectangle((15, 5, 25, 21), fill="white")
                draw.rectangle(artifact, fill="white")
                slots = [None] * 5
                rows = [("6", 97), ("Lvl. 5", 95), (text, 0)]
                boxes = [None, None, (0, 0, *tile.size)]
                prices = [1, None, None, None, None]
                with patch.object(reader, "recognize", return_value=[("Yorick", 97), ("Yorick", 95)]):
                    reader.retry_visible_shop(tile, boxes, rows, slots, prices)
                self.assertIsNone(slots[0])
                with patch.object(reader, "recognize", return_value=[(title, 97), (title, 95)]):
                    reader.retry_visible_shop(tile, boxes, rows, slots, prices)
                self.assertEqual(slots[0], reader.roster[name])

    def test_uncertain_title_needs_three_matching_names_at_lower_confidence(self):
        reader = HudReader()
        self.addCleanup(reader.close)
        tile = Image.new("RGB", (152, 30), "#202b32")
        ImageDraw.Draw(tile).rectangle((15, 5, 25, 21), fill="white")
        boxes = [None, None, (0, 0, *tile.size)]
        slots = [None] * 5
        prices = [3, None, None, None, None]
        rows = [("2", 97), ("Lvl. 8", 95), ("Kha‘Zix", 35)]
        with patch.object(reader, "recognize", return_value=[("Yorick", 84), ("Yorick", 86)]):
            reader.retry_visible_shop(tile, boxes, rows, slots, prices)
        self.assertIsNone(slots[0])
        lower = [("Kha'Zix", 78), ("Kha'Zix", 75)]
        confirmed = [("Kha'Zix", 84), ("Kha'Zix", 86)]
        with patch.object(reader, "recognize", side_effect=[lower, confirmed]):
            reader.retry_visible_shop(tile, boxes, rows, slots, prices)
        self.assertEqual(slots[0], reader.roster["khazix"])

    def test_pale_coin_is_shorter_than_a_leading_price_digit(self):
        price = Image.new("RGB", (21, 10), "#14212b")
        draw = ImageDraw.Draw(price)
        draw.rectangle((15, 1, 17, 8), fill="white")
        draw.ellipse((3, 3, 8, 5), fill="#bcb8ae")
        tiles, wide = price_tiles(price)
        self.assertTrue(tiles)
        self.assertFalse(wide)

        draw.rectangle((8, 1, 9, 8), fill="white")
        tiles, wide = price_tiles(price)
        self.assertTrue(tiles)
        self.assertTrue(wide)


def _load_hud_reader_module():
    spec = importlib.util.spec_from_file_location("hud_reader_cli", Path(__file__).resolve().parent / "hud-reader.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class HudReaderCacheTests(unittest.TestCase):
    def test_build_reader_caches_unchanged_frames_and_respects_no_roi_cache(self):
        hud_reader_cli = _load_hud_reader_module()
        cached_reader = hud_reader_cli.build_reader(None, "eng", "tesseract", use_roi_cache=True)
        self.addCleanup(cached_reader.close)

        calls = 0

        def fake_read_crops(_im, _boxes):
            nonlocal calls
            calls += 1
            return {
                "hudDetected": True,
                "gold": 10 + calls,
                "level": 5,
                "shop": None,
                "shopSlots": [None] * 5,
            }

        frame = Image.new("RGB", (1280, 720), "#101c2b")
        boxes = [
            tuple(round(c * d) for c, d in zip(box, frame.size * 2))
            for box in cached_reader.hud_boxes()
        ]
        with patch.object(cached_reader.reader, "read_crops", side_effect=fake_read_crops):
            # (a) Pixel-identical consecutive frames trigger 0 redundant OCR calls across read() and read_crops().
            first = cached_reader.read(frame)
            second = cached_reader.read(frame.copy())
            third = cached_reader.read_crops(frame, boxes)
            self.assertEqual(calls, 1)
            self.assertEqual((first["gold"], second["gold"], third["gold"]), (11, 11, 11))
            self.assertEqual(cached_reader.stats()["hits"], 2)

            # (b) Single-ROI pixel change invalidates cache, triggers 1 re-read, and tracks partial_unchanged_rois.
            changed = frame.copy()
            gold_x1, gold_y1 = boxes[0][0], boxes[0][1]
            changed.putpixel((gold_x1 + 1, gold_y1 + 1), (255, 215, 0))
            updated = cached_reader.read(changed)
            self.assertEqual(calls, 2)
            self.assertEqual(updated["gold"], 12)
            self.assertEqual(cached_reader.stats()["partial_unchanged_rois"], len(boxes) + 4)

        # (c) Transient OCR errors and raised OSErrors must never be cached.
        err_calls = 0

        def failing_then_ok(_im, _boxes):
            nonlocal err_calls
            err_calls += 1
            if err_calls == 1:
                raise OSError("temporary ocr failure")
            if err_calls == 2:
                return {"hudDetected": True, "gold": None, "level": 5, "priceOcrError": "timeout"}
            return {"hudDetected": True, "gold": 25, "level": 5, "shop": None, "shopSlots": [None] * 5}

        cached_reader.reset()
        with patch.object(cached_reader.reader, "read_crops", side_effect=failing_then_ok):
            with self.assertRaises(OSError):
                cached_reader.read(frame)
            err_res = cached_reader.read(frame)
            self.assertIn("priceOcrError", err_res)
            ok_res = cached_reader.read(frame)
            self.assertEqual(ok_res["gold"], 25)
            self.assertEqual(err_calls, 3)

        # (d) --no-roi-cache disables wrapping cleanly.
        uncached_reader = hud_reader_cli.build_reader(None, "eng", "tesseract", use_roi_cache=False)
        self.addCleanup(uncached_reader.close)
        self.assertIsInstance(uncached_reader, HudReader)
        raw_calls = 0

        def fake_raw(_im, _boxes):
            nonlocal raw_calls
            raw_calls += 1
            return {"hudDetected": True, "gold": raw_calls, "level": 4, "shop": None, "shopSlots": [None] * 5}

        with patch.object(uncached_reader, "read_crops", side_effect=fake_raw):
            self.assertEqual(uncached_reader.read(frame)["gold"], 1)
            self.assertEqual(uncached_reader.read(frame)["gold"], 2)
        self.assertEqual(raw_calls, 2)

    def test_cli_no_roi_cache_flag_wires_into_build_reader(self):
        hud_reader_cli = _load_hud_reader_module()
        with tempfile.TemporaryDirectory() as directory:
            img_path = Path(directory) / "frame.png"
            Image.new("RGB", (64, 64), "#101c2b").save(img_path)
            fake_reader = HudReader()
            self.addCleanup(fake_reader.close)
            with patch.object(shutil, "which", return_value="tesseract"), \
                    patch.object(hud_reader_cli, "build_reader", return_value=fake_reader) as mock_build, \
                    patch.object(hud_reader_cli, "sample", return_value={"hudDetected": False, "gold": None, "level": None, "shop": None, "shopSlots": [None] * 5}), \
                    patch.object(sys, "argv", ["hud-reader.py", "--image", str(img_path), "--once", "--no-roi-cache"]):
                hud_reader_cli.main()
            self.assertFalse(mock_build.call_args.kwargs["use_roi_cache"])

    def test_all_unknown_early_return_preserves_price_ocr_error_and_bypasses_cache(self):
        hud_reader_cli = _load_hud_reader_module()
        cached_reader = hud_reader_cli.build_reader(None, "eng", "tesseract", use_roi_cache=True)
        self.addCleanup(cached_reader.close)
        frame = Image.new("RGB", (1280, 720), "#101c2b")
        shop_box = tuple(round(c * d) for c, d in zip(cached_reader.profile["shop"][0], frame.size * 2))
        for dx in range(10):
            for dy in range(10):
                frame.putpixel((shop_box[0] + dx, shop_box[1] + dy), (255, 255, 255))

        price_calls = 0

        def fail_once_then_ok(_crops):
            nonlocal price_calls
            price_calls += 1
            if price_calls == 1:
                raise OSError("transient tesseract failure")
            return [2] * 5

        with patch.object(cached_reader.reader, "recognize", return_value=[("", 0)] * 8), \
                patch.object(cached_reader.reader, "read_prices", side_effect=fail_once_then_ok):
            first = cached_reader.read(frame)
            self.assertIn("priceOcrError", first)
            second = cached_reader.read(frame)
            self.assertNotIn("priceOcrError", second)
            self.assertEqual(price_calls, 2)

    def test_build_reader_supports_min_confidence_and_threshold_config_fail_closed(self):
        hud_reader_cli = _load_hud_reader_module()
        repo_cfg = Path(__file__).resolve().parents[1] / "manifests" / "evidence" / "set19-ocr-threshold.v1.json"

        default_reader = hud_reader_cli.build_reader(None, "eng", "tesseract", use_roi_cache=True)
        self.addCleanup(default_reader.close)
        self.assertEqual(default_reader.min_confidence, 60)

        explicit_reader = hud_reader_cli.build_reader(None, "eng", "tesseract", min_confidence=85)
        self.addCleanup(explicit_reader.close)
        self.assertEqual(explicit_reader.min_confidence, 85)

        cfg_reader = hud_reader_cli.build_reader(None, "eng", "tesseract", threshold_config=repo_cfg)
        self.addCleanup(cfg_reader.close)
        self.assertEqual(cfg_reader.min_confidence, 92)

        with self.assertRaises(ValueError):
            hud_reader_cli.build_reader(None, "eng", "tesseract", min_confidence=85, threshold_config=repo_cfg)

        with tempfile.TemporaryDirectory() as directory:
            tmp_dir = Path(directory)
            syn_cfg = tmp_dir / "synthetic.json"
            syn_cfg.write_text(json.dumps({
                "schema": "tft.hud_ocr.threshold.v1",
                "evidence_kind": "synthetic",
                "unknown_policy": "unknown != 0",
                "threshold": 88,
                "source": "checkpoint",
                "fallback_reason": None,
                "processed_entries": 10,
                "total_entries": 10,
                "labeled_entries": 10,
            }), encoding="utf-8")
            with self.assertRaises(ValueError):
                hud_reader_cli.build_reader(None, "eng", "tesseract", threshold_config=syn_cfg)

            img_path = tmp_dir / "frame.png"
            Image.new("RGB", (64, 64), "#101c2b").save(img_path)
            with patch.object(shutil, "which", return_value="tesseract"), \
                    patch.object(hud_reader_cli, "build_reader", return_value=cfg_reader) as mock_build, \
                    patch.object(hud_reader_cli, "sample", return_value={"hudDetected": False, "gold": None, "level": None, "shop": None, "shopSlots": [None] * 5}), \
                    patch.object(sys, "argv", ["hud-reader.py", "--image", str(img_path), "--once", "--threshold-config", str(repo_cfg)]):
                hud_reader_cli.main()
            self.assertEqual(mock_build.call_args.kwargs["threshold_config"], repo_cfg)
            self.assertIsNone(mock_build.call_args.kwargs["min_confidence"])


ART = os.environ.get("TFT_SET18_ART_ZIP")
SHOP_A = ["Ornn", "Karma", "Varus", "Yunara", "Warwick"]
SHOP_B = ["Akali", "Camille", "Leona", "Teemo", "Ashe"]
ROOT = Path(__file__).resolve().parent


@unittest.skipUnless(ART and shutil.which("tesseract"), "requires Tesseract and TFT_SET18_ART_ZIP")
class HudImageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reader = HudReader()
        cls.addClassCleanup(cls.reader.close)
        with zipfile.ZipFile(ART) as archive:
            cls.art = {}
            for name in SHOP_A + SHOP_B:
                member = next(p for p in archive.namelist() if p.endswith(f"/Champions/{name}/{name}_tileIcon.png"))
                cls.art[name] = Image.open(BytesIO(archive.read(member))).convert("RGB")

    def render(self, gold, level, names, tint, mascot_x, variant=0):
        # The board, mascot, and UI geometry are synthetic. Shop portraits
        # come from the pinned Set 18 archive.
        width, height = 1920, 1080
        image = Image.new("RGB", (width, height), tint)
        draw = ImageDraw.Draw(image)
        for row in range(6):
            for col in range(7):
                x, y = 300 + col * 181, 150 + row * 103
                draw.rounded_rectangle((x, y, x + 160, y + 87), radius=variant * 12,
                                       outline=["lightgray", "tan", "darkcyan"][variant], width=3)
        if variant == 1:
            draw.polygon([(mascot_x, 680), (mascot_x + 60, 594), (mascot_x + 120, 680)], fill="aqua")
        elif variant == 2:
            draw.rounded_rectangle((mascot_x, 653, mascot_x + 120, 748), radius=25, fill="magenta")
        else:
            draw.ellipse((mascot_x, 592, mascot_x + 72, 690), fill="gold", outline="white", width=6)
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", 19)
        draw.rectangle((220, 872, 1510, 1079), fill="#101c2b")
        for index, name in enumerate(names):
            if name is None:
                continue
            x1, y1, x2, y2 = DESKTOP_PROFILE["shop"][index]
            x = round(x1 * width)
            image.paste(ImageOps.fit(self.art[name], (round((x2 - x1) * width), 104)), (x, 929))
            draw.text((x + 5, round((y1 + y2) * height / 2)), name, font=font, fill="white", anchor="lm")
        for field, label in (("gold", str(gold)), ("level", f"Lvl. {level}")):
            x1, y1, x2, y2 = DESKTOP_PROFILE[field]
            center = (round((x1 + x2) * width / 2), round((y1 + y2) * height / 2))
            draw.text(center, label, font=font, fill="white", anchor="mm")
        return image

    def check_hud(self, result, gold, level, names):
        self.assertEqual((result["gold"], result["level"]), (gold, level), result["ocr"])
        expected = [self.reader.roster[name.lower()] if name else None for name in names]
        slots = result["shopSlots"]
        self.assertEqual([{"id": slot["id"], "cost": slot["cost"]} if slot else None for slot in slots],
                         expected, result["ocr"])
        self.assertEqual(result["shop"], slots if all(expected) else None)

    def test_resolution_board_mascot_and_letterbox(self):
        with tempfile.TemporaryDirectory() as directory:
            profile = Path(directory) / "profile.json"
            profile.write_text(json.dumps({"viewport": [.125, 0, .875, 1]}))
            wide_reader = HudReader(profile)
            self.addCleanup(wide_reader.close)
            image = self.render(7, 3, SHOP_A, "#456242", 440)
            self.check_hud(self.reader.read(image), 7, 3, SHOP_A)
            image = self.render(24, 6, SHOP_B, "#4c385f", 755, variant=1)
            image = image.resize((1280, 720), Image.Resampling.LANCZOS)
            self.check_hud(self.reader.read(image), 24, 6, SHOP_B)
            wide = Image.new("RGB", (2560, 1080))
            wide.paste(self.render(50, 8, SHOP_A, "#8f734f", 1210, variant=2), (320, 0))
            self.check_hud(wide_reader.read(wide), 50, 8, SHOP_A)
            bounds, boxes = wide_reader.video_crops(wide.size)
            self.assertEqual(wide_reader.read_crops(wide.crop(bounds), boxes), wide_reader.read(wide))

    def test_default_regions_include_level_and_prices_positioned_higher(self):
        image = self.render(12, 5, SHOP_A, "#405c36", 870)
        draw = ImageDraw.Draw(image)
        draw.rectangle((235, 874, 320, 925), fill="#101c2b")
        level_font = ImageFont.truetype("DejaVuSans-Bold.ttf", 19)
        price_font = ImageFont.truetype("DejaVuSans-Bold.ttf", 16)
        draw.text((266, 890), "Lvl. 5", font=level_font, anchor="mm", fill="white")
        for index, price in enumerate((1, 2, 3, 4, 5)):
            draw.text((627 + round(index * 202.5), 1058), str(price),
                      font=price_font, anchor="mm", fill="#fff3de")
        for size in ((1920, 1080), (1280, 720), (960, 540)):
            with self.subTest(size=size):
                result = self.reader.read(image.resize(size, Image.Resampling.LANCZOS))
                self.check_hud(result, 12, 5, SHOP_A)
                self.assertEqual([slot["price"] for slot in result["shopSlots"]], [1, 2, 3, 4, 5])

    def test_native_session_keeps_text_and_digits_separate(self):
        if self.reader.native is None:
            self.skipTest("requires the Linux system Tesseract library")
        cli = HudReader(tesseract=shutil.which("tesseract"))
        self.addCleanup(cli.close)
        image = self.render(50, 8, SHOP_A, "#456242", 440)
        expected = cli.read(image)
        digits = Image.new("L", (150, 55), 255)
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", 32)
        ImageDraw.Draw(digits).text((15, 1), "23", fill=0, font=font)
        for _ in range(2):
            self.assertEqual(self.reader.read_line(digits, digits=True)[0], "23")
            self.assertEqual(self.reader.read(image), expected)

    def test_occlusion_and_empty_slot(self):
        names = ["Ornn", None, "Varus", "Yunara", "Warwick"]
        image = self.render(0, 4, names, "#448591", 1470)
        with patch.object(self.reader, "read_prices", return_value=[1, 1, 2, 2]) as prices:
            result = self.reader.read(image)
        self.check_hud(result, 0, 4, names)
        self.assertEqual(len(prices.call_args.args[0]), 4)
        self.assertEqual([slot["price"] if slot else None for slot in result["shopSlots"]], [1, None, 1, 2, 2])
        ImageDraw.Draw(image).rectangle((225, 875, 326, 929), fill="black")
        self.check_hud(self.reader.read(image), 0, None, names)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires ffmpeg")
    def test_paced_video_measures_latency_and_reads_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            for i in range(16):
                gold, level, names = (7, 3, SHOP_A) if i < 8 else (24, 6, SHOP_B)
                image = self.render(gold, level, names, "#456242" if i < 8 else "#4c385f",
                                    440 + i * 30, variant=int(i >= 8))
                image.resize((1280, 720), Image.Resampling.LANCZOS).save(path / f"{i:02d}.png")
            video = path / "match.mp4"
            subprocess.run(["ffmpeg", "-loglevel", "error", "-framerate", "4", "-i", str(path / "%02d.png"),
                            "-threads", "2", "-pix_fmt", "yuv420p", str(video)], check=True)
            output = path / "hud.json"
            result = subprocess.run([sys.executable, str(ROOT / "hud-reader.py"), "--video", str(video),
                                     "--output", str(output)],
                                    capture_output=True, text=True, check=True, timeout=20)
            records = [json.loads(line) for line in result.stdout.splitlines()]
            self.assertGreaterEqual(len(records), 2)
            self.assertEqual({record["gold"] for record in records}, {7, 24})
            for record in records:
                expected = (7, 3, SHOP_A) if record["mediaTimeMs"] < 2000 else (24, 6, SHOP_B)
                self.check_hud(record, *expected)
                self.assertGreater(record["recognitionLatencyMs"], 0)
                self.assertGreaterEqual(record["endToEndLatencyMs"], record["processingLatencyMs"])
            self.assertEqual(json.loads(output.read_text())["frame"], records[-1]["frame"])
            first = subprocess.run([sys.executable, str(ROOT / "hud-reader.py"), "--video", str(video), "--once"],
                                   capture_output=True, text=True, check=True, timeout=20)
            first_record = json.loads(first.stdout)
            self.assertEqual(first_record["frame"], 0)
            self.assertEqual(first_record["resolution"], [1280, 720])
            self.check_hud(first_record, 7, 3, SHOP_A)
            latencies = sorted(record["endToEndLatencyMs"] for record in records)
            print(f"4 Hz replay: {len(records)}/16 samples, p50={latencies[len(latencies)//2]} ms, "
                  f"p95={latencies[(95 * len(latencies) - 1) // 100]} ms, "
                  f"deadline misses={sum(r['deadlineMissed'] for r in records)}, "
                  f"skipped between samples={records[-1]['droppedFrames']}")


if __name__ == "__main__":
    unittest.main()
