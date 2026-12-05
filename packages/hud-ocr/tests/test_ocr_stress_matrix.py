"""Deterministic stress tests for HUD OCR geometry, telemetry, and calibration."""

from collections import Counter
from contextlib import redirect_stdout
from fractions import Fraction
import hashlib
from io import StringIO
from itertools import chain, product, repeat
import json
from pathlib import Path
import sys
import tempfile
from types import ModuleType
import unittest
from unittest.mock import Mock, patch

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))

import colab_calibrate_set19 as calibration  # noqa: E402
from tft_hud_ocr.colab_budget import GpuBudgetGuard, PolicyViolationError  # noqa: E402

try:
    from PIL import Image
    from tft_hud_ocr import hud_ocr
except ModuleNotFoundError as exc:
    if not exc.name or exc.name.split(".")[0] != "PIL":
        raise
    HAS_PIL = False
else:
    HAS_PIL = True


RESOLUTIONS = ((1280, 720), (1920, 1080), (2560, 1440), (3840, 2160))


def desktop_boxes():
    profile = hud_ocr.DESKTOP_PROFILE
    return {
        "gold": [profile["gold"]],
        "level": [profile["level"]],
        "shop": profile["shop"],
        "shop_price": profile["shop_price"],
    }


def calibration_entry(content, **fields):
    return {
        "split": "calibration",
        "evidence_kind": "real",
        "sha256": hashlib.sha256(content).hexdigest(),
        **fields,
    }


@unittest.skipUnless(HAS_PIL, "Pillow not installed")
class TestRoiResolutionScalingAndNonOverlap(unittest.TestCase):
    def test_desktop_boxes_are_bounded_and_nonoverlapping_at_each_resolution(self):
        boxes = desktop_boxes()
        self.assertEqual(len(boxes["shop"]), 5)
        self.assertEqual(len(boxes["shop_price"]), 5)

        for width, height in RESOLUTIONS:
            size = (width, height)
            pixels = {
                name: [hud_ocr.pixel_box(box, size) for box in group]
                for name, group in boxes.items()
            }
            for name, group in pixels.items():
                for index, (x0, y0, x1, y1) in enumerate(group):
                    with self.subTest(size=size, field=name, index=index):
                        self.assertTrue(0 <= x0 < x1 <= width, (x0, x1))
                        self.assertTrue(0 <= y0 < y1 <= height, (y0, y1))
            for index, (left, right) in enumerate(zip(pixels["shop"], pixels["shop"][1:])):
                with self.subTest(size=size, adjacent_slots=(index, index + 1)):
                    self.assertLessEqual(left[2], right[0])

            for (slot_index, slot), (price_index, price) in product(
                enumerate(pixels["shop"]), enumerate(pixels["shop_price"])
            ):
                with self.subTest(size=size, slot=slot_index, price=price_index):
                    self.assertTrue(
                        slot[2] <= price[0] or price[2] <= slot[0]
                        or slot[3] <= price[1] or price[3] <= slot[1],
                        (slot, price),
                    )

    def test_4k_edges_are_exactly_twice_1080p_edges(self):
        for name, group in desktop_boxes().items():
            for index, box in enumerate(group):
                with self.subTest(field=name, index=index):
                    edges_720p = hud_ocr.pixel_box(box, (1280, 720))
                    edges_1080p = hud_ocr.pixel_box(box, (1920, 1080))
                    edges_4k = hud_ocr.pixel_box(box, (3840, 2160))
                    self.assertEqual(edges_4k, tuple(3 * edge for edge in edges_720p))

                    # Doubling a rounded 1080p half-pixel can shift an edge by one pixel.
                    for edge, (actual, edge_1080p) in enumerate(zip(edges_4k, edges_1080p)):
                        with self.subTest(edge=edge):
                            self.assertLessEqual(abs(actual - 2 * edge_1080p), 1)

    def test_load_profile_validates_custom_coordinates_and_counts(self):
        shop = [[left / 100, 0.90, (left + 8) / 100, 1.0] for left in range(10, 60, 10)]
        prices = [[(left + 8) / 100, 0.90, (left + 10) / 100, 0.98]
                  for left in range(10, 60, 10)]
        custom = {
            "gold": [0.4, 0.7, 0.5, 0.8],
            "level": [0.1, 0.7, 0.2, 0.8],
            "shop": shop,
            "shop_price": prices,
            "level_labels": ["Rank"],
        }
        invalid_cases = (
            ("negative edge", {"gold": [-0.01, 0.7, 0.5, 0.8]}, "normalized coordinates"),
            ("edge above one", {"level": [0.1, 0.7, 0.2, 1.01]}, "normalized coordinates"),
            ("zero width", {"gold": [0.4, 0.7, 0.4, 0.8]}, "increasing"),
            ("reversed height", {"shop": [[0.1, 1.0, 0.18, 0.9], *shop[1:]]}, "increasing"),
            ("four shops", {"shop": shop[:-1]}, "five shop boxes"),
            ("six shops", {"shop": [*shop, [0.6, 0.9, 0.68, 1.0]]}, "five shop boxes"),
            ("four prices", {"shop_price": prices[:-1]}, "five shop_price boxes"),
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "profile.json"
            path.write_text(json.dumps(custom), encoding="utf-8")
            self.assertEqual(hud_ocr.load_profile(path), {**hud_ocr.DESKTOP_PROFILE, **custom})
            path.write_text(json.dumps({"shop": shop}), encoding="utf-8")
            self.assertIsNone(hud_ocr.load_profile(path)["shop_price"])

            for case, overrides, message in invalid_cases:
                with self.subTest(case=case):
                    path.write_text(json.dumps({**custom, **overrides}), encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, message):
                        hud_ocr.load_profile(path)


class TestUnknownVsZeroTelemetryPreservation(unittest.TestCase):
    def read_hud(self, mode, *, gold, level, gold_confidence=96, level_confidence=96):
        # Shop evidence corroborates the readable numeric field when the other is occluded.
        words = [
            (0, 0, row * hud_ocr.ROW_HEIGHT, 10, text, score)
            for row, text, score in (
                (0, gold, gold_confidence), (1, level, level_confidence),
                (2, "Akali", 96), (3, "Camille", 96),
            )
            if text is not None
        ]
        native = Mock()
        # Retry pages provide no extra evidence. A missing token produces no OCR word.
        native.words.side_effect = lambda sheet, single_line, digits: [] if single_line else words
        with (
            patch.object(hud_ocr, "native_reader", return_value=native),
            patch.object(hud_ocr, "recognize_cli", side_effect=AssertionError("unexpected OCR CLI")),
            Image.new(mode, (1280, 720)) as image,
        ):
            reader = hud_ocr.HudReader()
            try:
                result = reader.read(image)
            finally:
                reader.close()
        self.assertIs(result["hudDetected"], True)
        self.assertEqual(sum(slot is not None for slot in result["shopSlots"]), 2)
        return result

    @unittest.skipUnless(HAS_PIL, "Pillow not installed")
    def test_high_confidence_gold_zero_survives_as_an_integer(self):
        for mode in ("RGB", "L"):
            with self.subTest(mode=mode):
                result = self.read_hud(mode, gold="0", level="Lvl 4")
                self.assertEqual(result["level"], 4)
                self.assertIs(type(result["gold"]), int)
                self.assertEqual(result["gold"], 0)

    @unittest.skipUnless(HAS_PIL, "Pillow not installed")
    def test_out_of_range_level_zero_is_rejected_while_min_level_one_parses(self):
        for invalid_level in ("Lvl 0", "Lvl 13"):
            with self.subTest(level=invalid_level):
                result = self.read_hud("RGB", gold="8", level=invalid_level)
                self.assertEqual(result["gold"], 8)
                self.assertIsNone(result["level"])

        for expected in (1, 10, 12):
            with self.subTest(level=expected):
                result = self.read_hud("RGB", gold="8", level=f"Lvl {expected}")
                self.assertEqual(result["gold"], 8)
                self.assertIs(type(result["level"]), int)
                self.assertEqual(result["level"], expected)

    @unittest.skipUnless(HAS_PIL, "Pillow not installed")
    def test_unreadable_fields_remain_none_in_a_detected_hud(self):
        cases = (
            ("???", "???", 96),
            ("---", "---", 96),
            ("", "", 96),
            ("   ", "   ", 96),
            (None, None, 0),
            ("O0?", "Lvl O?", 1),
            ("0", "Lvl 4", 1),
        )
        for mode, (gold, level, confidence) in product(("RGB", "L"), cases):
            with self.subTest(mode=mode, field="gold", token=gold, confidence=confidence):
                result = self.read_hud(
                    mode, gold=gold, level="Lvl 6", gold_confidence=confidence,
                )
                self.assertIsNone(result["gold"])
                self.assertEqual(result["level"], 6)
            with self.subTest(mode=mode, field="level", token=level, confidence=confidence):
                result = self.read_hud(
                    mode, gold="8", level=level, level_confidence=confidence,
                )
                self.assertEqual(result["gold"], 8)
                self.assertIsNone(result["level"])

    def test_unlabeled_entries_do_not_enter_either_zero_confidence_bucket(self):
        entries = (
            {},
            {"gold": None, "level": None},
            {"confidence": 0, "correct": False},
            {"confidence": 70, "correct": True},
        )
        observations = [calibration.read_observation(entry) for entry in entries]
        self.assertEqual(observations, [None, None, (0, False), (70, True)])
        self.assertIs(type(observations[2][0]), int)
        self.assertIs(observations[2][1], False)

        guard = GpuBudgetGuard(clock=lambda: 0.0)
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(calibration, "best_threshold", wraps=calibration.best_threshold) as threshold,
        ):
            self.assertEqual(calibration.run_calibration(observations, guard, 4, directory), 4)
            threshold.assert_called_once()
            correct_counts, incorrect_counts = threshold.call_args.args
            self.assertEqual(correct_counts, [int(index == 70) for index in range(101)])
            self.assertEqual(incorrect_counts, [1] + [0] * 100)
            checkpoint = json.loads((Path(directory) / "ckpt-batch-1.json").read_text(encoding="utf-8"))
            self.assertEqual(checkpoint["metrics"]["labeled_entries"], 2)


class TestSha256DedupAndGpuBudgetGuard(unittest.TestCase):
    def test_cpu_dedup_uses_normalized_digest_across_resolutions_in_input_order(self):
        first = calibration_entry(b"canonical gold crop", resolution=RESOLUTIONS[0], crop="gold.png")
        distinct = calibration_entry(b"different gold crop", resolution=RESOLUTIONS[2], crop="gold.png")
        duplicate = {
            **first, "resolution": RESOLUTIONS[1], "crop": "gold-copy.png",
            "sha256": f" {first['sha256'].upper()} ",
        }
        entries = [first, duplicate, distinct, {**first, "resolution": RESOLUTIONS[3]}]
        snapshot = [entry.copy() for entry in entries]
        self.assertEqual(GpuBudgetGuard.prepare_calibration_entries(entries), [first, distinct])
        self.assertEqual(GpuBudgetGuard.prepare_calibration_entries(entries), [first, distinct])
        self.assertEqual(GpuBudgetGuard.prepare_calibration_entries(entries[::-1]), [entries[3], distinct])
        self.assertEqual(entries, snapshot)

    def test_guard_rejects_forbidden_rows_even_if_the_digest_is_already_seen(self):
        valid = calibration_entry(b"shared digest")
        for overrides, message in (
            ({"split": " HOLDOUT_SEALED "}, "holdout-sealed"),
            ({"evidence_kind": "synthetic"}, "mixes evidence_kind"),
            ({"sha256": ""}, "missing sha256"),
        ):
            with self.subTest(overrides=overrides), self.assertRaisesRegex(PolicyViolationError, message):
                GpuBudgetGuard.prepare_calibration_entries([valid, {**valid, **overrides}])

    def test_calibration_manifest_requires_real_evidence_and_promoted_labels(self):
        label = calibration_entry(b"labeled crop", split="labels", verdict="PROMOTE_CANONICAL")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "manifest.json"
            path.write_text(json.dumps([label]), encoding="utf-8")
            self.assertEqual(calibration.load_entries(path), [label])

            for entry, message in (
                ({**label, "evidence_kind": "synthetic"}, "[Ss]ynthetic"),
                ({**label, "split": "holdout-sealed"}, "holdout-sealed"),
                ({**label, "verdict": "HOLD_FOR_REVIEW"}, "PROMOTE_CANONICAL"),
                ({**label, "status": "REJECTED"}, "PROMOTE_CANONICAL"),
                (calibration_entry(b"unapproved crop", split="labels"), "PROMOTE_CANONICAL"),
            ):
                with self.subTest(entry=entry):
                    path.write_text(json.dumps([entry]), encoding="utf-8")
                    with self.assertRaisesRegex(PolicyViolationError, message):
                        calibration.load_entries(path)

    def test_budget_cutoff_persists_partial_batch_before_colab_disconnect(self):
        entries = [
            calibration_entry(bytes([index]), confidence=confidence, correct=correct)
            for index, (confidence, correct) in enumerate(
                ((0, False), (80, True), (90, True), (100, False), (100, True))
            )
        ]
        # Start, batch 1 check, two rows, checkpoint check, batch 2 check, one row.
        # The next row reaches the exact one-minute cutoff.
        clock = Mock(side_effect=chain(repeat(100.0, 7), repeat(160.0)))
        guard = GpuBudgetGuard(max_gpu_minutes=1, checkpoint_every_batches=3, clock=clock)

        with tempfile.TemporaryDirectory() as directory:
            manifest = Path(directory) / "manifest.json"
            manifest.write_text(json.dumps(entries), encoding="utf-8")
            checkpoint_dir = Path(directory) / "checkpoints"
            checkpoint = checkpoint_dir / "ckpt-batch-2.json"
            google = ModuleType("google")
            colab = ModuleType("google.colab")
            runtime = ModuleType("google.colab.runtime")
            persisted_at_disconnect = []
            runtime.unassign = Mock(side_effect=lambda: persisted_at_disconnect.append(
                json.loads(checkpoint.read_text(encoding="utf-8"))
            ))
            google.colab = colab
            colab.runtime = runtime
            modules = {module.__name__: module for module in (google, colab, runtime)}
            output = StringIO()

            with (
                patch.dict(sys.modules, modules),
                patch.object(calibration, "GpuBudgetGuard", wraps=GpuBudgetGuard, return_value=guard) as make_guard,
                redirect_stdout(output),
            ):
                self.assertEqual(calibration.main([
                    "--manifest", str(manifest), "--checkpoint-dir", str(checkpoint_dir),
                    "--max-gpu-minutes", "1", "--batch-size", "2",
                ]), 0)

            make_guard.assert_called_once_with(max_gpu_minutes=1.0)
            runtime.unassign.assert_called_once_with()
            self.assertIn("Processed 3 of 5", output.getvalue())
            self.assertEqual(list(checkpoint_dir.iterdir()), [checkpoint])
            self.assertEqual(persisted_at_disconnect, [{
                "batch_idx": 2,
                "elapsed_gpu_minutes": 1.0,
                "max_gpu_minutes": 1,
                "stopped_on_budget": True,
                "metrics": {
                    "processed_entries": 3, "total_entries": 5, "labeled_entries": 3,
                    "confidence_threshold": 80,
                },
            }])

    def test_merged_shard_histograms_match_single_pass_balanced_accuracy_tie_break(self):
        shards = (
            ((0, False), (40, True)),
            ((60, False), (80, True)),
            ((40, True), (80, True)),
        )
        observations = tuple(chain.from_iterable(shards))
        shard_counts = [Counter(shard) for shard in shards]
        merged_counts = sum(shard_counts, Counter())
        merged_threshold = calibration.best_threshold(
            [merged_counts[(score, True)] for score in range(101)],
            [merged_counts[(score, False)] for score in range(101)],
        )

        # Score the unsharded observations directly with exact class weighting.
        positives = [confidence for confidence, correct in observations if correct]
        negatives = [confidence for confidence, correct in observations if not correct]
        scores = [
            (Fraction(sum(score >= cutoff for score in positives), len(positives))
             + Fraction(sum(score < cutoff for score in negatives), len(negatives))) / 2
            for cutoff in range(101)
        ]
        winners = [cutoff for cutoff, score in enumerate(scores) if score == max(scores)]
        self.assertEqual(winners, [*range(1, 41), *range(61, 81)])
        self.assertEqual(merged_threshold, max(winners))

        with tempfile.TemporaryDirectory() as directory:
            guard = GpuBudgetGuard(clock=lambda: 0.0)
            processed = calibration.run_calibration(observations, guard, len(observations), directory)
            self.assertEqual(processed, len(observations))
            checkpoint = json.loads((Path(directory) / "ckpt-batch-1.json").read_text(encoding="utf-8"))
            self.assertEqual(checkpoint["metrics"]["confidence_threshold"], merged_threshold)


if __name__ == "__main__":
    unittest.main()
