"""Pillow-only policy and dry-run tests for the Colab Tiny-CNN trainer."""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image

SCRIPT_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from train_tiny_cnn_colab import main, validate_calibration_truth_only  # noqa: E402


class TinyCNNGuardTests(unittest.TestCase):
    def test_rejects_holdout_paths_including_resolved_symlinks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sealed = root / "holdout-sealed"
            sealed.mkdir()
            direct_truth = sealed / "truth.json"
            with self.assertRaises(ValueError):
                validate_calibration_truth_only(direct_truth, [])

            link = root / "calibration-link"
            try:
                link.symlink_to(sealed, target_is_directory=True)
            except (OSError, NotImplementedError):
                return
            with self.assertRaises(ValueError):
                validate_calibration_truth_only(link / "truth.json", [])

    def test_rejects_any_entry_split_containing_holdout(self) -> None:
        with self.assertRaises(ValueError):
            validate_calibration_truth_only(
                "calibration.json", [{"id": "frame-1", "split": "not-holdout-training"}]
            )

    def test_calibration_dry_run_prints_manifest_summary_without_torch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            Image.new("L", (12, 12), 120).save(root / "digit.png")
            truth = root / "truth.json"
            truth.write_text(json.dumps({
                "split": "calibration",
                "entries": [{"id": "digit-7", "split": "calibration",
                             "image_path": "digit.png", "label": 7}],
            }), encoding="utf-8")
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                code = main(["--truth", str(truth), "--dry-run"])
            result = json.loads(output.getvalue())
            self.assertEqual(code, 0)
            self.assertEqual(result["status"], "dry-run")
            self.assertEqual(result["split"], "calibration")
            self.assertEqual(result["entries"], 1)
            self.assertEqual(result["label_counts"], {"7": 1})
            self.assertFalse(result["torch_required"])


if __name__ == "__main__":
    unittest.main()
