"""Tests for Colab Pro finite GPU budget guard and CPU dedup."""

from __future__ import annotations

import ast
import json
import pathlib
import subprocess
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


    def test_calibration_cli_dry_run(self) -> None:
        entry = {"split": "calibration", "evidence_kind": "real", "sha256": "a" * 64}
        cases = (
            ("calibration", {"entries": [entry, entry]}, 0, "1 unique calibration entries"),
            ("holdout", [{**entry, "split": "holdout-sealed"}], 1, "holdout-sealed"),
            ("mixed", [entry, {**entry, "evidence_kind": "synthetic"}], 1, "mixes evidence_kind"),
        )
        with tempfile.TemporaryDirectory() as tmp:
            manifest = pathlib.Path(tmp) / "manifest.json"
            checkpoints = pathlib.Path(tmp) / "checkpoints"
            for name, payload, status, message in cases:
                with self.subTest(name=name):
                    manifest.write_text(json.dumps(payload), encoding="utf-8")
                    result = subprocess.run(
                        [
                            sys.executable, str(PKG_ROOT / "colab_calibrate_set19.py"),
                            "--manifest", str(manifest),
                            "--checkpoint-dir", str(checkpoints),
                            "--dry-run", "--no-disconnect",
                        ],
                        capture_output=True,
                        text=True,
                    )
                    self.assertEqual(result.returncode, status, result.stderr)
                    self.assertIn(message, result.stdout + result.stderr)
                    self.assertFalse(checkpoints.exists())

    def test_calibration_cli_checkpoints_labeled_batches(self) -> None:
        entries = [
            {"split": "calibration", "evidence_kind": "real", "sha256": "a" * 64,
             "confidence": 45, "correct": False},
            {"split": "calibration", "evidence_kind": "real", "sha256": "b" * 64,
             "confidence": 85, "correct": True},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            manifest = pathlib.Path(tmp) / "manifest.json"
            manifest.write_text(json.dumps(entries), encoding="utf-8")
            checkpoints = pathlib.Path(tmp) / "checkpoints"
            result = subprocess.run(
                [
                    sys.executable, str(PKG_ROOT / "colab_calibrate_set19.py"),
                    "--manifest", str(manifest), "--checkpoint-dir", str(checkpoints),
                    "--batch-size", "1", "--no-disconnect",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(sorted(path.name for path in checkpoints.iterdir()), [
                "ckpt-batch-1.json", "ckpt-batch-2.json",
            ])
            checkpoint = json.loads((checkpoints / "ckpt-batch-2.json").read_text(encoding="utf-8"))
            self.assertEqual(checkpoint["max_gpu_minutes"], 25)
            self.assertEqual(checkpoint["metrics"]["processed_entries"], 2)
            self.assertEqual(checkpoint["metrics"]["confidence_threshold"], 85)

    def test_calibration_notebook_format_and_runtime_cleanup(self) -> None:
        notebook = json.loads((PKG_ROOT / "colab_calibrate_set19.ipynb").read_text(encoding="utf-8"))
        self.assertGreaterEqual(notebook["nbformat"], 4)
        all_source = "\n".join("".join(cell["source"]) for cell in notebook["cells"])
        code = "\n".join(
            "".join(cell["source"]) for cell in notebook["cells"] if cell["cell_type"] == "code"
        )
        self.assertIn("GpuBudgetGuard", all_source)
        tree = ast.parse(code)
        self.assertTrue(any(
            isinstance(node, ast.Try)
            and any(
                isinstance(stmt, ast.Expr)
                and isinstance(stmt.value, ast.Call)
                and ast.unparse(stmt.value.func) in {"auto_disconnect_colab", "runtime.unassign"}
                for stmt in node.finalbody
            )
            for node in ast.walk(tree)
        ))


if __name__ == "__main__":
    unittest.main()
