import unittest
from copy import deepcopy
from calibration import REGISTRY, digest, run, regression, distribution


def fixture(xs=(2, 3), ys=(4, 6)):
    data = {"partition": "calibration", "kind": "synthetic", "patch": "mock-1",
            "rows": [{"id": str(i), "raw": x, "label": y, "stats_known": True}
                     for i, (x, y) in enumerate(zip(xs, ys))]}
    plan = {"version": "a24.mock.v1", "partition": "calibration", "kind": "synthetic",
            "patch": "mock-1", "eligible": [r["id"] for r in data["rows"]],
            "seeds": [11, 23, 37], "input_sha256": digest(data),
            "registry_sha256": digest(REGISTRY)}
    return plan, data


def fit(xs=(2, 3), ys=(4, 6)):
    p, d = fixture(xs, ys)
    return run(p, digest(p), lambda: d, p["seeds"])


class CalibrationTests(unittest.TestCase):
    def test_recover_known_synthetic_param(self):
        r = fit()
        self.assertEqual(r["status"], "IDENTIFIED_ON_GRID")
        self.assertEqual(r["selected"], {"rule": "scale", "param": 2})
        self.assertEqual(len(r["model_sha256"]), 64)
        self.assertEqual(r, fit())
        self.assertEqual(r["compared"], 2)
        self.assertEqual(len(r["candidates"]), 11)

    def test_nonidentifiable_flag(self):
        r = fit((2,), (4,))
        self.assertEqual(r["status"], "NONIDENTIFIABLE")
        self.assertIsNone(r["selected"])
        self.assertIsNone(r["model_sha256"])
        self.assertEqual(r["compatible"], [{"rule": "scale", "param": 2}, {"rule": "offset", "param": 2}])
        self.assertEqual(fit((2, 3), ([4, 6], [6, 9]))["status"], "NONIDENTIFIABLE")

    def test_holdout_access_refused(self):
        p, d = fixture()
        p["partition"] = "holdout"
        with self.assertRaises(PermissionError):
            run(p, digest(p), lambda: self.fail("reader invoked"), p["seeds"])

    def test_seed_posthoc_refused(self):
        p, d = fixture()
        seal = digest(p)
        with self.assertRaises(PermissionError):
            run(p, seal, lambda: self.fail("reader invoked"), [11, 23])
        p["seeds"] = [42]
        with self.assertRaises(PermissionError):
            run(p, seal, lambda: self.fail("reader invoked"), [42])

    def test_missing_observable_blocks(self):
        p, d = fixture()
        d["rows"][0]["raw"] = None
        p["input_sha256"] = digest(d)
        r = run(p, digest(p), lambda: d, p["seeds"])
        self.assertEqual((r["status"], r["unknown"], r["compared"]), ("BLOCKED", 1, 0))
        self.assertIsNone(r["model_sha256"])
        self.assertEqual(fit((0, 3), (0, 6))["status"], "IDENTIFIED_ON_GRID")

    def test_regression_delta_detected(self):
        p, d = fixture()
        a = run(p, digest(p), lambda: d, p["seeds"])
        b = deepcopy(a)
        b["candidates"][1]["errors"] = [0, 1]
        delta = regression(a, b, {"rule": "scale", "param": 2})
        self.assertEqual(delta, {"mismatch_delta": 1, "first_divergence": "1"})
        self.assertEqual(regression(a, a, a["selected"]), {"mismatch_delta": 0, "first_divergence": None})

    def test_null_distribution(self):
        p, _ = fixture()
        p["seeds"] = list(range(20))
        p["rng_p_bp"] = 5000
        p["rng_sha256"] = digest([[i, i % 2] for i in range(20)])
        seal = digest(p)
        r = distribution(p, seal, [[i, i % 2] for i in range(20)])
        self.assertEqual(r["p_value"], 1.0)
        self.assertEqual(r["brier"], 0.25)
        self.assertLess(r["ci95"][0], 0.5)
        self.assertGreater(r["ci95"][1], 0.5)
        p["rng_sha256"] = digest([[i, 1] for i in range(20)])
        self.assertLess(distribution(p, digest(p), [[i, 1] for i in range(20)])["p_value"], 0.001)
        with self.assertRaises(PermissionError):
            distribution(p, seal, [[i, 1] for i in range(20)])

    def test_registry_changed_refused(self):
        p, d = fixture()
        p["registry_sha256"] = "0" * 64
        with self.assertRaises(PermissionError):
            run(p, digest(p), lambda: self.fail("reader invoked"), p["seeds"])

    def test_evidence_changed_refused(self):
        p, d = fixture()
        d["rows"][0]["label"] = [0, 100]
        with self.assertRaises(PermissionError):
            run(p, digest(p), lambda: d, p["seeds"])

    def test_falsified_not_fitted(self):
        self.assertEqual(fit((2, 3), (100, 200))["status"], "FALSIFIED_ON_GRID")

    def test_invalid_bounds(self):
        with self.assertRaises(ValueError):
            fit((2, 3), ([5, 4], 6))
        with self.assertRaises(ValueError):
            fit((10**20, 3), (4, 6))

    def test_nonindependent_trials_refused(self):
        p, _ = fixture()
        p["rng_p_bp"] = 5000
        rows = [[11, 0], [11, 1], [37, 0]]
        p["rng_sha256"] = digest(rows)
        with self.assertRaises(ValueError):
            distribution(p, digest(p), rows)


if __name__ == "__main__":
    unittest.main()
