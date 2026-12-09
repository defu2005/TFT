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


class MacroFlexSensitivityTests(unittest.TestCase):
    def tracker(self, observations=()):
        tracker = OpponentTracker()
        for player, units, scout_time in observations:
            tracker.ingest_lobby_hp([{"player": player, "hp": 60}], t_sec=10)
            if scout_time is not None:
                tracker.ingest_scout_observation(
                    player, t_sec=scout_time, units=units
                )
        return tracker

    def evaluate(self, *, hp=40, gold=40, copies_needed=2, tracker=None, seed=42):
        return evaluate_macro_actions(
            {
                "gold": gold,
                "level": 8,
                "hp": hp,
                "target_champion": "target",
                "target_cost": 4,
                "target_copies_needed": copies_needed,
            },
            tracker,
            now_s=10,
            seed=seed,
            evidence_kind="synthetic",
        )

    def assert_evaluated(self, result):
        self.assertFalse(result["abstained"])
        self.assertEqual(result["evidence_kind"], "synthetic")

    def test_scout_contestation_pair_and_neutral_control(self):
        empty = self.evaluate()
        unrelated = self.evaluate(tracker=self.tracker([
            ("left", [{"champion": "other", "star": 2}], 10),
            ("right", [{"champion": "another", "star": 2}], 10),
        ]))
        contested = self.evaluate(tracker=self.tracker([
            ("left", [{"champion": "target", "star": 2}], 10),
            ("right", [{"champion": "target", "star": 2}], 10),
        ]))

        for result in (empty, unrelated, contested):
            self.assert_evaluated(result)
        # Nonmatching scouts are a neutral control; two matching holders raise
        # contest pressure, increasing the pivot estimate relative to rolling.
        self.assertEqual(unrelated["action_values"], empty["action_values"])
        self.assertEqual(contested["contested_summary"]["contested_risk"], "high")
        self.assertGreater(
            contested["action_values"]["pivot_line"]
            - contested["action_values"]["roll_stabilize"],
            empty["action_values"]["pivot_line"]
            - empty["action_values"]["roll_stabilize"],
        )

    def test_hold_line_economy_cost_and_target_uncertainty_pairs(self):
        low_gold = self.evaluate(gold=20)
        high_gold = self.evaluate(gold=50)
        known = self.evaluate(tracker=self.tracker([
            ("left", [{"champion": "target", "star": 2}], 10),
        ]))
        unknown_star = self.evaluate(tracker=self.tracker([
            ("left", [{"champion": "target", "star": None}], 10),
        ]))

        for result in (low_gold, high_gold, known, unknown_star):
            self.assert_evaluated(result)
        # Gold is the supported hold-line flexibility input; unknown stars are
        # retained as conservative copies and explicit uncertainty.
        self.assertGreater(
            high_gold["action_values"]["hold_econ"],
            low_gold["action_values"]["hold_econ"],
        )
        self.assertEqual(unknown_star["contested_summary"]["star_unknown_count"], 1)
        self.assertEqual(unknown_star["contested_summary"]["min_total_copies"], 1)
        self.assertNotEqual(
            unknown_star["action_values"], known["action_values"]
        )

    def test_missing_required_input_abstains_explicitly(self):
        result = evaluate_macro_actions(
            {"gold": 40, "level": 8, "target_champion": "target", "target_cost": 4},
            seed=42,
            evidence_kind="synthetic",
        )
        self.assertTrue(result["abstained"])
        self.assertEqual(result["best_action"], "hold_unknown")
        self.assertIn("hp", result["missing_fields"])
        self.assertEqual(result["action_values"], {})


if __name__ == "__main__":
    unittest.main()
