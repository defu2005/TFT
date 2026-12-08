from __future__ import annotations

import unittest

from tft_sim.hybrid_coach_search import evaluate_hybrid_coach_decision


class HybridCoachSearchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.state = {"gold": 50, "level": 8, "hp": 70}

    def test_macro_only_keeps_base_action_values_and_marks_combat_unknown(self) -> None:
        result = evaluate_hybrid_coach_decision(self.state, combat_evaluator=None)

        self.assertFalse(result["abstained"])
        self.assertTrue(result["combat_unknown"])
        self.assertIsNone(result["combat_assessment"])
        self.assertEqual(result["action_values"], result["base_macro_result"]["action_values"])
        self.assertIn("combat_unknown_macro_only", result["rationale"])
        self.assertEqual(result["unknown_policy"], "unknown != 0")

    def test_strong_board_boosts_econ_and_level(self) -> None:
        result = evaluate_hybrid_coach_decision(
            self.state,
            combat_evaluator=lambda state, **kwargs: {
                "win_prob": 0.85,
                "expected_hp_loss": 0.0,
                "abstained": False,
            },
        )

        base_values = result["base_macro_result"]["action_values"]
        adjusted = result["action_values"]
        self.assertFalse(result["combat_unknown"])
        self.assertGreater(adjusted["hold_econ"], base_values["hold_econ"])
        self.assertGreater(adjusted["level_up"], base_values["level_up"])
        self.assertIn("strong_board_preserve_econ", result["rationale"])

    def test_weak_lethal_board_recommends_stabilizing_roll(self) -> None:
        state = {"gold": 50, "level": 8, "hp": 30}
        result = evaluate_hybrid_coach_decision(
            state,
            combat_evaluator=lambda state, **kwargs: {
                "win_prob": 0.18,
                "expected_hp_loss": 18.0,
                "abstained": False,
            },
        )

        self.assertFalse(result["combat_unknown"])
        self.assertEqual(result["best_action"], "roll_stabilize")
        self.assertIn("stabilize_lethal_pressure", result["rationale"])
        self.assertIn("weak_board_roll_signal", result["rationale"])

    def test_abstaining_combat_preserves_unknown_loss_instead_of_zero(self) -> None:
        result = evaluate_hybrid_coach_decision(
            self.state,
            combat_evaluator=lambda state, **kwargs: {
                "abstained": True,
                "missing_fields": ["board"],
            },
        )

        self.assertTrue(result["combat_unknown"])
        self.assertIsNone(result["combat_assessment"].get("expected_hp_loss"))
        self.assertNotIn("expected_hp_loss", result["combat_assessment"])
        self.assertEqual(result["action_values"], result["base_macro_result"]["action_values"])
        self.assertIn("combat_unknown_macro_only", result["rationale"])

    def test_missing_macro_state_abstains_cleanly(self) -> None:
        result = evaluate_hybrid_coach_decision({"gold": 20}, combat_evaluator=None)

        self.assertTrue(result["abstained"])
        self.assertEqual(result["best_action"], "hold_unknown")
        self.assertIsNone(result["combat_assessment"])
        self.assertTrue(result["combat_unknown"])
        self.assertEqual(result["rationale"], ["missing_required_macro_state"])
        self.assertEqual(result["missing_fields"], ["level", "hp"])
        self.assertEqual(result["action_values"], {})

    def test_nan_and_error_combat_outputs_never_corrupt_assessment(self) -> None:
        res_nan = evaluate_hybrid_coach_decision(
            self.state,
            combat_evaluator=lambda state, **kwargs: {
                "win_prob": float("nan"),
                "expected_hp_loss": 5.0,
                "abstained": False,
            },
        )
        self.assertTrue(res_nan["combat_unknown"])
        self.assertNotIn("win_prob", res_nan["combat_assessment"])

        def boom(*args, **kwargs):
            raise RuntimeError("broken model")

        res_err = evaluate_hybrid_coach_decision(self.state, combat_evaluator=boom)
        self.assertTrue(res_err["combat_unknown"])
        self.assertIn("combat_evaluator_error", res_err["missing_fields"])
        self.assertIn("RuntimeError", res_err["combat_assessment"]["error"])


if __name__ == "__main__":
    unittest.main()
