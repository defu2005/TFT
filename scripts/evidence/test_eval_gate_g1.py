"""Gate G1 tests for sealed real evidence and telemetry invariants."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class GateG1Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.manifest = self.root / "holdout.json"
        self.predictions = self.root / "predictions.json"
        self.receipt = self.root / "receipt.json"

    def run_gate(self, holdout, predictions, *options):
        self.manifest.write_text(json.dumps({
            "split": "holdout-sealed", "evidence_kind": "real", "entries": holdout,
        }), encoding="utf-8")
        self.predictions.write_text(json.dumps({"predictions": predictions}), encoding="utf-8")
        result = subprocess.run(
            [sys.executable, str(Path(__file__).with_name("eval_gate_g1.py")),
             "--holdout-manifest", str(self.manifest), "--predictions", str(self.predictions),
             "--output", str(self.receipt), *options],
            capture_output=True, text=True,
        )
        receipt = json.loads(self.receipt.read_text(encoding="utf-8")) if self.receipt.exists() else None
        return result, receipt

    def sample(self, index=1, **changes):
        return {"sha256": f"{index:064x}", "split": "holdout-sealed",
                "evidence_kind": "real", "expected": {"gold": None, "level": 4}, **changes}

    def prediction(self, index=1, **changes):
        return {"sha256": f"{index:064x}", "prediction": {"gold": None, "level": 4}, **changes}

    def test_empty_and_too_few_real_samples(self):
        for holdout in ([], [self.sample()]):
            with self.subTest(count=len(holdout)):
                result, receipt = self.run_gate(holdout, [])
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(receipt["decision"], "INSUFFICIENT_REAL_DATA")
                self.assertTrue(receipt["order1_a06_a10_unwired"])
                self.assertEqual(receipt["evidence_kind"], "real")
                self.assertEqual(receipt["sample_count"], len(holdout))

    def test_passing_real_predictions_at_default_minimum(self):
        holdout = [self.sample(i) for i in range(49)]
        predictions = [self.prediction(i) for i in range(49)]
        known_zero = {"gold": 0, "level": {"status": "candidate", "value": 4}}
        holdout.append(self.sample(49, expected=known_zero))
        predictions.append(self.prediction(49, prediction=known_zero))
        result, receipt = self.run_gate(holdout, predictions)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(receipt["decision"], "PASS")
        self.assertEqual(receipt["accuracy"], 1.0)

    def test_rejects_non_holdout_or_synthetic_entries_even_below_minimum(self):
        for bad in (self.sample(2, evidence_kind="synthetic"), self.sample(2, split="calibration")):
            with self.subTest(bad=bad):
                result, receipt = self.run_gate([self.sample(), bad], [])
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual(receipt["decision"], "FAIL")
                self.assertTrue(receipt["order1_a06_a10_unwired"])

    def test_rejects_unknown_coercion_and_candidate_promotion(self):
        cases = (
            (self.sample(), self.prediction(prediction={"gold": 0, "level": 4})),
            (self.sample(status="candidate"), self.prediction(status="verified")),
            (self.sample(status="candidate"),
             self.prediction(prediction={"gold": None, "level": {"status": "verified", "value": 4}})),
            (self.sample(expected={"level": {"status": "candidate", "value": 4}}),
             self.prediction(status="verified")),
            (self.sample(expected={"level": 4, "hudGoldUnknown": True}),
             self.prediction(prediction={"gold": 0, "level": 4})),
            (self.sample(expected={"gold": None, "level": 4}),
             self.prediction(prediction={"gold": None, "level": 0, "hudLevelUnknown": True})),
            (self.sample(expected={"gold": 2, "level": 4}),
             self.prediction(prediction={"gold": 0, "gold_unknown": True, "level": 4})),
            (self.sample(expected={"gold": {"status": "candidate", "value": 2}}),
             self.prediction(prediction={"gold": {"status": "verified", "value": 2}})),
        )
        for holdout, prediction in cases:
            with self.subTest(prediction=prediction):
                result, receipt = self.run_gate([holdout], [prediction], "--min-samples", "1",
                                                "--max-unknown-coercion", "1")
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual(receipt["decision"], "FAIL")
                self.assertTrue(receipt["order1_a06_a10_unwired"])
                self.assertRegex(result.stderr, r"unknown telemetry|candidate telemetry")

    def test_unknown_numeric_coercions_are_counted_across_fields_and_rows(self):
        holdout = [self.sample(expected={"gold": None, "level": None}), self.sample(2)]
        predictions = [
            self.prediction(prediction={"gold": 7, "level": "0", "hudLevelUnknown": True}),
            self.prediction(2, prediction={"gold": "2.5", "level": 4}),
        ]
        result, receipt = self.run_gate(holdout, predictions, "--max-unknown-coercion", "1")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(receipt["decision"], "FAIL")
        self.assertTrue(receipt["order1_a06_a10_unwired"])
        self.assertEqual(receipt["unknown_coercion"], 3)
        self.assertEqual(receipt["max_unknown_coercion"], 1)

    def test_unknown_boolean_mismatch_is_not_numeric_coercion(self):
        result, receipt = self.run_gate(
            [self.sample()], [self.prediction(prediction={"gold": False, "level": 4})],
            "--min-samples", "1",
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(receipt["decision"], "FAIL")
        self.assertEqual(receipt["accuracy"], 0)
        self.assertEqual(receipt["unknown_coercion"], 0)

    def test_candidate_expected_field_blocks_verified_extra_prediction(self):
        result, receipt = self.run_gate(
            [self.sample(expected={"level": {"status": "candidate", "value": 4}})],
            [self.prediction(prediction={
                "level": {"status": "candidate", "value": 4},
                "gold": {"status": "verified", "value": 2},
            })],
            "--min-samples", "1",
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(receipt["decision"], "FAIL")
        self.assertIn("candidate telemetry", result.stderr)

    def test_rejects_conflicting_unknown_flags_and_values(self):
        for telemetry in (
            {"hudGoldUnknown": True},
            {"gold": {"status": "unknown", "value": None}},
            {"gold": None},
        ):
            with self.subTest(telemetry=telemetry):
                result, receipt = self.run_gate(
                    [self.sample(expected={"level": 4})],
                    [self.prediction(gold_unknown=False, prediction={"level": 4, **telemetry})],
                    "--min-samples", "1",
                )
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual(receipt["decision"], "FAIL")
                self.assertIn("conflicting unknown", result.stderr)

    def test_ignores_unknown_flag_with_empty_field_name(self):
        result, receipt = self.run_gate(
            [self.sample(expected={"level": 4, "_unknown": True})],
            [self.prediction(prediction={"level": 4, "_unknown": "ignored"})],
            "--min-samples", "1",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(receipt["decision"], "PASS")

    def test_strict_pass_requires_enough_real_samples(self):
        result, receipt = self.run_gate([self.sample()], [self.prediction()], "--strict-pass")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(receipt["decision"], "INSUFFICIENT_REAL_DATA")
        self.assertTrue(receipt["order1_a06_a10_unwired"])

        result, receipt = self.run_gate(
            [self.sample()], [self.prediction()], "--min-samples", "1", "--strict-pass",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(receipt["decision"], "PASS")

    def test_rejected_run_replaces_prior_pass_receipt(self):
        holdout = [self.sample()]
        _, passing = self.run_gate(holdout, [self.prediction()], "--min-samples", "1")
        self.assertEqual(passing["decision"], "PASS")
        result, receipt = self.run_gate(holdout, [self.prediction(prediction={"gold": 0})])
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(receipt["decision"], "FAIL")
        self.assertTrue(receipt["order1_a06_a10_unwired"])

    def test_low_accuracy_counts_missing_predictions_as_incorrect(self):
        result, receipt = self.run_gate(
            [self.sample(), self.sample(2)], [self.prediction()], "--min-samples", "2",
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(receipt["decision"], "FAIL")
        self.assertEqual(receipt["accuracy"], 0.5)
        self.assertTrue(receipt["order1_a06_a10_unwired"])

    def test_rejects_nested_candidate_to_verified_and_nonfinite_unknown_strings(self):
        result, receipt = self.run_gate(
            [self.sample(expected={"status": "candidate", "level": 4})],
            [self.prediction(prediction={"status": "verified", "level": 4})],
            "--min-samples", "1",
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(receipt["decision"], "FAIL")
        self.assertIn("candidate telemetry", result.stderr)

        for bad in ("nan", "inf", "-Infinity"):
            with self.subTest(bad=bad):
                result, receipt = self.run_gate(
                    [self.sample(expected={"gold": None, "level": 4})],
                    [self.prediction(prediction={"gold": bad, "level": 4})],
                    "--min-samples", "1",
                )
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual(receipt["decision"], "FAIL")
                self.assertEqual(receipt["accuracy"], 0)
                self.assertEqual(receipt["unknown_coercion"], 0)

                result, receipt = self.run_gate(
                    [self.sample(expected={"gold": None, "level": 4})],
                    [self.prediction(prediction={"gold": bad, "hudGoldUnknown": True, "level": 4})],
                    "--min-samples", "1", "--max-unknown-coercion", "1",
                )
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual(receipt["decision"], "FAIL")
                self.assertIn("unknown telemetry", result.stderr)
                self.assertNotIn("unknown_coercion", receipt)


if __name__ == "__main__":
    unittest.main()
