"""Tests for Set 19 checkpoint threshold resolution, unknown!=0 fallback, and runtime config export."""

import json
import math
from pathlib import Path
import sys
import tempfile
import unittest

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))

import apply_calibrated_threshold as wiring  # noqa: E402
from colab_calibrate_set19 import main as colab_main  # noqa: E402


class ApplyCalibratedThresholdTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.ckpt_dir = self.root / "checkpoints"
        self.ckpt_dir.mkdir()

    def _write_ckpt(self, parent: Path, batch: int, metrics: dict) -> Path:
        path = parent / f"ckpt-batch-{batch}.json"
        path.write_text(json.dumps({"metrics": metrics}), encoding="utf-8")
        return path

    def test_discovers_numeric_max_checkpoint_and_ignores_invalid_names(self):
        self._write_ckpt(self.ckpt_dir, 2, {"total_entries": 10, "processed_entries": 10, "labeled_entries": 10, "confidence_threshold": 55})
        ckpt10 = self._write_ckpt(self.ckpt_dir, 10, {"total_entries": 10, "processed_entries": 10, "labeled_entries": 10, "confidence_threshold": 74})
        (self.ckpt_dir / "notes.txt").write_text("ignore", encoding="utf-8")
        (self.ckpt_dir / "ckpt-batch-bad.json").write_text("{}", encoding="utf-8")

        resolved = wiring.load_set19_confidence_threshold(self.ckpt_dir)
        self.assertEqual(resolved.source, "checkpoint")
        self.assertEqual(resolved.threshold, 74)
        self.assertEqual(resolved.checkpoint_path, ckpt10)
        self.assertIsNone(resolved.fallback_reason)

    def test_validates_set19_subdir_discovery_and_rejects_bool_or_malformed(self):
        run_dir = self.ckpt_dir / "set19-abc"
        run_dir.mkdir()
        self._write_ckpt(run_dir, 4, {"total_entries": 16, "processed_entries": 16, "labeled_entries": True, "confidence_threshold": 70})
        res_bool = wiring.load_set19_confidence_threshold(self.ckpt_dir, default_threshold=62)
        self.assertEqual(res_bool.source, "default_fallback")
        self.assertEqual(res_bool.fallback_reason, "schema_invalid")
        self.assertEqual(res_bool.threshold, 62)

        self._write_ckpt(run_dir, 5, {"total_entries": 16, "processed_entries": 16, "labeled_entries": 14, "confidence_threshold": True})
        res_bool_thresh = wiring.load_set19_confidence_threshold(self.ckpt_dir, default_threshold=62)
        self.assertEqual(res_bool_thresh.source, "default_fallback")
        self.assertEqual(res_bool_thresh.fallback_reason, "schema_invalid")

        self._write_ckpt(run_dir, 6, {"total_entries": 16, "processed_entries": 16, "labeled_entries": 14, "confidence_threshold": 101})
        res_oob = wiring.load_set19_confidence_threshold(self.ckpt_dir, default_threshold=62)
        self.assertEqual(res_oob.source, "default_fallback")
        self.assertEqual(res_oob.fallback_reason, "schema_invalid")

    def test_partial_null_and_zero_threshold_fallback_preserving_unknown_nonzero(self):
        self._write_ckpt(self.ckpt_dir, 1, {"total_entries": 20, "processed_entries": 10, "labeled_entries": 10, "confidence_threshold": 70})
        partial = wiring.load_set19_confidence_threshold(self.ckpt_dir, default_threshold=65)
        self.assertEqual(partial.source, "default_fallback")
        self.assertEqual(partial.fallback_reason, "incomplete_checkpoint")
        self.assertEqual(partial.threshold, 65)

        self._write_ckpt(self.ckpt_dir, 2, {"total_entries": 20, "processed_entries": 20, "labeled_entries": 20, "confidence_threshold": None})
        null_res = wiring.load_set19_confidence_threshold(self.ckpt_dir, default_threshold=65)
        self.assertEqual(null_res.source, "default_fallback")
        self.assertEqual(null_res.fallback_reason, "null_threshold")
        self.assertEqual(null_res.threshold, 65)

        self._write_ckpt(self.ckpt_dir, 3, {"total_entries": 20, "processed_entries": 20, "labeled_entries": 20, "confidence_threshold": 0})
        zero_res = wiring.load_set19_confidence_threshold(self.ckpt_dir, default_threshold=65)
        self.assertEqual(zero_res.source, "default_fallback")
        self.assertEqual(zero_res.fallback_reason, "zero_threshold_rejected")
        self.assertEqual(zero_res.threshold, 65)

        missing = wiring.load_set19_confidence_threshold(self.root / "missing", default_threshold=65)
        self.assertEqual(missing.source, "default_fallback")
        self.assertEqual(missing.fallback_reason, "checkpoint_missing")

        with self.assertRaises(ValueError):
            wiring.load_set19_confidence_threshold(self.ckpt_dir, default_threshold=0)

    def test_accept_ocr_prediction_boundaries_and_end_to_end_calibration_export(self):
        manifest = self.root / "calib.json"
        entries = [
            {"sha256": f"{i:064x}", "split": "calibration", "evidence_kind": "real", "confidence": c, "correct": ok}
            for i, (c, ok) in enumerate([(30, False), (55, False), (75, True), (90, True)], start=1)
        ]
        manifest.write_text(json.dumps({"split": "calibration", "evidence_kind": "real", "entries": entries}), encoding="utf-8")
        calib_rc = colab_main([
            "--manifest", str(manifest),
            "--max-gpu-minutes", "10",
            "--checkpoint-dir", str(self.ckpt_dir),
            "--no-disconnect",
        ])
        self.assertEqual(calib_rc, 0)

        out_cfg = self.root / "runtime_threshold.json"
        rc = wiring.main(["--checkpoint-dir", str(self.ckpt_dir), "--out", str(out_cfg)])
        self.assertEqual(rc, 0)

        cfg = json.loads(out_cfg.read_text(encoding="utf-8"))
        self.assertEqual(cfg["source"], "checkpoint")
        self.assertEqual(cfg["evidence_kind"], "real")
        self.assertEqual(cfg["threshold"], 75)

        res = wiring.load_set19_confidence_threshold(self.ckpt_dir)
        self.assertTrue(wiring.accept_ocr_prediction(res.threshold, res))
        self.assertFalse(wiring.accept_ocr_prediction(res.threshold - 0.1, res))
        self.assertFalse(wiring.accept_ocr_prediction(101, res))
        self.assertFalse(wiring.accept_ocr_prediction(10**400, res))
        self.assertFalse(wiring.accept_ocr_prediction(None, res))
        self.assertFalse(wiring.accept_ocr_prediction(math.nan, res))
        self.assertFalse(wiring.accept_ocr_prediction(math.inf, res))
        self.assertFalse(wiring.accept_ocr_prediction(True, res))

    def test_newer_subdir_beats_older_direct_checkpoint_and_rejects_synthetic_or_oob(self):
        import os

        old_direct = self._write_ckpt(
            self.ckpt_dir, 99,
            {"total_entries": 20, "processed_entries": 20, "labeled_entries": 20, "confidence_threshold": 55},
        )
        os.utime(old_direct, ns=(1_000_000_000, 1_000_000_000))

        newer_run = self.ckpt_dir / "set19-latest"
        newer_run.mkdir()
        new_ckpt = self._write_ckpt(
            newer_run, 2,
            {"total_entries": 20, "processed_entries": 20, "labeled_entries": 18, "confidence_threshold": 82, "balanced_accuracy": 0.91},
        )
        os.utime(new_ckpt, ns=(2_000_000_000, 2_000_000_000))
        os.utime(newer_run, ns=(2_000_000_000, 2_000_000_000))

        latest = wiring.load_set19_confidence_threshold(self.ckpt_dir)
        self.assertEqual(latest.source, "checkpoint")
        self.assertEqual(latest.threshold, 82)
        self.assertEqual(latest.checkpoint_path, new_ckpt)

        syn_ckpt = self.root / "syn.json"
        syn_ckpt.write_text(json.dumps({
            "evidence_kind": "synthetic",
            "metrics": {"total_entries": 10, "processed_entries": 10, "labeled_entries": 10, "confidence_threshold": 88},
        }), encoding="utf-8")
        syn_res = wiring.load_set19_confidence_threshold(checkpoint_file=syn_ckpt, default_threshold=64)
        self.assertEqual(syn_res.source, "default_fallback")
        self.assertEqual(syn_res.fallback_reason, "synthetic_or_non_real_rejected")
        self.assertEqual(syn_res.threshold, 64)

        fallback_cfg_path = self.root / "fallback.json"
        fallback_doc = wiring.export_runtime_threshold_config(syn_res, fallback_cfg_path)
        self.assertIsNone(fallback_doc["evidence_kind"])

        oob_bal = self.root / "oob_bal.json"
        oob_bal.write_text(json.dumps({
            "metrics": {"total_entries": 10, "processed_entries": 10, "labeled_entries": 10, "confidence_threshold": 70, "balanced_accuracy": 1.2},
        }), encoding="utf-8")
        self.assertEqual(wiring.load_set19_confidence_threshold(checkpoint_file=oob_bal).fallback_reason, "schema_invalid")

        huge_bal = self.root / "huge_bal.json"
        huge_bal.write_text(json.dumps({
            "metrics": {"total_entries": 10, "processed_entries": 10, "labeled_entries": 10, "confidence_threshold": 70, "balanced_accuracy": 10**400},
        }), encoding="utf-8")
        self.assertEqual(wiring.load_set19_confidence_threshold(checkpoint_file=huge_bal).fallback_reason, "schema_invalid")

        with self.assertRaises(ValueError):
            wiring.load_set19_confidence_threshold(self.ckpt_dir, checkpoint_file=new_ckpt)
        with self.assertRaises(ValueError):
            wiring.export_runtime_threshold_config(latest, Path(""))


if __name__ == "__main__":
    unittest.main()
