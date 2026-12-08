import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


PACKAGE_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE_ROOT / "scripts"))

from audit_and_clean_digit_templates import (  # noqa: E402
    audit_digit_templates,
    guard_template_path,
    prune_colliding_prototypes,
)


PATCH_DIM = 16 * 24


def patch_with_peak(index: int) -> list[float]:
    values = [0.0] * PATCH_DIM
    values[index] = 1.0
    return values


class AuditDigitTemplatesTests(unittest.TestCase):
    def setUp(self) -> None:
        zero = patch_with_peak(0)
        five_a = patch_with_peak(1)
        five_b = patch_with_peak(2)
        self.payload = {
            "schema": "example",
            "templates": {
                "0": [zero, patch_with_peak(3)],
                "5": [five_a, five_b, zero],
            },
            "counts": {"0": 2, "5": 3},
        }

    def test_detects_and_prunes_zero_prototype_in_five(self) -> None:
        report = audit_digit_templates(self.payload)
        self.assertEqual([(row["digit"], row["index"]) for row in report["flagged"]], [("5", 2)])

        cleaned, prune_report = prune_colliding_prototypes(self.payload)
        self.assertEqual(cleaned["templates"]["0"], self.payload["templates"]["0"])
        self.assertEqual(cleaned["templates"]["5"], self.payload["templates"]["5"][:2])
        self.assertEqual(cleaned["counts"], {"0": 2, "5": 2})
        self.assertEqual(prune_report["flagged_count"], 1)
        self.assertEqual(cleaned["audit_pruned"]["pruned_count"], 1)

    def test_pruning_respects_per_digit_floor(self) -> None:
        payload = {
            "templates": {
                "0": [patch_with_peak(0), patch_with_peak(3)],
                "5": [patch_with_peak(1), patch_with_peak(2), patch_with_peak(0)],
            }
        }
        cleaned, report = prune_colliding_prototypes(payload, min_prototypes_per_digit=3)
        self.assertEqual(len(cleaned["templates"]["5"]), 3)
        self.assertEqual(cleaned["audit_pruned"]["pruned_count"], 0)
        self.assertEqual(report["flagged_count"], 1)

    def test_rejects_sealed_paths_case_insensitively(self) -> None:
        for value in ("models/holdout-sealed.json", "models/HOLDOUT_SEALED.json"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                guard_template_path(value)

    def test_rejects_invalid_thresholds_and_templates_structure(self) -> None:
        for argument in ("cross_class_threshold", "margin"):
            for value in (True, 1, float("nan"), float("inf")):
                with self.subTest(argument=argument, value=value), self.assertRaises(ValueError):
                    audit_digit_templates(self.payload, **{argument: value})
        with self.assertRaises(ValueError):
            audit_digit_templates({"templates": []})
        with self.assertRaises(ValueError):
            audit_digit_templates({"templates": {"5": {"not": "a list"}}})

    def test_cli_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            input_path = root / "input.json"
            output_path = root / "cleaned.json"
            report_path = root / "report.json"
            input_path.write_text(json.dumps(self.payload), encoding="utf-8")

            result = subprocess.run(
                [
                    sys.executable,
                    str(PACKAGE_ROOT / "scripts" / "audit_and_clean_digit_templates.py"),
                    "--input",
                    str(input_path),
                    "--output",
                    str(output_path),
                    "--report",
                    str(report_path),
                ],
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(output_path.read_text(encoding="utf-8"))["counts"]["5"], 2)
            self.assertEqual(json.loads(report_path.read_text(encoding="utf-8"))["flagged_count"], 1)


if __name__ == "__main__":
    unittest.main()
