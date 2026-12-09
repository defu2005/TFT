import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))

from tft_sim.belief_search import VALID_EVIDENCE_KINDS, evaluate_macro_actions
from tft_sim.opponent_tracker import OpponentTracker


class BeliefSearchTests(unittest.TestCase):
    def test_abstains_when_required_fields_are_unknown(self):
        for field, value in (("gold", None), ("hp", None), ("gold", False)):
            state = {"gold": 40, "level": 8, "hp": 80, "target_champion": "Ahri", "target_cost": 4}
            state[field] = value
            result = evaluate_macro_actions(state)
            self.assertTrue(result["abstained"])
            self.assertEqual(result["best_action"], "hold_unknown")
            self.assertIn(field, result["missing_fields"])

    def test_rejects_invalid_evidence_kind(self):
        self.assertEqual(VALID_EVIDENCE_KINDS, frozenset({"real", "synthetic", "unknown"}))
        with self.assertRaises(ValueError):
            evaluate_macro_actions({"gold": 10, "level": 5, "hp": 80}, evidence_kind="guess")

    def test_urgent_low_hp_prefers_stabilizing_rolls_when_uncontested(self):
        result = evaluate_macro_actions({
            "gold": 40, "level": 8, "hp": 16,
            "target_champion": "Ahri", "target_cost": 4,
        })
        self.assertEqual(result["best_action"], "roll_stabilize")
        self.assertGreater(result["action_values"]["roll_stabilize"], result["action_values"]["hold_econ"])

    def test_heavy_contestation_makes_pivot_better_and_recommends_scouts(self):
        tracker = OpponentTracker()
        for player in ("opp1", "opp2"):
            tracker.ingest_lobby_hp([{"player": player, "hp": 60}], t_sec=10)
            tracker.ingest_scout_observation(player, t_sec=10, units=[
                {"champion": "Ahri", "star": 2},
                {"champion": "Ahri", "star": None},
            ])
        result = evaluate_macro_actions({
            "gold": 40, "level": 8, "hp": 16,
            "target_champion": "Ahri", "target_cost": 4,
        }, tracker, now_s=10, seed=123)
        self.assertEqual(result["contested_summary"]["contested_risk"], "high")
        self.assertGreater(result["action_values"]["pivot_line"], result["action_values"]["roll_stabilize"])
        self.assertTrue(result["recommended_scout_targets"])

    def test_is_deterministic_and_values_information_for_unknown_opponents(self):
        tracker = OpponentTracker()
        for player in ("opp1", "opp2", "opp3"):
            tracker.ingest_lobby_hp([{"player": player, "hp": 80}], t_sec=1)
        state = {
            "gold": 30, "level": 7, "hp": 70,
            "target_champion": "Ahri", "target_cost": 4,
        }
        first = evaluate_macro_actions(state, tracker, now_s=1, seed=123)
        second = evaluate_macro_actions(state, tracker, now_s=1, seed=123)
        self.assertEqual(first, second)
        self.assertGreater(first["value_of_information"], 0)
        self.assertTrue(first["next_opponent_probs"])

    def test_self_observation_is_excluded_from_public_lobby_pressure(self):
        state = {
            "gold": 30, "level": 7, "hp": 70,
            "target_champion": "Ahri", "target_cost": 4,
        }
        baseline = OpponentTracker()
        baseline.ingest_lobby_hp([{"player": "opp", "hp": 80}], t_sec=1)

        with_self_alias = OpponentTracker()
        with_self_alias.ingest_lobby_hp([
            {"player": "opp", "hp": 80},
            {"player": "my-board-label", "hp": 70, "is_self": True},
        ], t_sec=1)

        expected = evaluate_macro_actions(state, baseline, self_player="self", now_s=1, seed=123)
        actual = evaluate_macro_actions(state, with_self_alias, self_player="self", now_s=1, seed=123)
        self.assertEqual(actual, expected)
        self.assertEqual(actual["recommended_scout_targets"], expected["recommended_scout_targets"])
        self.assertNotIn("my-board-label", actual["next_opponent_probs"])
        self.assertNotIn("my-board-label", actual["recommended_scout_targets"])

    def test_audit_regressions_unknown_target_cost_seed_validation_and_high_hp_pivot(self):
        # target_cost=None or False abstains instead of defaulting silently to 3.
        for bad_cost in (None, False, 9):
            res = evaluate_macro_actions({"gold": 30, "level": 8, "hp": 50, "target_champion": "Ahri", "target_cost": bad_cost})
            self.assertTrue(res["abstained"])
            self.assertIn("target_cost", res["missing_fields"])

        # seed=None / bool rejected cleanly to prevent hidden nondeterminism.
        for bad_seed in (None, True):
            with self.assertRaises(ValueError):
                evaluate_macro_actions({"gold": 30, "level": 8, "hp": 50}, seed=bad_seed)

        # High HP + depleted/contested pool still increases pivot_line above roll_stabilize.
        tracker = OpponentTracker()
        for player in ("opp1", "opp2"):
            tracker.ingest_lobby_hp([{"player": player, "hp": 70}], t_sec=10)
            tracker.ingest_scout_observation(player, t_sec=10, units=[{"champion": "Ahri", "star": 2}, {"champion": "Ahri", "star": 2}])
        high_hp = evaluate_macro_actions(
            {"gold": 40, "level": 8, "hp": 65, "target_champion": "Ahri", "target_cost": 4},
            tracker, now_s=10, seed=42,
        )
        self.assertGreater(high_hp["action_values"]["pivot_line"], high_hp["action_values"]["roll_stabilize"])

        # gold=0 never favors level_up.
        zero_gold = evaluate_macro_actions({"gold": 0, "level": 4, "hp": 80})
        self.assertNotEqual(zero_gold["best_action"], "level_up")


if __name__ == "__main__":
    unittest.main()


