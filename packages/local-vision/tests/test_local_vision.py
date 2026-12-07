"""Unit tests for Wave 13 local-vision dirty-region tracker, digit reader, and icon matcher."""

from __future__ import annotations

import base64
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
from PIL import Image, ImageDraw, ImageOps

PKG_ROOT = Path(__file__).resolve().parents[1]
if str(PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(PKG_ROOT))
SCRIPTS_DIR = PKG_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from tft_local_vision import (  # noqa: E402
    DirtyRegionTracker,
    DigitTemplateModel,
    IconIndex,
    LocalHudVisionReader,
    LocalHpStageReader,
    LocalShopPriceReader,
    LocalVisionPipeline,
    compute_icon_descriptor,
    to_hud_snapshot,
)
from tft_local_vision.digit_reader import PATCH_H, PATCH_W, _zero_mean_unit_l2, extract_patch, segment_glyph_boxes  # noqa: E402
from tft_local_vision.shop_price_reader import LocalShopPriceReader as ShopPriceReader  # noqa: E402
from build_ddragon_icon_index import build_icon_index  # noqa: E402
from eval_local_vision_holdout import evaluate_holdout  # noqa: E402
import local_vision_bridge  # noqa: E402
from local_vision_bridge import process_request_line  # noqa: E402


def _draw_synthetic_digit_patch(digit: int) -> Image.Image:
    """Render distinct synthetic 7-segment-style digit glyph for self-contained unit tests."""
    im = Image.new("L", (24, 34), 0)
    draw = ImageDraw.Draw(im)
    # 7-segment coordinates on a 24x34 canvas: a, b, c, d, e, f, g
    segs = {
        "a": (5, 4, 18, 7),
        "b": (16, 6, 19, 16),
        "c": (16, 18, 19, 28),
        "d": (5, 27, 18, 30),
        "e": (4, 18, 7, 28),
        "f": (4, 6, 7, 16),
        "g": (5, 15, 18, 18),
    }
    digit_map = {
        0: ("a", "b", "c", "d", "e", "f"),
        1: ("b", "c"),
        2: ("a", "b", "g", "e", "d"),
        3: ("a", "b", "g", "c", "d"),
        4: ("f", "g", "b", "c"),
        5: ("a", "f", "g", "c", "d"),
        6: ("a", "f", "e", "d", "c", "g"),
        7: ("a", "b", "c"),
        8: ("a", "b", "c", "d", "e", "f", "g"),
        9: ("a", "b", "c", "d", "f", "g"),
    }
    for key in digit_map[digit]:
        draw.rectangle(segs[key], fill=245)
    return im


def _build_synthetic_hud_fixture() -> tuple[DigitTemplateModel, LocalHudVisionReader, Image.Image, Image.Image]:
    """Create a 10-digit synthetic template model, reader, blank frame, and 1080p gold=45/level=6 frame."""
    templates: dict[str, list[list[float]]] = {}
    for d in range(10):
        glyph = _draw_synthetic_digit_patch(d)
        g_boxes = segment_glyph_boxes(glyph, fg_thresh=150, split_wide=False)
        templates[str(d)] = [extract_patch(glyph, g_boxes[0])]
    model = DigitTemplateModel(templates)
    reader = LocalHudVisionReader(model=model, min_digit_score=0.70, min_margin=0.04, fg_threshold=150)

    blank = Image.new("RGB", (1920, 1080), "#0b1118")
    hud_im = blank.copy()
    d4 = _draw_synthetic_digit_patch(4).resize((16, 22))
    d5 = _draw_synthetic_digit_patch(5).resize((16, 22))
    hud_im.paste(d4.convert("RGB"), (1019, 886))
    hud_im.paste(d5.convert("RGB"), (1039, 886))
    ImageDraw.Draw(hud_im).rectangle((345, 885, 362, 905), fill="#e8e8e8")
    d6 = _draw_synthetic_digit_patch(6).resize((15, 22))
    hud_im.paste(d6.convert("RGB"), (392, 884))
    return model, reader, blank, hud_im


class LocalVisionTests(unittest.TestCase):
    def test_dirty_region_tracker_skip_delta_and_expiry(self) -> None:
        with self.assertRaises(ValueError):
            DirtyRegionTracker(threshold=-1.0)
        with self.assertRaises(ValueError):
            DirtyRegionTracker(max_age_ms=0.0)

        tracker = DirtyRegionTracker(
            boxes={"gold": (0.1, 0.1, 0.4, 0.4)},
            threshold=2.0,
            max_age_ms=100.0,
        )
        base = Image.new("RGB", (200, 100), "#101820")
        dirty1, dt1, _ = tracker.inspect(base, now_ms=1000.0)
        self.assertTrue(dirty1)
        self.assertGreaterEqual(dt1, 0.0)

        # Unchanged frame within max_age_ms skips processing
        dirty2, _, deltas2 = tracker.inspect(base, now_ms=1050.0)
        self.assertFalse(dirty2)
        self.assertEqual(deltas2["gold"], 0.0)

        # Pixel change inside ROI triggers processing
        changed = base.copy()
        ImageDraw.Draw(changed).rectangle((30, 15, 65, 35), fill="#ffffff")
        dirty3, _, deltas3 = tracker.inspect(changed, now_ms=1070.0)
        self.assertTrue(dirty3)
        self.assertGreaterEqual(deltas3["gold"], 2.0)

        # Identical frame after max_age_ms expiry forces refresh
        dirty4, _, _ = tracker.inspect(changed, now_ms=1200.0)
        self.assertTrue(dirty4)

        tracker.reset()
        dirty5, _, _ = tracker.inspect(changed, now_ms=1210.0)
        self.assertTrue(dirty5)

    def test_digit_template_model_and_local_hud_reader_unknown_policy(self) -> None:
        model, reader, blank, hud_im = _build_synthetic_hud_fixture()

        # Blank frame strictly returns undetected + None (unknown != 0)
        res_blank = reader.read(blank)
        self.assertFalse(res_blank["hudDetected"])
        self.assertIsNone(res_blank["gold"])
        self.assertIsNone(res_blank["level"])
        self.assertEqual(res_blank["confidences"], {"gold": None, "level": None})
        self.assertEqual(res_blank["backend"], "local-vision")
        self.assertGreaterEqual(res_blank["latencyMs"], 0.0)

        # Flat/ambiguous patch abstains rather than guessing 0
        self.assertEqual(model.classify_patch(_zero_mean_unit_l2([1.0] * (PATCH_W * PATCH_H))), (None, None))

        res_hit = reader.read(hud_im)
        self.assertTrue(res_hit["hudDetected"])
        self.assertEqual(res_hit["gold"], 45)
        self.assertEqual(res_hit["level"], 6)
        self.assertIsNotNone(res_hit["confidences"]["gold"])
        self.assertIsNotNone(res_hit["confidences"]["level"])

        with mock.patch("tft_local_vision.digit_reader.np", None):
            res_hit_pure = reader.read(hud_im)
            self.assertEqual((res_hit_pure["gold"], res_hit_pure["level"]), (45, 6))

        # Shipped calibration digit model artifact exists and contains all 10 digits 0..9
        shipped_model = PKG_ROOT / "tft_local_vision" / "models" / "set19-digits-v1.json"
        self.assertTrue(shipped_model.is_file(), f"Missing {shipped_model}")
        loaded = DigitTemplateModel.from_file(shipped_model)
        self.assertEqual(sorted(loaded.templates.keys()), [str(d) for d in range(10)])
        meta = json.loads(shipped_model.read_text(encoding="utf-8"))
        self.assertEqual(meta.get("split"), "calibration")
        self.assertEqual(meta.get("evidence_kind"), "real")
        self.assertEqual(meta.get("unknown_policy"), "unknown != 0")

    def test_icon_index_match_and_margin_abstention(self) -> None:
        idx = IconIndex()
        ahri = Image.new("RGB", (32, 32), (220, 40, 140))
        ImageDraw.Draw(ahri).ellipse((6, 6, 26, 26), fill=(255, 240, 245))
        ornn = Image.new("RGB", (32, 32), (30, 110, 210))
        ImageDraw.Draw(ornn).rectangle((4, 4, 28, 28), fill=(240, 170, 50))
        idx.add("ahri", ahri)
        idx.add("ornn", ornn)

        label, conf = idx.match(ahri)
        self.assertEqual(label, "ahri")
        self.assertIsNotNone(conf)
        self.assertGreater(conf, 95.0)

        # Round-trip serialization
        restored = IconIndex.from_dict(idx.to_dict())
        self.assertEqual(len(restored), 2)
        self.assertEqual(restored.match(ornn)[0], "ornn")

        # Unknown color fails min_score -> abstains cleanly as None (unknown != 0)
        unknown = Image.new("RGB", (32, 32), (20, 200, 40))
        self.assertEqual(restored.match(unknown, min_score=0.90), (None, None))

        # Near-duplicate templates trigger min_margin abstention
        dup = IconIndex()
        dup.add("twin_a", ahri)
        dup.add("twin_b", ahri)
        self.assertEqual(dup.match(ahri, min_margin=0.04), (None, None))
        self.assertGreater(len(compute_icon_descriptor(ahri)), 0)
        self.assertEqual(segment_glyph_boxes(Image.new("L", (3, 3), 0)), [])

    def test_local_vision_pipeline_hp_stage_reads_and_unknown_abstention(self) -> None:
        _, reader, _, hud_im = _build_synthetic_hud_fixture()

        class HpStageStub:
            def read_hp(self, crop: Image.Image) -> tuple[int | None, float | None]:
                return (72, 98.0) if crop.getpixel((0, 0)) == (255, 0, 0) else (None, None)

            def read_stage(self, crop: Image.Image) -> tuple[str | None, float | None]:
                return ("4-2", 97.0) if crop.getpixel((0, 0)) == (0, 0, 255) else (None, None)

        image = Image.new("RGB", (100, 100), "black")
        ImageDraw.Draw(image).rectangle((0, 0, 49, 49), fill=(255, 0, 0))
        ImageDraw.Draw(image).rectangle((50, 0, 99, 49), fill=(0, 0, 255))
        pipeline = LocalVisionPipeline(
            reader=reader,
            hp_stage_reader=HpStageStub(),
            hp_box=(0.0, 0.0, 0.5, 0.5),
            stage_box=(0.5, 0.0, 1.0, 0.5),
            evidence_kind="synthetic",
        )
        frame = pipeline.process_frame(image, now_ms=1000.0)
        self.assertEqual(frame["hp"], 72)
        self.assertEqual(frame["stage"], "4-2")
        self.assertFalse(frame["hpUnknown"])
        self.assertFalse(frame["stageUnknown"])
        snapshot = to_hud_snapshot(frame)
        self.assertEqual((snapshot["hp"], snapshot["stage"]), (72, "4-2"))
        self.assertFalse(snapshot["hpUnknown"])
        self.assertFalse(snapshot["stageUnknown"])

        unknown_pipeline = LocalVisionPipeline(reader=reader, hp_stage_reader=HpStageStub())
        unknown = unknown_pipeline.process_frame(hud_im, now_ms=1000.0)
        self.assertIsNone(unknown["hp"])
        self.assertIsNone(unknown["stage"])
        self.assertTrue(unknown["hpUnknown"])
        self.assertTrue(unknown["stageUnknown"])
        unknown_snapshot = to_hud_snapshot(unknown)
        self.assertTrue(unknown_snapshot["hpUnknown"])
        self.assertTrue(unknown_snapshot["stageUnknown"])

        legacy = LocalVisionPipeline(reader=reader).process_frame(hud_im, now_ms=1000.0)
        self.assertIsNone(legacy["hp"])
        self.assertIsNone(legacy["stage"])
        self.assertTrue(legacy["hpUnknown"])
        self.assertTrue(legacy["stageUnknown"])
        with self.assertRaises(ValueError):
            LocalVisionPipeline(reader=reader, hp_box=(0.0, 0.0, 1.1, 1.0))

    def test_pipeline_shop_prices_and_snapshot_unknown_policy(self) -> None:
        templates: dict[str, list[list[float]]] = {}
        for digit in range(10):
            glyph = _draw_synthetic_digit_patch(digit)
            box = segment_glyph_boxes(glyph, fg_thresh=150, split_wide=False)[0]
            templates[str(digit)] = [extract_patch(glyph, box)]
        price_reader = LocalShopPriceReader(
            model=DigitTemplateModel(templates), min_digit_score=0.70,
            min_margin=0.04, fg_threshold=150,
        )
        image = Image.new("RGB", (100, 50), "black")
        image.paste(_draw_synthetic_digit_patch(2).convert("RGB"), (10, 8))
        pipeline = LocalVisionPipeline(
            reader=mock.Mock(read=mock.Mock(return_value={"hudDetected": False})),
            shop_price_reader=price_reader,
            shop_price_boxes=((0.0, 0.0, 0.44, 1.0), (0.5, 0.0, 1.0, 1.0)),
            evidence_kind="synthetic",
        )
        frame = pipeline.process_frame(image, now_ms=1000.0)
        self.assertEqual(frame["shopPrices"], [2, None])
        self.assertEqual(frame["shopUnknownPriceSlots"], [1])
        snapshot = to_hud_snapshot(frame)
        self.assertEqual(snapshot["shopPrices"], [2, None])
        self.assertEqual(snapshot["shopUnknownPriceSlots"], [1])
        self.assertEqual(frame["unknown_policy"], "unknown != 0")
        self.assertIsNone(frame["shopPrices"][1])

    def test_default_tracker_invalidates_cache_for_hp_stage_and_shop_price_rois(self) -> None:
        class ChangingReaders:
            def read_hp(self, crop: Image.Image):
                value = int(crop.getpixel((0, 0))[0])
                return (value, 99.0) if value else (None, None)

            def read_stage(self, crop: Image.Image):
                value = int(crop.getpixel((0, 0))[1])
                return (str(value), 99.0) if value else (None, None)

        class PriceReader:
            def read_shop_prices(self, crops):
                price = int(crops[0].getpixel((0, 0))[0])
                return {
                    "prices": [price or None],
                    "unknownSlots": [0] if not price else [],
                    "confidences": [99.0 if price else None],
                }

        hud_reader = mock.Mock(read=mock.Mock(return_value={"hudDetected": False}))
        pipeline = LocalVisionPipeline(
            reader=hud_reader,
            hp_stage_reader=ChangingReaders(),
            hp_box=(0.0, 0.0, 0.3, 0.3),
            stage_box=(0.35, 0.0, 0.65, 0.3),
            shop_price_reader=PriceReader(),
            shop_price_boxes=((0.7, 0.0, 1.0, 0.3),),
        )
        image = Image.new("RGB", (100, 50), "black")
        first = pipeline.process_frame(image, now_ms=1000.0)
        self.assertTrue(first["hpUnknown"])
        self.assertEqual(first["shopPrices"], [None])
        self.assertEqual(first["shopUnknownPriceSlots"], [0])
        calls = hud_reader.read.call_count

        for box, color, field, expected in (
            ((0, 0, 29, 14), (12, 0, 0), "hp", 12),
            ((35, 0, 64, 14), (0, 18, 0), "stage", "18"),
            ((70, 0, 99, 14), (3, 0, 0), "shopPrices", [3]),
        ):
            changed = image.copy()
            ImageDraw.Draw(changed).rectangle(box, fill=color)
            frame = pipeline.process_frame(changed, now_ms=1010.0 + calls)
            self.assertFalse(frame["skipped"], f"{field} ROI change should invalidate cache")
            self.assertEqual(frame[field], expected)
            calls = hud_reader.read.call_count

    def test_shop_price_reader_rejects_narrow_digit_in_multidigit_crop(self) -> None:
        templates: dict[str, list[list[float]]] = {}
        for digit in range(10):
            glyph = _draw_synthetic_digit_patch(digit)
            box = segment_glyph_boxes(glyph, fg_thresh=150, split_wide=False)[0]
            templates[str(digit)] = [extract_patch(glyph, box)]
        reader = ShopPriceReader(
            model=DigitTemplateModel(templates), min_digit_score=0.70,
            min_margin=0.04, fg_threshold=150,
        )
        multi = Image.new("L", (52, 34), 0)
        multi.paste(_draw_synthetic_digit_patch(1), (0, 0))
        multi.paste(_draw_synthetic_digit_patch(2), (28, 0))
        self.assertEqual(reader.read_slot_price(multi), (None, None))

    def test_local_vision_pipeline_skip_cache_and_unknown_policy(self) -> None:
        _, reader, blank, hud_im = _build_synthetic_hud_fixture()
        with self.assertRaises(ValueError):
            LocalVisionPipeline(reader=reader, evidence_kind="invalid")

        pipeline = LocalVisionPipeline(reader=reader, evidence_kind="synthetic")
        first = pipeline.process_frame(hud_im, now_ms=1000.0)
        self.assertEqual(first["schema"], "tft.local_vision.frame.v1")
        self.assertEqual(first["evidence_kind"], "synthetic")
        self.assertEqual(first["unknown_policy"], "unknown != 0")
        self.assertFalse(first["skipped"])
        self.assertTrue(first["hudDetected"])
        self.assertEqual(first["gold"], 45)
        self.assertEqual(first["level"], 6)
        self.assertFalse(first["hudGoldUnknown"])
        self.assertFalse(first["hudLevelUnknown"])

        # Second identical frame within max_age_ms uses dirty-region skip cache safely
        second = pipeline.process_frame(hud_im, now_ms=1050.0)
        self.assertTrue(second["skipped"])
        self.assertEqual(second["dirtyRegions"], [])
        self.assertEqual(second["gold"], 45)
        self.assertEqual(second["level"], 6)

        # Mutating caller copy does not corrupt cached internal state
        second["gold"] = 999
        third = pipeline.process_frame(hud_im, now_ms=1080.0)
        self.assertEqual(third["gold"], 45)

        # Transition to blank frame resets decoded gold/level to None (unknown != 0)
        missed = pipeline.process_frame(blank, now_ms=1120.0)
        self.assertFalse(missed["skipped"])
        self.assertFalse(missed["hudDetected"])
        self.assertIsNone(missed["gold"])
        self.assertIsNone(missed["level"])
        self.assertTrue(missed["hudGoldUnknown"])
        self.assertTrue(missed["hudLevelUnknown"])

        snap = to_hud_snapshot(missed)
        self.assertEqual(snap["gold"], None)
        self.assertEqual(snap["level"], None)
        self.assertTrue(snap["hudGoldUnknown"])
        self.assertTrue(snap["hudLevelUnknown"])
        self.assertEqual(snap["evidence_kind"], "synthetic")

        pipeline.reset()
        self.assertIsNone(pipeline._last_frame)

    def test_pipeline_shop_icons_and_ddragon_index_builder(self) -> None:
        _, reader, blank, hud_im = _build_synthetic_hud_fixture()
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            empty_dir = tmp_dir / "empty"
            empty_dir.mkdir()
            with self.assertRaises(RuntimeError):
                build_icon_index(empty_dir, tmp_dir / "unused.json")

            icons_dir = tmp_dir / "icons"
            icons_dir.mkdir()
            champ_a = Image.new("RGB", (32, 32), (230, 35, 130))
            ImageDraw.Draw(champ_a).ellipse((6, 6, 26, 26), fill=(255, 240, 245))
            champ_b = Image.new("RGB", (32, 32), (25, 110, 220))
            ImageDraw.Draw(champ_b).rectangle((4, 4, 28, 28), fill=(240, 175, 45))
            champ_c = Image.new("RGB", (32, 32), (35, 195, 70))
            ImageDraw.Draw(champ_c).polygon([(16, 4), (28, 28), (4, 28)], fill=(250, 250, 180))
            champ_a.save(icons_dir / "TFT19_Ahri.png")
            champ_b.save(icons_dir / "TFT19_Ornn.png")
            champ_c.save(icons_dir / "TFT19_Lux.png")

            index_path = tmp_dir / "champions.index.json"
            manifest_path = tmp_dir / "champions.manifest.json"
            manifest = build_icon_index(
                icons_dir,
                index_path,
                category="champions",
                ddragon_version="19.1",
                id_map={"TFT19_Ahri": "Ahri"},
                manifest_out=manifest_path,
            )
            self.assertEqual(manifest["count"], 3)
            self.assertEqual(manifest["category"], "champions")
            self.assertEqual(len(manifest["index_sha256"]), 64)
            self.assertTrue(manifest_path.is_file())

            loaded = IconIndex.load(index_path)
            self.assertEqual(len(loaded), 3)

            # Paint Ahri in slot 0 crop and leave slot 1 blank (black/bg)
            frame = hud_im.copy()
            slot0_box = (0.25, 0.90, 0.30, 0.96)
            slot1_box = (0.35, 0.90, 0.40, 0.96)
            frame.paste(champ_a.resize((96, 64)), (480, 972))

            pipeline = LocalVisionPipeline(
                reader=reader,
                icon_index=loaded,
                shop_icon_boxes=(slot0_box, slot1_box),
                evidence_kind="synthetic",
            )
            res = pipeline.process_frame(frame, now_ms=2000.0)
            self.assertEqual(len(res["shopIcons"]), 2)
            self.assertEqual(res["shopIcons"][0]["id"], "Ahri")
            self.assertFalse(res["shopIcons"][0]["unknown"])
            self.assertIsNone(res["shopIcons"][1]["id"])
            self.assertTrue(res["shopIcons"][1]["unknown"])

            res_blank = pipeline.process_frame(blank, now_ms=2500.0)
            self.assertTrue(all(slot["unknown"] and slot["id"] is None for slot in res_blank["shopIcons"]))

    def test_holdout_evaluator_pass_and_coercion_fail(self) -> None:
        _, reader, blank, hud_im = _build_synthetic_hud_fixture()
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            pos_path = tmp_dir / "pos.png"
            neg_path = tmp_dir / "neg.png"
            hud_im.save(pos_path)
            blank.save(neg_path)

            truth_path = tmp_dir / "holdout_truth.json"
            truth_path.write_text(
                json.dumps(
                    {
                        "f_pos": {"image_path": str(pos_path), "hud_visible": True, "gold": 45, "level": 6},
                        "f_neg": {"image_path": "neg.png", "hud_visible": False, "gold": None, "level": None},
                    }
                ),
                encoding="utf-8",
            )
            receipt_path = tmp_dir / "receipt.json"
            receipt = evaluate_holdout(
                truth_path,
                split="synthetic-smoke",
                evidence_kind="synthetic",
                min_samples=2,
                min_accuracy=1.0,
                max_p95_ms=50.0,
                receipt_out=receipt_path,
                reader=reader,
            )
            self.assertEqual(receipt["decision"], "PASS")
            self.assertTrue(receipt["zero_subprocess_verified"])
            self.assertEqual(receipt["unknown_coercion"], 0)
            self.assertEqual(receipt["correct_count"], 2)
            self.assertTrue(receipt_path.is_file())

            # Coercion check: reader emitting gold=0 on negative frame must FAIL Gate G1
            coercing_reader = mock.Mock()
            coercing_reader.read.return_value = {
                "hudDetected": True,
                "gold": 0,
                "level": 1,
                "confidences": {"gold": 90.0, "level": 90.0},
                "latencyMs": 1.0,
                "backend": "local-vision",
            }
            fail_receipt = evaluate_holdout(
                truth_path,
                split="synthetic-smoke",
                evidence_kind="synthetic",
                min_samples=2,
                min_accuracy=0.5,
                max_p95_ms=50.0,
                reader=coercing_reader,
            )
            self.assertEqual(fail_receipt["decision"], "FAIL")
            self.assertGreaterEqual(fail_receipt["unknown_coercion"], 1)

    def test_local_vision_bridge_jsonl_and_once_mode(self) -> None:
        _, reader, blank, hud_im = _build_synthetic_hud_fixture()
        pipeline = LocalVisionPipeline(reader=reader, evidence_kind="synthetic")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            hud_path = tmp_dir / "hud.png"
            hud_im.save(hud_path)

            # (a) Valid image_path request
            r1 = process_request_line(
                json.dumps({"id": "req-1", "image_path": str(hud_path), "now_ms": 1000.0}),
                pipeline,
            )
            self.assertTrue(r1["ok"])
            self.assertEqual(r1["id"], "req-1")
            self.assertFalse(r1["frame"]["skipped"])
            self.assertEqual(r1["frame"]["gold"], 45)
            self.assertEqual(r1["frame"]["level"], 6)

            # (b) Identical repeat within max_age_ms -> skipped=True, cached gold preserved
            r2 = process_request_line(
                json.dumps({"id": "req-2", "image_path": str(hud_path), "now_ms": 1050.0}),
                pipeline,
            )
            self.assertTrue(r2["ok"])
            self.assertTrue(r2["frame"]["skipped"])
            self.assertEqual(r2["frame"]["gold"], 45)

            # (c) image_base64 blank frame -> hudDetected=False, gold=None, unknown != 0
            buf = io.BytesIO()
            blank.save(buf, format="PNG")
            b64 = base64.b64encode(buf.getvalue()).decode("ascii")
            r3 = process_request_line(
                json.dumps({"id": "req-3", "image_base64": b64, "now_ms": 1100.0}),
                pipeline,
            )
            self.assertTrue(r3["ok"])
            self.assertFalse(r3["frame"]["hudDetected"])
            self.assertIsNone(r3["frame"]["gold"])
            self.assertIsNone(r3["frame"]["level"])
            self.assertTrue(r3["snapshot"]["hudGoldUnknown"])
            self.assertTrue(r3["snapshot"]["hudLevelUnknown"])

            # (d) Non-finite timestamps and malformed image_base64 fail cleanly
            for value in (float("nan"), float("inf"), float("-inf")):
                response = process_request_line(
                    json.dumps({"id": "req-nonfinite", "image_path": str(hud_path), "now_ms": value}),
                    pipeline,
                )
                self.assertFalse(response["ok"])
                self.assertEqual(response["id"], "req-nonfinite")
                self.assertIn("error", response)

            r_bad_base64 = process_request_line(
                json.dumps({"id": "req-bad-base64", "image_base64": "%%%"}),
                pipeline,
            )
            self.assertFalse(r_bad_base64["ok"])
            self.assertEqual(r_bad_base64["id"], "req-bad-base64")
            self.assertIn("error", r_bad_base64)

            # (e) Reset request
            r_reset = process_request_line(json.dumps({"id": "req-4", "reset": True}), pipeline)
            self.assertEqual(r_reset, {"ok": True, "id": "req-4", "reset": True})

            # (f) Missing file & invalid JSON return ok=False without raising
            r_missing = process_request_line(
                json.dumps({"id": "req-5", "image_path": str(tmp_dir / "missing.png")}),
                pipeline,
            )
            self.assertFalse(r_missing["ok"])
            self.assertEqual(r_missing["id"], "req-5")
            self.assertIn("error", r_missing)

            r_bad_json = process_request_line("{not valid json", pipeline)
            self.assertFalse(r_bad_json["ok"])
            self.assertIsNone(r_bad_json["id"])
            self.assertIn("Invalid JSON", r_bad_json["error"])

            # (g) Exercise main()'s actual --once CLI path
            stdout = io.StringIO()
            with (
                mock.patch("sys.stdout", stdout),
                mock.patch.object(local_vision_bridge, "_build_pipeline_from_args", return_value=pipeline),
            ):
                exit_code = local_vision_bridge.main(["--once", str(hud_path)])
            self.assertEqual(exit_code, 0)
            once_response = json.loads(stdout.getvalue())
            self.assertTrue(once_response["ok"])
            self.assertEqual(once_response["frame"]["gold"], 45)

    def test_adaptive_threshold_fallback_rescues_dimmed_hud_without_fp(self) -> None:
        model, _, blank, hud_im = _build_synthetic_hud_fixture()
        dimmed_hud = hud_im.point(lambda p: int(p * 0.62))

        # Primary threshold=162 alone cannot segment <=158 brightness strokes
        no_fallback_reader = LocalHudVisionReader(
            model=model,
            fallback_thresholds=(),
        )
        missed = no_fallback_reader.read(dimmed_hud)
        self.assertFalse(missed["hudDetected"])
        self.assertIsNone(missed["gold"])
        self.assertIsNone(missed["level"])

        # Adaptive fallback (140, 180) rescues dimmed HUD while holding stricter gates
        adaptive_reader = LocalHudVisionReader(model=model)
        rescued = adaptive_reader.read(dimmed_hud)
        self.assertTrue(rescued["hudDetected"])
        self.assertEqual((rescued["gold"], rescued["level"]), (45, 6))

        # Mid-brightness clutter inside BOTH configured HUD crops must abstain cleanly
        cluttered_blank = blank.copy()
        draw = ImageDraw.Draw(cluttered_blank)
        from tft_local_vision.digit_reader import _pixel_box

        for prof in (adaptive_reader.profile, adaptive_reader.fallback_profile):
            if prof is None:
                continue
            for key in ("gold", "level"):
                x0, y0, x1, y1 = _pixel_box(prof[key], cluttered_blank.size)
                # Horizontal clutter strips spanning inside each crop (non-uniform contrast, max=150)
                draw.rectangle((x0 + 2, y0 + 2, max(x0 + 12, x1 - 2), y0 + 10), fill=(150, 150, 150))
                crop = ImageOps.grayscale(cluttered_blank.crop((x0, y0, x1, y1)))
                self.assertGreaterEqual(max(crop.getdata()), 145)
        res_blank = adaptive_reader.read(cluttered_blank)
        self.assertFalse(res_blank["hudDetected"])
        self.assertIsNone(res_blank["gold"])
        self.assertIsNone(res_blank["level"])

    def test_single_field_high_conf_partial_occlusion_and_primary_profile_priority(self) -> None:
        from tft_local_vision.digit_reader import DESKTOP_BOXES, _pixel_box

        model, _, blank, hud_im = _build_synthetic_hud_fixture()
        reader = LocalHudVisionReader(model=model)

        # (a) Blank out gold region only while leaving crystal-clear level=6 -> HUD confirmed, gold=None (unknown != 0)
        partial_hud = hud_im.copy()
        gx0, gy0, gx1, gy1 = _pixel_box(reader.profile["gold"], partial_hud.size)
        ImageDraw.Draw(partial_hud).rectangle((gx0 - 4, gy0 - 4, gx1 + 4, gy1 + 4), fill="#0b1118")
        partial_res = reader.read(partial_hud)
        self.assertTrue(partial_res["hudDetected"])
        self.assertIsNone(partial_res["gold"])
        self.assertEqual(partial_res["level"], 6)
        self.assertGreaterEqual(partial_res["confidences"]["level"], 92.0)

        # Low-confidence gate rejects partial detection when bar exceeds available confidence
        strict_partial = LocalHudVisionReader(model=model, single_field_min_conf=99.9)
        strict_res = strict_partial.read(partial_hud)
        self.assertFalse(strict_res["hudDetected"])
        self.assertIsNone(strict_res["gold"])
        self.assertIsNone(strict_res["level"])

        # (b) Primary threshold on desktop fallback profile beats fallback threshold on primary profile
        desktop_hud = blank.copy()
        d_7 = _draw_synthetic_digit_patch(7).resize((16, 22))
        d_8 = _draw_synthetic_digit_patch(8).resize((16, 22))
        fb_gx0, fb_gy0, _, _ = _pixel_box(DESKTOP_BOXES["gold"], desktop_hud.size)
        desktop_hud.paste(d_7.convert("RGB"), (fb_gx0 + 3, fb_gy0 + 3))
        desktop_hud.paste(d_8.convert("RGB"), (fb_gx0 + 21, fb_gy0 + 3))
        fb_lx0, fb_ly0, _, _ = _pixel_box(DESKTOP_BOXES["level"], desktop_hud.size)
        ImageDraw.Draw(desktop_hud).rectangle((fb_lx0 + 4, fb_ly0 + 4, fb_lx0 + 18, fb_ly0 + 20), fill="#e8e8e8")
        desktop_hud.paste(d_8.convert("RGB"), (fb_lx0 + 44, fb_ly0 + 3))
        # Put a dimmed faint false digit in the 1080p gold/level crop that only fallback fg=140 would see
        p_gx0, p_gy0, _, _ = _pixel_box(reader.profile["gold"], desktop_hud.size)
        p_lx0, p_ly0, _, _ = _pixel_box(reader.profile["level"], desktop_hud.size)
        faint_4 = _draw_synthetic_digit_patch(4).resize((16, 22)).point(lambda p: int(p * 0.62))
        desktop_hud.paste(faint_4.convert("RGB"), (p_gx0 + 6, p_gy0 + 3))
        ImageDraw.Draw(desktop_hud).rectangle((p_lx0 + 4, p_ly0 + 4, p_lx0 + 18, p_ly0 + 20), fill=(150, 150, 150))
        desktop_hud.paste(faint_4.convert("RGB"), (p_lx0 + 44, p_ly0 + 3))

        fb_res = reader.read(desktop_hud)
        self.assertTrue(fb_res["hudDetected"])
        self.assertEqual((fb_res["gold"], fb_res["level"]), (78, 8))

    def test_cross_tier_field_merge_preserves_primary_gold_and_fallback_level(self) -> None:
        from tft_local_vision.digit_reader import _pixel_box

        model, _, _, hud_im = _build_synthetic_hud_fixture()
        reader = LocalHudVisionReader(model=model)
        lx0, ly0, lx1, ly1 = _pixel_box(reader.profile["level"], hud_im.size)

        # Keep bright gold at tier 1 (162) while dimming only level crop so level decodes at tier 2 (140)
        cross_hud = hud_im.copy()
        dim_level = cross_hud.crop((lx0, ly0, lx1, ly1)).point(lambda p: int(p * 0.62))
        cross_hud.paste(dim_level, (lx0, ly0))

        no_fb = LocalHudVisionReader(model=model, fallback_thresholds=())
        partial_only = no_fb.read(cross_hud)
        self.assertEqual(partial_only["gold"], 45)
        self.assertIsNone(partial_only["level"])

        merged = reader.read(cross_hud)
        self.assertTrue(merged["hudDetected"])
        self.assertEqual((merged["gold"], merged["level"]), (45, 6))


if __name__ == "__main__":
    unittest.main()
