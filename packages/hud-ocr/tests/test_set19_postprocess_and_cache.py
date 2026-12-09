"""Unit tests for Set 19 HUD OCR preprocessing, lexicon disambiguation, and ROI diff caching."""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = PACKAGE_ROOT.parents[1]
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))

import score_crops_tesseract as scorer  # noqa: E402
from tft_hud_ocr import hud_ocr  # noqa: E402
from tft_hud_ocr.roi_cache import CachedHudReader  # noqa: E402
from tft_hud_ocr.set19_postprocess import (  # noqa: E402
    DEFAULT_LEXICON_PATH,
    Set19Lexicon,
    disambiguate_champion,
    is_empty_crop,
    postprocess_field,
    preprocess_dark_crop,
)

try:
    from PIL import Image, ImageDraw

    HAS_PIL = True
except ModuleNotFoundError:
    HAS_PIL = False


class Set19PostprocessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lexicon = Set19Lexicon.load(DEFAULT_LEXICON_PATH)

    def test_gold_zero_vs_unknown_and_level_bounds(self) -> None:
        gold_zero = postprocess_field("gold", "0", 92, min_confidence=75)
        self.assertEqual(gold_zero.status, "observed")
        self.assertIs(type(gold_zero.value), int)
        self.assertEqual(gold_zero.value, 0)

        for raw_text, conf in (("", 99), ("??", 95), ("0", 50), ("nan", 99), ("O", 90)):
            with self.subTest(raw_text=raw_text, conf=conf):
                res = postprocess_field("gold", raw_text, conf, min_confidence=75)
                self.assertEqual(res.status, "unknown")
                self.assertIsNone(res.value)
                self.assertNotEqual(res.value, 0)

        lvl_ok = postprocess_field("level", "Lvl 8", 88, min_confidence=75)
        self.assertEqual(lvl_ok.status, "observed")
        self.assertEqual(lvl_ok.value, 8)

        for bad_lvl in ("0", "11", "Lvl"):
            res = postprocess_field("level", bad_lvl, 95, min_confidence=75)
            self.assertEqual(res.status, "unknown")
            self.assertIsNone(res.value)

    def test_stage_normalization(self) -> None:
        self.assertEqual(postprocess_field("stage", "Stage 2.3", 90).value, "2-3")
        self.assertEqual(postprocess_field("stage", "4:2", 85).value, "4-2")
        bad = postprocess_field("stage", "0-1", 95)
        self.assertEqual(bad.status, "unknown")
        self.assertIsNone(bad.value)

    def test_empty_slot_vs_unknown_and_set19_lexicon_akali_disambiguation(self) -> None:
        empty_res = postprocess_field("shop_slot_2", "", 0, is_empty=True, lexicon=self.lexicon)
        self.assertEqual(empty_res.status, "empty")
        self.assertTrue(empty_res.empty)
        self.assertEqual(empty_res.value, "empty")

        obscured_blank = postprocess_field("shop_slot_2", "", 0, is_empty=False, lexicon=self.lexicon)
        self.assertEqual(obscured_blank.status, "unknown")
        self.assertFalse(obscured_blank.empty)
        self.assertIsNone(obscured_blank.value)

        # Bare "Akali" must stay ambiguous, never guessing K/DA vs True Damage.
        ambig = disambiguate_champion("Akali", self.lexicon)
        self.assertEqual(ambig.status, "ambiguous")
        self.assertIsNone(ambig.champion_id)
        self.assertEqual(set(ambig.ambiguous_candidates), {"akali-kda", "akali-true-damage"})

        ambig_field = postprocess_field("shop_slot_1", "Akali", 96, lexicon=self.lexicon)
        self.assertEqual(ambig_field.status, "ambiguous")
        self.assertIsNone(ambig_field.value)

        kda = disambiguate_champion("Akali KDA", self.lexicon)
        self.assertEqual(kda.status, "observed")
        self.assertEqual(kda.champion_id, "akali-kda")

        td = disambiguate_champion("td akali", self.lexicon)
        self.assertEqual(td.status, "observed")
        self.assertEqual(td.champion_id, "akali-true-damage")

        noisy = disambiguate_champion("Synbra", self.lexicon)
        self.assertEqual(noisy.status, "observed")
        self.assertEqual(noisy.champion_id, "syndra")
        self.assertEqual(noisy.display_name, "Syndra")

        wrong_ahri = disambiguate_champion("Ahri", self.lexicon)
        self.assertNotEqual(wrong_ahri.champion_id, "syndra")

    @unittest.skipUnless(HAS_PIL, "Pillow not installed")
    def test_preprocess_dark_crop_and_score_crops_cli_with_lexicon(self) -> None:
        def png_bytes(mode: str, size: tuple[int, int], fill: tuple[int, int, int], text: str | None = None) -> bytes:
            im = Image.new(mode, size, fill)
            if text:
                draw = ImageDraw.Draw(im)
                draw.text((2, 2), text, fill=(240, 240, 240))
            buf = io.BytesIO()
            im.save(buf, format="PNG")
            return buf.getvalue()

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            crops_dir = root / "crops"
            crops_dir.mkdir()

            samples = {
                "gold-000001": (png_bytes("RGB", (40, 20), (14, 18, 28), "0"), {"field": "gold", "crop_status": "observed", "value": 0}),
                "shop_slot_1-000001": (png_bytes("RGB", (90, 22), (16, 20, 32), "Synbra"), {"field": "shop_slot_1", "crop_status": "observed", "value": "Syndra"}),
                "shop_slot_2-000001": (png_bytes("RGB", (90, 22), (12, 12, 16), None), {"field": "shop_slot_2", "crop_status": "empty", "value": "empty"}),
                "shop_slot_3-000001": (png_bytes("RGB", (90, 22), (18, 22, 34), "Akali"), {"field": "shop_slot_3", "crop_status": "observed", "value": "Akali (K/DA)"}),
                "shop_slot_4-000001": (png_bytes("RGB", (90, 22), (210, 210, 210), "NOISE"), {"field": "shop_slot_4", "crop_status": "empty", "value": "empty"}),
            }

            entries = []
            truth = {}
            for suffix, (payload, gt) in samples.items():
                digest = hashlib.sha256(payload).hexdigest()
                fname = f"{digest}-{suffix}.png"
                (crops_dir / fname).write_bytes(payload)
                entries.append({
                    "file_name": fname,
                    "sha256": digest,
                    "size_bytes": len(payload),
                    "split": "ocr-crops",
                    "evidence_kind": "real",
                    "patch": "19.1b",
                    "video_id": "0CseJ-zAMdw",
                })
                truth[digest] = gt

            # Verify preprocessing produces upscaled black-on-white PNG.
            with Image.open(crops_dir / entries[0]["file_name"]) as sample_im:
                self.assertFalse(is_empty_crop(Image.new("RGB", (90, 22), (255, 255, 255))))
                self.assertTrue(is_empty_crop(Image.open(crops_dir / entries[2]["file_name"])))
                prepped = preprocess_dark_crop(sample_im, "gold")
                self.assertGreater(prepped.height, sample_im.height * 2)

            manifest_path = root / "ocr-crops.manifest.json"
            truth_path = root / "truth.json"
            out_path = root / "observations.json"
            manifest_path.write_text(json.dumps({"split": "ocr-crops", "evidence_kind": "real", "entries": entries}), encoding="utf-8")
            truth_path.write_text(json.dumps({"crop_ground_truth": truth}), encoding="utf-8")

            tsv_by_name = {
                entries[0]["file_name"]: "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n5\t1\t1\t1\t1\t1\t4\t2\t10\t12\t95.0\t0\n",
                entries[1]["file_name"]: "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n5\t1\t1\t1\t1\t1\t4\t2\t40\t12\t88.0\tSynbra\n",
                entries[3]["file_name"]: "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n5\t1\t1\t1\t1\t1\t4\t2\t40\t12\t96.0\tAkali\n",
                entries[4]["file_name"]: "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n5\t1\t1\t1\t1\t1\t4\t2\t40\t12\t-1\t\n",
            }
            seen_names = []

            def fake_run(cmd, **_kwargs):
                name = Path(cmd[1]).name
                seen_names.append(name)
                return subprocess.CompletedProcess(cmd, 0, stdout=tsv_by_name[name].encode("utf-8"))

            with mock.patch.object(subprocess, "run", side_effect=fake_run):
                rc = scorer.main([
                    "--crops-manifest", str(manifest_path),
                    "--crops-dir", str(crops_dir),
                    "--ground-truth", str(truth_path),
                    "--out-observations", str(out_path),
                    "--preprocess",
                    "--lexicon", str(DEFAULT_LEXICON_PATH),
                ])

            self.assertEqual(rc, 0)
            # Uniform dark empty crop short-circuits without spawning Tesseract!
            self.assertNotIn(entries[2]["file_name"], seen_names)
            obs = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertEqual(obs[entries[0]["sha256"]], {"confidence": 95, "correct": True})
            self.assertEqual(obs[entries[1]["sha256"]], {"confidence": 88, "correct": True})
            self.assertEqual(obs[entries[2]["sha256"]], {"confidence": 0, "correct": True})
            # Ambiguous bare "Akali" must NOT match "Akali (K/DA)".
            self.assertEqual(obs[entries[3]["sha256"]], {"confidence": 96, "correct": False})
            # Bright/noisy shop crop where Tesseract reads "" (is_empty=False) must NOT collapse into empty=True!
            self.assertEqual(obs[entries[4]["sha256"]], {"confidence": 0, "correct": False})

    @unittest.skipUnless(HAS_PIL, "Pillow not installed")
    def test_cached_hud_reader_hits_on_unchanged_rois_and_isolates_mutations(self) -> None:
        calls = 0

        class FakeReader:
            profile = hud_ocr.DESKTOP_PROFILE

            def hud_boxes(self):
                return [
                    self.profile["gold"],
                    self.profile["level"],
                    *self.profile["shop"],
                ]

            def read_crops(self, viewport, boxes):
                nonlocal calls
                calls += 1
                return {
                    "hudDetected": True,
                    "gold": 20 + calls,
                    "level": 6,
                    "slots": ["Syndra", None, None, None, None],
                    "shopOptions": [{"slot": 1, "name": "Syndra", "price": 2}],
                }

        cached = CachedHudReader(FakeReader())
        frame1 = Image.new("RGB", (1280, 720), (15, 18, 26))
        out1 = cached.read(frame1)
        self.assertEqual(calls, 1)
        self.assertEqual(out1["gold"], 21)

        # Mutate returned dict and frame pixels outside HUD ROIs -> cache must still hit and stay uncorrupted.
        out1["slots"][0] = "MUTATED"
        frame2 = frame1.copy()
        frame2.putpixel((10, 10), (255, 0, 0))
        out2 = cached.read(frame2)
        self.assertEqual(calls, 1)
        self.assertEqual(out2["slots"][0], "Syndra")
        self.assertEqual(cached.stats()["hits"], 1)
        self.assertEqual(cached.stats()["misses"], 1)

        # Mutate a pixel inside gold ROI -> cache miss with 6 unchanged ROIs tracked.
        gold_box = hud_ocr.pixel_box(hud_ocr.DESKTOP_PROFILE["gold"], (1280, 720))
        frame3 = frame2.copy()
        frame3.putpixel((gold_box[0] + 1, gold_box[1] + 1), (250, 220, 40))
        out3 = cached.read(frame3)
        self.assertEqual(calls, 2)
        self.assertEqual(out3["gold"], 22)
        self.assertEqual(cached.stats()["partial_unchanged_rois"], 6)

        # Explicit force_refresh bypasses cache.
        out4 = cached.read(frame3, force_refresh=True)
        self.assertEqual(calls, 3)
        self.assertEqual(out4["gold"], 23)

        # Transient OCR errors must NOT be cached across identical unchanged frames.
        class ErrorThenRecoverReader(FakeReader):
            def hud_boxes(self):
                return super().hud_boxes() + list(self.profile["shop_price"])

            def read_crops(self, viewport, boxes):
                nonlocal calls
                calls += 1
                if calls == 4:
                    return {"hudDetected": True, "gold": 10, "level": 6, "priceOcrError": "timeout"}
                return {"hudDetected": True, "gold": 10, "level": 6, "shopOptions": {}}

        err_cached = CachedHudReader(ErrorThenRecoverReader())
        r_err = err_cached.read(frame3)
        self.assertIn("priceOcrError", r_err)
        r_rec = err_cached.read(frame3)
        self.assertNotIn("priceOcrError", r_rec)
        self.assertEqual(calls, 5)

        # Price below-box 15% band change must invalidate cache!
        r_hit = err_cached.read(frame3)
        self.assertEqual(calls, 5)
        self.assertEqual(r_hit["gold"], 10)
        p0 = hud_ocr.pixel_box(hud_ocr.DESKTOP_PROFILE["shop_price"][0], (1280, 720))
        ext = hud_ocr.padded_price_box(p0, 720)
        frame4 = frame3.copy()
        frame4.putpixel((ext[0] + 1, ext[3] - 1), (255, 255, 255))
        err_cached.read(frame4)
        self.assertEqual(calls, 6)

    @unittest.skipUnless(HAS_PIL, "Pillow not installed")
    def test_coderabbit_regressions_min_conf_palette_sparse_text_and_exact_alias(self) -> None:
        from tft_hud_ocr.set19_postprocess import roi_digest

        # 1. Gold >= 1000 aligned cleanly with default path
        big_gold = postprocess_field("gold", "1000", 90, min_confidence=75)
        self.assertEqual(big_gold.status, "observed")
        self.assertEqual(big_gold.value, 1000)

        # 2. Sparse low-contrast dark-mode crop (bg=20, 5% pixels at 60) must NOT be classified empty!
        sparse = Image.new("L", (100, 20), 20)
        for x in range(100):
            sparse.putpixel((x, 10), 60)
        self.assertFalse(is_empty_crop(sparse))

        # 3. Palette change on P-mode image produces distinct roi_digest
        p1 = Image.new("P", (16, 16), 0)
        p1.putpalette([0, 0, 0] + [255, 255, 255] * 255)
        p2 = Image.new("P", (16, 16), 0)
        p2.putpalette([200, 10, 10] + [255, 255, 255] * 255)
        self.assertNotEqual(roi_digest(p1), roi_digest(p2))

        # 4. Exact alias ending in digit matches BEFORE edge-digit stripping
        custom_lex = Set19Lexicon.from_json_dict({
            "champions": [
                {"id": "syndra", "name": "Syndra", "cost": 2},
                {"id": "syndra-two", "name": "Syndra2", "cost": 3},
            ]
        })
        self.assertEqual(disambiguate_champion("Syndra2", custom_lex).champion_id, "syndra-two")

        # 5. --min-confidence applies consistently to stage and shop predictions
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            crops_dir = root / "crops"
            crops_dir.mkdir()
            s_bytes = b"stage-raw"
            h_bytes = b"shop-raw"
            ds = hashlib.sha256(s_bytes).hexdigest()
            dh = hashlib.sha256(h_bytes).hexdigest()
            fn_s = f"{ds}-stage-000001.png"
            fn_h = f"{dh}-shop_slot_1-000001.png"
            (crops_dir / fn_s).write_bytes(s_bytes)
            (crops_dir / fn_h).write_bytes(h_bytes)
            m_path = root / "m.json"
            t_path = root / "t.json"
            out_path = root / "obs.json"
            m_path.write_text(json.dumps({
                "split": "ocr-crops",
                "evidence_kind": "real",
                "entries": [
                    {"file_name": fn_s, "sha256": ds, "split": "ocr-crops", "evidence_kind": "real"},
                    {"file_name": fn_h, "sha256": dh, "split": "ocr-crops", "evidence_kind": "real"},
                ],
            }), encoding="utf-8")
            t_path.write_text(json.dumps({
                ds: {"field": "stage", "crop_status": "observed", "value": "2-3"},
                dh: {"field": "shop_slot_1", "crop_status": "observed", "value": "Syndra"},
            }), encoding="utf-8")

            def fake_run(cmd, **_kwargs):
                name = Path(cmd[1]).name
                text = "2-3" if name == fn_s else "Syndra"
                conf = "79.0" if name == fn_s else "80.0"
                tsv = f"level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n5\t1\t1\t1\t1\t1\t1\t1\t10\t10\t{conf}\t{text}\n"
                return subprocess.CompletedProcess(cmd, 0, stdout=tsv.encode("utf-8"))

            with mock.patch.object(subprocess, "run", side_effect=fake_run):
                rc = scorer.main([
                    "--crops-manifest", str(m_path),
                    "--crops-dir", str(crops_dir),
                    "--ground-truth", str(t_path),
                    "--out-observations", str(out_path),
                    "--min-confidence", "80",
                    "--lexicon", str(DEFAULT_LEXICON_PATH),
                ])
            self.assertEqual(rc, 0)
            obs = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertEqual(obs[ds], {"confidence": 79, "correct": False})
            self.assertEqual(obs[dh], {"confidence": 80, "correct": True})

    @unittest.skipUnless(HAS_PIL, "Pillow not installed")
    def test_cached_hud_reader_read_crops_caching(self) -> None:
        calls = 0

        class CropReader:
            profile = hud_ocr.DESKTOP_PROFILE

            def hud_boxes(self):
                return [
                    self.profile["gold"],
                    self.profile["level"],
                    *self.profile["shop"],
                    *self.profile["shop_price"],
                ]

            def read_crops(self, im, boxes):
                nonlocal calls
                calls += 1
                if calls == 2:
                    return {"hudDetected": True, "gold": None, "level": 6, "shopOptionOcrError": "transient"}
                return {"hudDetected": True, "gold": 30 + calls, "level": 6, "shop": None, "shopSlots": [None] * 5}

        raw = CropReader()
        cached = CachedHudReader(raw)
        frame = Image.new("RGB", (1280, 720), (15, 18, 26))
        boxes = [hud_ocr.pixel_box(b, frame.size) for b in raw.hud_boxes()]

        out1 = cached.read_crops(frame, boxes)
        out2 = cached.read_crops(frame, boxes)
        self.assertEqual(calls, 1)
        self.assertEqual(out1, out2)
        self.assertEqual(cached.stats()["hits"], 1)

        # Mutate gold box -> triggers transient error (call 2), which must NOT be cached.
        frame_err = frame.copy()
        frame_err.putpixel((boxes[0][0] + 1, boxes[0][1] + 1), (200, 180, 20))
        err_out = cached.read_crops(frame_err, boxes)
        self.assertIn("shopOptionOcrError", err_out)
        rec_out = cached.read_crops(frame_err, boxes)
        self.assertNotIn("shopOptionOcrError", rec_out)
        self.assertEqual(calls, 3)

        # Force refresh bypasses cached crops result.
        forced = cached.read_crops(frame_err, boxes, force_refresh=True)
        self.assertEqual(calls, 4)
        self.assertEqual(forced["gold"], 34)

    @unittest.skipUnless(HAS_PIL, "Pillow not installed")
    def test_all_unknown_early_return_preserves_price_ocr_error_and_bypasses_cache(self) -> None:
        reader = hud_ocr.HudReader()
        self.addCleanup(reader.close)
        cached = CachedHudReader(reader)
        frame = Image.new("RGB", (1280, 720), "#101c2b")
        all_unknown_rows = [("", 0)] * 8
        price_calls = 0

        def fail_once_then_ok(_crops):
            nonlocal price_calls
            price_calls += 1
            if price_calls == 1:
                raise OSError("transient tesseract failure")
            return [2] * 5

        with mock.patch.object(reader, "recognize", return_value=all_unknown_rows), \
                mock.patch.object(reader, "read_prices", side_effect=fail_once_then_ok):
            # Simulate active shop brightness so price_job launches and raises OSError.
            bright_frame = frame.copy()
            shop_box = hud_ocr.pixel_box(reader.profile["shop"][0], bright_frame.size)
            for dx in range(10):
                for dy in range(10):
                    bright_frame.putpixel((shop_box[0] + dx, shop_box[1] + dy), (255, 255, 255))
            first = cached.read(bright_frame)
            self.assertIn("priceOcrError", first)
            second = cached.read(bright_frame)
            self.assertNotIn("priceOcrError", second)
            self.assertEqual(price_calls, 2)

    @unittest.skipUnless(HAS_PIL, "Pillow not installed")
    def test_set19_profile_loads_and_result_reports_confidences_and_level_alternatives(self) -> None:
        profile_path = Path(__file__).resolve().parents[1] / "profiles" / "set19-1080p.json"
        self.assertTrue(profile_path.is_file(), f"Missing Set 19 profile: {profile_path}")
        reader = hud_ocr.HudReader(profile=profile_path, min_confidence=60)
        self.addCleanup(reader.close)
        self.assertIn("Lvl.", reader.profile["level_labels"])

        frame = Image.new("RGB", (1920, 1080), "#101c2b")
        rows_9 = [
            ("45", 95.5),
            ("Lvl. 6", 39.4),
            ("", 0),
            ("", 0),
            ("", 0),
            ("", 0),
            ("", 0),
            ("Lvl. 6", 45.0),
            ("Lvl. 6", 94.2),
        ]
        with mock.patch.object(reader, "recognize", return_value=rows_9):
            res = reader.read(frame)
        self.assertTrue(res["hudDetected"])
        self.assertEqual((res["gold"], res["level"]), (45, 6))
        # Noisy-OR across three agreeing level rows: 100 * (1 - 0.606 * 0.550 * 0.058) = 98.1
        self.assertEqual(res["confidences"], {"gold": 95.5, "level": 98.1})
        self.assertEqual(res["levelAlternatives"], [{"text": "Lvl. 6", "confidence": 94.2}])

        rows_single_level = [
            ("45", 95.5),
            ("Lvl. 6", 94.2),
            ("", 0),
            ("", 0),
            ("", 0),
            ("", 0),
            ("", 0),
            ("", 0),
            ("", 0),
        ]
        with mock.patch.object(reader, "recognize", return_value=rows_single_level):
            single = reader.read(frame)
        self.assertEqual(single["confidences"], {"gold": 95.5, "level": 94.2})

        rows_disagree = [
            ("45", 95.5),
            ("Lvl. 6", 40.0),
            ("Katarina", 95.0),
            ("Nasus", 95.0),
            ("", 0),
            ("", 0),
            ("", 0),
            ("Lvl. 7", 55.0),
            ("", 0),
        ]
        with mock.patch.object(reader, "recognize", return_value=rows_disagree):
            disagree = reader.read(frame)
        self.assertTrue(disagree["hudDetected"])
        self.assertIsNone(disagree["level"])
        self.assertEqual(disagree["confidences"], {"gold": 95.5, "level": None})

        rows_undetected = [("", 0), ("Lvl. 6", 94.2), ("", 0), ("", 0), ("", 0), ("", 0), ("", 0), ("", 0), ("", 0)]
        with mock.patch.object(reader, "recognize", return_value=rows_undetected):
            undet = reader.read(frame)
        self.assertFalse(undet["hudDetected"])
        self.assertEqual(undet["confidences"], {"gold": None, "level": None})

    def test_set19_lv_labels_and_desktop_fallback_profile(self):
        profile_path = Path(__file__).resolve().parents[1] / "profiles" / "set19-1080p.json"
        reader = hud_ocr.HudReader(profile=profile_path, min_confidence=60)
        self.addCleanup(reader.close)

        for label in ("Lv4", "Lv. 4", "Lvl. 6"):
            self.assertIsNotNone(reader.level_number(label), f"Expected level_number({label!r}) to parse")
        self.assertEqual(reader.read_level([("Lv4", 90.0), ("", 0), ("Lv4", 92.0)]), 4)
        self.assertIsNotNone(reader.fallback_profile)

        default_reader = hud_ocr.HudReader(profile=None, min_confidence=60)
        self.addCleanup(default_reader.close)
        self.assertIsNone(default_reader.fallback_profile)

        frame = Image.new("RGB", (1920, 1080), "#101c2b")
        rows_miss = [("", 0)] * 9
        with mock.patch.object(default_reader, "recognize", return_value=rows_miss) as rec_def:
            def_miss = default_reader.read(frame)
        self.assertEqual(rec_def.call_count, 1)
        self.assertFalse(def_miss["hudDetected"])
        rows_hit = [("36", 96.6), ("Lvl. 6", 94.0), ("", 0), ("", 0), ("", 0), ("", 0), ("", 0), ("", 0), ("Lvl. 6", 90.0)]
        with mock.patch.object(reader, "recognize", side_effect=[rows_miss, rows_hit]) as rec:
            fb_res = reader.read(frame)
        self.assertEqual(rec.call_count, 2)
        self.assertTrue(fb_res["hudDetected"])
        self.assertEqual((fb_res["gold"], fb_res["level"]), (36, 6))
        self.assertEqual(fb_res["confidences"], {"gold": 96.6, "level": 99.4})

        with mock.patch.object(reader, "recognize", side_effect=[rows_miss, rows_miss]) as rec_miss:
            both_miss = reader.read(frame)
        self.assertEqual(rec_miss.call_count, 2)
        self.assertFalse(both_miss["hudDetected"])
        self.assertIsNone(both_miss["gold"])
        self.assertIsNone(both_miss["level"])
        self.assertEqual(both_miss["confidences"], {"gold": None, "level": None})

    def test_set19_catalog_profile_and_path_validation(self):
        profile_path = Path(__file__).resolve().parents[1] / "profiles" / "set19-1080p.json"
        reader = hud_ocr.HudReader(profile=profile_path, min_confidence=60)
        self.addCleanup(reader.close)
        self.assertIn("katarina", reader.roster)
        self.assertIn("nasus", reader.roster)

        frame = Image.new("RGB", (1920, 1080), "#101c2b")
        rows_shop_and_level = [
            ("", 0),
            ("Lvl. 6", 88.6),
            ("Katarina", 96.4),
            ("Nasus", 92.4),
            ("", 0),
            ("", 0),
            ("", 0),
            ("", 0),
            ("Lvl. 6", 87.4),
        ]
        with mock.patch.object(
            reader,
            "recognize",
            side_effect=lambda sheet, count, **kw: rows_shop_and_level[:count] if count == len(rows_shop_and_level) else [("", 0)] * count,
        ):
            res = reader.read(frame)
        self.assertTrue(res["hudDetected"])
        self.assertIsNone(res["gold"])
        self.assertEqual(res["level"], 6)
        self.assertIsNone(res["confidences"]["gold"])
        self.assertIsNotNone(res["confidences"]["level"])

        default_reader = hud_ocr.HudReader(profile=None, min_confidence=60)
        self.addCleanup(default_reader.close)
        self.assertNotIn("katarina", default_reader.roster)
        self.assertIn("ornn", default_reader.roster)

        with tempfile.TemporaryDirectory() as tmp_dir:
            bad_profile = Path(tmp_dir) / "bad.json"
            bad_profile.write_text(json.dumps({"catalog": "../evil.json"}), encoding="utf-8")
            with self.assertRaises(ValueError):
                hud_ocr.HudReader(profile=bad_profile)

    def test_grayscale_titles_require_corroboration(self):
        profile = Path(__file__).resolve().parents[1] / "profiles/set19-1080p.json"
        reader = hud_ocr.HudReader(profile=profile)
        self.addCleanup(reader.close)
        frame = Image.new("RGB", (20, 10), "black")
        frame.putpixel((5, 5), (255, 255, 255))
        boxes = [(0, 0, 20, 10)] * 7
        rows = [("", 0)] * 7
        rows[5] = ("Kayn", 90)
        slots = [None] * 5
        reads = [("Yorick", 90), ("Yorick", 92), ("Ziggs", 60), ("Ziggs", 95),
                 ("Kayn", 98), ("Yorick", 96), ("Ziggs", 90), ("Ziggs", 90),
                 ("unlisted", 99), ("unlisted", 99)]
        with mock.patch.object(reader, "recognize", return_value=reads):
            reader.retry_grayscale_titles(frame, boxes, rows, slots)
        self.assertEqual([slot and slot["id"] for slot in slots], ["yorick", None, None, None, None])

    def test_level_punctuation_trimming_and_visible_level_retry_confidence(self):
        profile_path = Path(__file__).resolve().parents[1] / "profiles" / "set19-1080p.json"
        reader = hud_ocr.HudReader(profile=profile_path, min_confidence=60)
        self.addCleanup(reader.close)

        self.assertEqual(reader.level_number("Lvl. 6."), 6)
        self.assertEqual(reader.level_number("| Lvl. 8"), 8)
        self.assertEqual(reader.level_number("'Lv. 4,"), 4)
        for bad in ("8/20", "0/36", "6", "Lvl. 13"):
            self.assertIsNone(reader.level_number(bad), f"Expected level_number({bad!r}) to return None")

        frame = Image.new("RGB", (1920, 1080), "#101c2b")
        rows_empty_level = [
            ("45", 95.5),
            ("", 0),
            ("Katarina", 96.4),
            ("Nasus", 92.4),
            ("", 0),
            ("", 0),
            ("", 0),
            ("", 0),
            ("", 0),
        ]
        # Path 1: patched retry_visible_level fallback confidence >= 75.0
        with (
            mock.patch.object(reader, "recognize", return_value=rows_empty_level),
            mock.patch.object(reader, "retry_visible_level", return_value=6) as ret_lvl,
        ):
            res_patched = reader.read(frame)
        self.assertEqual(ret_lvl.call_count, 1)
        self.assertTrue(res_patched["hudDetected"])
        self.assertEqual((res_patched["gold"], res_patched["level"]), (45, 6))
        self.assertIsNotNone(res_patched["confidences"]["level"])
        self.assertGreaterEqual(res_patched["confidences"]["level"], 75.0)

        # Path 2: end-to-end retry_visible_level via _level_retry_rows
        tile = Image.new("L", (40, 20), 0)
        with (
            mock.patch.object(hud_ocr, "tight_text_tiles", return_value=[tile, tile]),
            mock.patch.object(
                reader,
                "recognize",
                side_effect=[rows_empty_level, [("Lvl. 6", 86.0), ("Lvl. 6", 90.0)]],
            ),
        ):
            res_e2e = reader.read(frame)
        self.assertTrue(res_e2e["hudDetected"])
        self.assertEqual((res_e2e["gold"], res_e2e["level"]), (45, 6))
        self.assertIsNotNone(res_e2e["confidences"]["level"])
        self.assertGreaterEqual(res_e2e["confidences"]["level"], 75.0)

    def test_recover_level_unanimous_positive_consensus_and_noisy_or(self):
        profile_path = Path(__file__).resolve().parents[1] / "profiles" / "set19-1080p.json"
        reader = hud_ocr.HudReader(profile=profile_path, min_confidence=60)
        self.addCleanup(reader.close)

        primary = [("Lvl. 5", 18.0), ("Lvl. 5", 39.6), ("Lvl. 5", 14.8)]
        self.assertEqual(reader.recover_level(primary, []), 5)
        self.assertIsNone(reader.recover_level([("Lvl. 5", 18.0), ("Lvl. 5", 39.6)], []))
        self.assertIsNone(reader.recover_level([("Lvl. 5", 18.0), ("Lvl. 5", 20.0), ("Lvl. 5", 24.9)], []))
        self.assertIsNone(reader.recover_level([("Lvl. 5", 18.0), ("Lvl. 5", 39.6), ("Lvl. 6", 14.8)], []))

        rows = [
            ("29", 94.7),
            ("Lvl. 5", 18.0),
            ("", 0),
            ("", 0),
            ("", 0),
            ("", 0),
            ("", 0),
            ("Lvl. 5", 39.6),
            ("Lvl. 5", 14.8),
        ]
        res = reader.result(rows, 29, 5, [None] * 5, gold_confidence=94.7, extra_level_rows=[("Lvl. 5", 20.0)])
        # 100 * (1 - 0.820 * 0.604 * 0.852 * 0.800) = 66.2
        self.assertEqual(res["confidences"], {"gold": 94.7, "level": 66.2})

    def test_corroborated_coin_rim_gold_retry(self):
        profile_path = Path(__file__).resolve().parents[1] / "profiles" / "set19-1080p.json"
        reader = hud_ocr.HudReader(profile=profile_path, min_confidence=60)
        self.addCleanup(reader.close)

        region = Image.new("RGB", (40, 28), "#101c2b")
        primary = ("‘0", 44.4)
        key = (id(region), id(primary), True)
        with (
            mock.patch.object(reader, "recognize", return_value=[("", 0), ("", 0), ("", 0)]),
            mock.patch.object(reader, "retry_gold_digits", return_value=None),
            mock.patch.object(reader, "read_digit_masks", return_value=[("0", 91.0), ("0", 93.9)]),
        ):
            self.assertEqual(reader.retry_gold(region, primary, corroborated=True), 0)
        self.assertEqual(reader._gold_retry_confs.pop(key, None), 91.0)

        for bad_pair in ([("0", 91.0), ("1", 93.9)], [("0", 84.9), ("0", 93.9)], [("10", 95.0), ("10", 96.0)]):
            with (
                mock.patch.object(reader, "recognize", return_value=[("", 0), ("", 0), ("", 0)]),
                mock.patch.object(reader, "retry_gold_digits", return_value=None),
                mock.patch.object(reader, "read_digit_masks", return_value=bad_pair),
            ):
                self.assertIsNone(reader.retry_gold(region, primary, corroborated=True))
                self.assertIsNone(reader._gold_retry_confs.pop(key, None))


if __name__ == "__main__":
    unittest.main()
