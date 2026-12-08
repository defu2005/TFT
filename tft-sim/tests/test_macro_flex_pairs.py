"""Paired synthetic sensitivity checks for the existing macro policy.

These compare choices under controlled observations, without measuring placement
or claiming an optimal game action.
"""
import unittest

from tft_sim.belief_search import evaluate_macro_actions
from tft_sim.opponent_tracker import OpponentTracker


class MacroFlexPairTests(unittest.TestCase):
    def evaluate(self, *, hp, opponent_carry, seed):
        tracker = OpponentTracker()
        for player in ("left", "right"):
            tracker.ingest_lobby_hp([{"player": player, "hp": 60}], t_sec=10)
            tracker.ingest_scout_observation(
                player, t_sec=10, units=[{"champion": opponent_carry, "star": 2}]
            )
        result = evaluate_macro_actions(
            {"gold": 40, "level": 8, "hp": hp,
             "target_champion": "target", "target_cost": 4},
            tracker, now_s=10, seed=seed, evidence_kind="synthetic"
        )
        self.assertFalse(result["abstained"])
        self.assertEqual(result["evidence_kind"], "synthetic")
        return result

    def test_hp_and_scout_pairs_share_a_common_opening(self):
        for seed in (1, 7, 42):
            with self.subTest(seed=seed):
                healthy = self.evaluate(hp=80, opponent_carry="other", seed=seed)
                urgent = self.evaluate(hp=16, opponent_carry="other", seed=seed)
                contested = self.evaluate(hp=16, opponent_carry="target", seed=seed)
                control = self.evaluate(hp=16, opponent_carry="another", seed=seed)

                self.assertEqual(healthy["best_action"], "hold_econ")
                self.assertEqual(urgent["best_action"], "roll_stabilize")
                self.assertEqual(contested["best_action"], "pivot_line")
                self.assertEqual(control["best_action"], urgent["best_action"])
                self.assertEqual(control["action_values"], urgent["action_values"])
