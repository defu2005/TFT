import unittest

from tft_sim.combat_predictor import (
    CombatOutcomeModel,
    extract_combat_features,
    extract_combat_samples_from_vod,
)


class CombatPredictorTests(unittest.TestCase):
    def test_missing_fields_are_not_coerced_to_zero(self):
        result = extract_combat_features({"stage": "2-3", "board_units": None})
        self.assertIsNone(result["features"]["self_unit_count"])
        self.assertIsNone(result["features"]["enemy_unit_count"])
        self.assertIn("self_unit_count", result["missing_fields"])
        self.assertEqual(result["features"]["stage_num"], 2)
        self.assertEqual(result["features"]["round_num"], 3)

    def test_feature_extraction_counts_known_units_and_items(self):
        result = extract_combat_features({
            "stage": "3-2", "hp": 72, "level": 7, "traits": ["A", {"name": "B"}],
            "board_units": [
                {"owner": "self", "star": 2, "items": ["x"]},
                {"owner": "self", "star": 1, "items": []},
                {"owner": "enemy", "star": 3, "items": ["y", "z"]},
            ],
        })
        self.assertEqual(result["features"]["self_unit_count"], 2)
        self.assertEqual(result["features"]["enemy_unit_count"], 1)
        self.assertEqual(result["features"]["self_star_sum"], 3)
        self.assertEqual(result["features"]["enemy_star_sum"], 3)
        self.assertEqual(result["features"]["self_item_count"], 1)
        self.assertEqual(result["features"]["enemy_item_count"], 2)
        self.assertEqual(result["features"]["self_trait_count"], 2)

    def test_vod_samples_label_win_and_loss(self):
        frames = [
            {"t": 1, "stage": "2-3", "hp": 80, "level": 6, "board_units": [{"owner": "self"}], "combat_phase": "planning"},
            {"t": 2, "stage": "2-4", "hp": 80, "level": 6, "board_units": [{"owner": "self"}], "combat_phase": "planning"},
            {"t": 3, "stage": "2-5", "hp": 76, "level": 6, "board_units": [{"owner": "self"}], "combat_phase": "planning"},
        ]
        samples = extract_combat_samples_from_vod({"frames": frames})
        self.assertEqual([sample["outcome"] for sample in samples], ["win", "loss"])
        self.assertEqual(samples[1]["hp_loss"], 4)

    def test_holdout_sealed_is_rejected(self):
        with self.assertRaises(ValueError):
            extract_combat_samples_from_vod({"frames": []}, source_id="VOD-HOLDOUT-Sealed-1")
        with self.assertRaises(ValueError):
            extract_combat_samples_from_vod({"frames": [], "source": "holdout_sealed"})
        with self.assertRaises(ValueError):
            CombatOutcomeModel().predict({}, evidence_kind="holdout")

    def test_invalid_evidence_kind_is_rejected(self):
        with self.assertRaises(ValueError):
            extract_combat_samples_from_vod({"frames": []}, evidence_kind="validation")
        with self.assertRaises(ValueError):
            CombatOutcomeModel().fit([], evidence_kind="validation")

    def test_model_learns_separable_board_strength(self):
        samples = []
        for _ in range(20):
            for count, outcome in ((2, "loss"), (8, "win")):
                samples.append({
                    "features": {"stage_num": 3, "self_unit_count": count, "self_level": 6},
                    "outcome": outcome, "hp_loss": 3 if outcome == "loss" else 0,
                    "evidence_kind": "synthetic",
                })
        model = CombatOutcomeModel()
        metrics = model.fit(samples, epochs=100, evidence_kind="synthetic")
        accuracy = sum(
            (model.predict(s["features"])["win_prob"] >= 0.5) == (s["outcome"] == "win")
            for s in samples
        ) / len(samples)
        self.assertGreaterEqual(accuracy, 0.85)
        self.assertGreaterEqual(metrics["train_accuracy"], 0.85)

    def test_abstains_when_untrained_or_core_features_missing(self):
        model = CombatOutcomeModel()
        self.assertTrue(model.predict({})["abstained"])
        model.fit([{"features": {"stage_num": 2, "self_level": 5}, "outcome": "win", "hp_loss": 0}], epochs=2)
        result = model.predict({"stage_num": 2, "self_item_count": 0})
        self.assertTrue(result["abstained"])
        self.assertIsNone(result["win_prob"])

    def test_serialization_prediction_parity(self):
        model = CombatOutcomeModel()
        model.fit([
            {"features": {"stage_num": 2, "self_unit_count": 2}, "outcome": "loss", "hp_loss": 4},
            {"features": {"stage_num": 2, "self_unit_count": 8}, "outcome": "win", "hp_loss": 0},
        ], epochs=10)
        restored = CombatOutcomeModel.from_dict(model.to_dict())
        self.assertEqual(model.predict({"stage_num": 2, "self_unit_count": 5}), restored.predict({"stage_num": 2, "self_unit_count": 5}))

    def test_run_wrappers_do_not_pair_frames_across_runs(self):
        frame = {"stage": "2-3", "hp": 80, "level": 6, "board_units": [{"owner": "self"}]}
        payload = {"runs": [
            {"frames": [dict(frame, t=1)]},
            {"consensus_frames": [dict(frame, t=2)]},
        ]}
        self.assertEqual(extract_combat_samples_from_vod(payload), [])

    def test_summary_consensus_frames_and_from_dict_holdout_guard(self):
        payload = {"summary": {"consensus_frames": [
            {"stage": "2-2", "hp": 93, "combat_phase": "combat", "board_units": [{"owner": "self"}]},
            {"stage": "2-3", "hp": 87, "combat_phase": "planning", "board_units": [{"owner": "self"}]},
        ]}}
        samples = extract_combat_samples_from_vod(payload, evidence_kind="real")
        self.assertEqual(len(samples), 1)
        self.assertEqual(samples[0]["outcome"], "loss")
        self.assertEqual(samples[0]["hp_loss"], 6)
        with self.assertRaises(ValueError):
            CombatOutcomeModel.from_dict({"schema": "tft.sim.combat_prediction.v1", "meta": "holdout-sealed/x"})

    def test_explicit_win_labels_healing_transition_but_ambiguous_heal_is_skipped(self):
        frames = [
            {"stage": "2-3", "hp": 70, "combat_phase": "planning", "combat_outcome": "win"},
            {"stage": "2-3", "hp": 75},
            {"stage": "2-4", "hp": 78},
        ]
        samples = extract_combat_samples_from_vod({"frames": frames})
        self.assertEqual([sample["outcome"] for sample in samples], ["win"])
        self.assertEqual(samples[0]["hp_delta"], 0)
        self.assertEqual(samples[0]["hp_loss"], 0)


if __name__ == "__main__":
    unittest.main()
