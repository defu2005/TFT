import hashlib
import importlib.util
import json
import unittest
from pathlib import Path

path = Path(__file__).resolve().parents[1] / "scripts" / "teacher_vod_quality.py"
spec = importlib.util.spec_from_file_location("teacher_vod_quality", path)
quality = importlib.util.module_from_spec(spec)
spec.loader.exec_module(quality)


class VodProxyTests(unittest.TestCase):
    obs = {"view_mode": "self", "combat_phase": "planning", "gold": 20, "xp": "56/68"}

    def test_standard_economy_and_missing_values(self):
        self.assertEqual(quality.action_proxy("level", self.obs)["gold_after"], 8)
        self.assertEqual(quality.action_proxy("roll", self.obs)["interest_tier_after"], 1)
        self.assertEqual(quality.action_proxy("roll", dict(self.obs, reroll_price=0))["gold_after"], 20)
        for action, updates, expected in [
            ("level", {"gold": 3}, "unaffordable_under_scenario"),
            ("level", {"xp": None}, "xp_unobserved"),
            ("roll", {"reroll_price": None}, "unknown_reroll_price"),
            ("hold", {"gold": None}, "gold_unobserved"),
            ("scout", {"view_mode": "other"}, "requires_self_planning_view"),
            ("abstain", {}, "abstained"),
        ]:
            with self.subTest(action=action, updates=updates):
                self.assertEqual(quality.action_proxy(action, dict(self.obs, **updates))["status"], expected)

    def test_bound_report_uses_current_seat_and_cutoff(self):
        event = dict(match_id="m", seat=1, seq=1, observation=self.obs)
        raw = json.dumps(dict(match_id="m", seat=1, decision_seqs=[1], events=[
            event, dict(event, seq=2, observation={}), dict(event, seat=2, observation={})])).encode()
        pair = dict(seq=1, snapshot={"output": {"action": "hold"}}, history={"output": {"action": "level"}})
        report = dict(match_id="m", input_sha256=hashlib.sha256(raw).hexdigest(), comparisons=[pair])
        result = quality.evaluate(raw, report)
        self.assertEqual(result["comparisons"][0]["gold_after_history_minus_snapshot"], -12)
        self.assertIsNone(result["placement_or_combat_value"])
        with self.assertRaises(ValueError):
            quality.evaluate(raw + b" ", report)
        with self.assertRaises(ValueError):
            quality.evaluate(raw, dict(report, comparisons=[]))

    def test_deploy_and_shop_price(self):
        obs = dict(self.obs, shop=[None, ["Braum", 3]])
        self.assertEqual(quality.action_proxy("field_unit", obs)["gold_after"], 20)
        self.assertEqual(quality.action_proxy("buy_2", obs)["gold_after"], 17)
        self.assertEqual(quality.action_proxy("buy_1", obs)["status"], "unknown_shop_price")
