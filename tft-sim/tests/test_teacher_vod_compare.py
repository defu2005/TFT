import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import teacher_vod_compare as ab


class CacheTests(unittest.TestCase):
    def test_hit_saves_model_call_and_changing_model_or_prompt_misses(self):
        reply = {"output": {"action":"hold", "alternative":"roll", "switch_if":"HP drops",
                            "evidence_seq":[1]}, "usage":{"input_tokens":100}}
        with tempfile.TemporaryDirectory() as temp, patch.object(ab, "query", return_value=reply) as call:
            cache = Path(temp)
            for model, prompt, hit in [("model", "visible", False), ("model", "visible", True),
                                       ("new", "visible", False), ("model", "changed", False)]:
                self.assertEqual(ab.decision(model, prompt, cache, {1})["cache_hit"], hit)
            self.assertEqual(call.call_count, 3)

    def test_future_citation_is_not_cached(self):
        reply = {"output":{"action":"roll","alternative":"hold","switch_if":"stable","evidence_seq":[9]}}
        with tempfile.TemporaryDirectory() as temp, patch.object(ab,"query",return_value=reply):
            with self.assertRaises(ValueError):
                ab.decision("model","prompt",Path(temp),{1})
            self.assertEqual(list(Path(temp).iterdir()), [])

    def test_cache_only_miss_cannot_call_model(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(ab, "query") as call:
            with self.assertRaises(FileNotFoundError):
                ab.decision("model", "prompt", Path(temp), {1}, cache_only=True)
            call.assert_not_called()

    def test_recorded_pairs_replay_without_inference(self):
        import json
        import hashlib

        root = Path(__file__).resolve().parents[2]
        for name, suffix in [("robin", ""), ("w24", "-segment"), ("robin-rich", "")]:
            raw = (root / f"manifests/evidence/m1-teacher-{name}{suffix}.json").read_bytes()
            report = json.loads((root / f"tft-sim/results/fixed/m1-teacher-{name}-ab.json").read_text("utf8"))
            self.assertEqual(hashlib.sha256(raw).hexdigest(), report["input_sha256"])
            with tempfile.TemporaryDirectory() as temp:
                cache = Path(temp)
                for pair in report["comparisons"]:
                    for mode in ("snapshot", "history"):
                        rec = pair[mode]
                        (cache / (rec["cache_key"] + ".json")).write_text(
                            json.dumps({"output": rec["output"]}), encoding="utf8")
                replay = ab.compare(json.loads(raw.decode("utf-8-sig")), report["model"], cache, cache_only=True, legacy=name != "robin-rich")
                self.assertEqual([r["seq"] for r in replay], [r["seq"] for r in report["comparisons"]])
                for actual, expected in zip(replay, report["comparisons"]):
                    self.assertEqual(actual["changed"], expected["changed"])
                    for mode in ("snapshot", "history"):
                        self.assertTrue(actual[mode]["cache_hit"])
                        self.assertEqual(actual[mode]["output"], expected[mode]["output"])

    def test_unexplained_output_never_enters_cache(self):
        data = dict(match_id="m", seat=1, decision_seqs=[1], events=[
            dict(match_id="m", seat=1, seq=1, observation={"gold": 20})])
        reply = {"output": {"action": "hold", "alternative": "roll", "switch_if": "HP drops",
                            "evidence_seq": [1]}}
        with tempfile.TemporaryDirectory() as temp, patch.object(ab, "query", return_value=reply):
            with self.assertRaises(ValueError):
                ab.compare(data, "test", Path(temp))
            self.assertEqual(list(Path(temp).iterdir()), [])
