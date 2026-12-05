"""Tests for Colab Pro finite GPU budget guard and CPU dedup."""

from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest

PKG_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(PKG_ROOT))

from tft_hud_ocr.colab_budget import GpuBudgetGuard, PolicyViolationError, auto_disconnect_colab  # noqa: E402


class ColabBudgetGuardTests(unittest.TestCase):
    def test_rejects_holdout_sealed_and_mixed_synthetic_real(self) -> None:
        with self.assertRaises(PolicyViolationError):
            GpuBudgetGuard.prepare_calibration_entries([
                {"split": "holdout-sealed", "evidence_kind": "real", "sha256": "a" * 64}
            ])
        with self.assertRaises(PolicyViolationError):
            GpuBudgetGuard.prepare_calibration_entries([
                {"split": "calibration", "evidence_kind": "real", "sha256": "a" * 64},
                {"split": "calibration", "evidence_kind": "synthetic", "sha256": "b" * 64},
            ])

    def test_cpu_sha256_deduplication_and_budget_stop_checkpoint(self) -> None:
        deduped = GpuBudgetGuard.prepare_calibration_entries([
            {"split": "calibration", "evidence_kind": "real", "sha256": "a" * 64, "crop": "1.png"},
            {"split": "calibration", "evidence_kind": "real", "sha256": "a" * 64, "crop": "dup.png"},
            {"split": "calibration", "evidence_kind": "real", "sha256": "b" * 64, "crop": "2.png"},
        ])
        self.assertEqual(len(deduped), 2)

        t = [100.0]
        guard = GpuBudgetGuard(max_gpu_minutes=5.0, checkpoint_every_batches=2, clock=lambda: t[0])
        guard.start()
        self.assertFalse(guard.should_stop())
        t[0] += 360.0  # 6 minutes > 5.0
        self.assertTrue(guard.should_stop())

        with tempfile.TemporaryDirectory() as tmp:
            ckpt = guard.checkpoint_if_due(1, pathlib.Path(tmp), {"acc": 0.91})
            self.assertIsNotNone(ckpt)
            doc = json.loads(ckpt.read_text(encoding="utf-8"))
            self.assertTrue(doc["stopped_on_budget"])
        self.assertFalse(auto_disconnect_colab())


if __name__ == "__main__":
    unittest.main()
