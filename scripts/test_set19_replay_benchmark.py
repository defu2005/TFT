import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location("set19_benchmark", Path(__file__).with_name("benchmark-set19-shop-freshness.py"))
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)


def suggestion(frame, emitted, expires=250, gold=1):
    return {"type": "suggestion", "at": {"frame": frame, "pts": 1000 + frame},
            "emittedAtMediaMs": emitted, "validUntilMediaMs": expires,
            "action": "buy", "goldCost": gold, "slot": 1, "unitId": "varus"}


def event(frame=100):
    return {"id": "purchase", "type": "buy", "status": "observed",
            "timing": {"kind": "first_visible", "at": {"frame": frame, "pts": 1000 + frame}},
            "details": {name: {"status": "observed", "value": value} for name, value in
                        {"shop_slot": 1, "price": 1, "identity": {"id": "varus"}}.items()}}


class ReplayBenchmarkTests(unittest.TestCase):
    def score(self, rows):
        return bench.score_action(rows, event(), lambda pts: pts - 1000)

    def test_correct_suggestion_can_end_before_the_purchase(self):
        rows = [suggestion(40, 50),
                {"type": "invalidate", "reason": "state_changed", "suggestionFrame": 40,
                 "emittedAtMediaMs": 80},
                {"type": "abstain", "reason": "bench_vacancy_unobserved",
                 "at": {"frame": 70, "pts": 1070}, "emittedAtMediaMs": 80}]
        score = self.score(rows)
        self.assertTrue(score["correctBeforeEvent"])
        self.assertFalse(score["activeMatch"])
        self.assertEqual(score["endedBy"], "state_changed")

    def test_expired_suggestion_is_not_active_even_if_log_has_no_invalidation(self):
        score = self.score([suggestion(40, 50, expires=99)])
        self.assertTrue(score["correctBeforeEvent"])
        self.assertFalse(score["activeMatch"])
        self.assertEqual(score["endedBy"], "state_expired")

    def test_wrong_replacement_and_late_old_frame_are_counted_separately(self):
        score = self.score([suggestion(40, 50), suggestion(60, 70, gold=2), suggestion(90, 100)])
        self.assertTrue(score["correctBeforeEvent"])
        self.assertFalse(score["activeMatch"])
        self.assertEqual(score["endedBy"], "replaced")
        self.assertEqual(score["oldSuggestions"], 1)

    def test_refresh_extends_activity_without_becoming_a_new_suggestion(self):
        original = suggestion(40, 50, expires=85)
        refresh = {"type": "suggestionRefresh", "at": {"frame": 65, "pts": 1065}, "suggestionFrame": 40,
                   "validUntilMediaMs": 140, "emittedAtMediaMs": 75}
        score = self.score([original, refresh])
        self.assertTrue(score["activeMatch"])
        self.assertEqual(score["oldSuggestions"], 0)
        self.assertEqual(original["validUntilMediaMs"], 85)

    def test_bench_occlusion_only_requires_a_withdrawal_for_active_advice(self):
        case = bench.Case("test.mp4", "profile.json", "fixture", actions=(), bench_occlusions=("tooltip",))
        tooltip = {"id": "tooltip", "type": "ui_change", "oldSuggestions": 0,
                   "activeAtOcclusion": False, "abstain": {"reason": "bench_vacancy_unobserved"}}
        self.assertEqual(bench.grade(case, {"events": [tooltip], "coverEvents": [], "ocrResults": 1}, [])["status"], "passed")
        tooltip["activeAtOcclusion"] = True
        self.assertEqual(bench.grade(case, {"events": [tooltip], "coverEvents": [], "ocrResults": 1}, [])["status"], "regression")

    def test_matching_active_suggestion(self):
        self.assertTrue(self.score([suggestion(40, 50)])["activeMatch"])

    def test_xp_scores_price_and_activity_without_a_shop_slot(self):
        purchase = {**event(), "type": "buy_xp", "details": {"price": {"status": "observed", "value": 4}}}
        row = {**suggestion(40, 50), "action": "xp", "goldCost": 4}
        result = bench.score_action([row], purchase, lambda pts: pts - 1000)
        self.assertEqual(result["expected"], {"action": "xp", "goldCost": 4})
        self.assertTrue(result["activeMatch"])

    def test_missing_and_truncated_logs_do_not_score_as_zero(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "run.jsonl"
            with self.assertRaises(bench.BenchmarkError) as missing:
                bench.read_trace(path, {})
            self.assertEqual(missing.exception.status, "insufficient_data")
            path.write_text('{"type":"playbackStart"}\n{"type":')
            with self.assertRaises(bench.BenchmarkError) as truncated:
                bench.read_trace(path, {})
            self.assertEqual(truncated.exception.status, "execution_error")

    def test_wrong_source_time_base_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "run.jsonl"
            path.write_text('{"type":"playbackStart","timeBase":[1,1000],"firstPts":1000}\n')
            with self.assertRaises(bench.BenchmarkError):
                bench.read_trace(path, {"time_base": [1, 90000], "first_pts": 1000})

    def test_missing_media_has_its_own_status(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(bench.BenchmarkError) as missing:
                bench.verify_media(bench.CASES["paid"], Path(directory) / "paid.mp4", {})
            self.assertEqual(missing.exception.status, "missing_media")

    def test_wrong_media_hash_is_distinct_from_missing_media(self):
        labels = {"schema_version": "tft.vod.input.v1", "data_kind": "vod",
                  "source": {"media_sha256": "0" * 64}}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "paid.mp4"
            path.write_bytes(b"unrelated content")
            with self.assertRaises(bench.BenchmarkError) as mismatch:
                bench.verify_media(bench.CASES["paid"], path, labels)
            self.assertEqual(mismatch.exception.status, "media_hash_mismatch")

    def test_manifest_can_add_xp_without_overriding_old_cases(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cases.json"
            path.write_text(json.dumps({"xp": {"video": "xp.mp4", "profile": "profile.json",
                                              "fixture": "set19-live-xp", "actions": ["buy_xp"]}}))
            cases = bench.load_cases(path)
            self.assertEqual(cases["xp"].actions, ["buy_xp"])
            self.assertEqual(cases["paid"], bench.CASES["paid"])

    def test_incomplete_coverage_cannot_pass(self):
        case = bench.Case("test.mp4", "test.json", "test", actions=())
        score = bench.grade(case, {"events": [], "coverEvents": [], "ocrResults": 1, "readerSkipped": 0,
                                   "sampleCoverage": {"received": 1, "scheduled": 2}}, [])
        self.assertEqual(score["status"], "insufficient_data")

    def test_comparison_requires_matching_inputs(self):
        before = {"inputs": {"stride": 6}, "runs": []}
        after = {"inputs": {"stride": 15}, "runs": []}
        with self.assertRaisesRegex(ValueError, "inputs"):
            bench.compare_reports(before, after)

    def test_compare_reports_functional_regression(self):
        methods = {"case": "paid", "status": "passed", "imageToSuggestionP95Ms": 60}
        before = {"inputs": {"stride": 6}, "runs": [methods]}
        after = {"inputs": {"stride": 6}, "runs": [{**methods, "status": "regression"}]}
        self.assertEqual(bench.compare_reports(before, after)["status"], "regression")
