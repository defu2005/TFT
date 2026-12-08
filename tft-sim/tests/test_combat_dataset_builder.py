import unittest
from unittest.mock import patch

from tft_sim.combat_dataset_builder import build_combat_dataset, evaluate_combat_model_cv


def frames(hp1=90, hp2=80, start=0):
    return [
        {"t_sec": start, "stage": "2-1", "hp": hp1, "level": 4, "board_units": []},
        {"t_sec": start + 30, "stage": "2-2", "hp": hp2, "level": 4, "board_units": []},
    ]


def labeled_sample(group, outcome, index=0):
    return {
        "video_group": group,
        "stage": "2-1",
        "t_prev": index * 30,
        "t_cur": index * 30 + 30,
        "outcome": outcome,
        "hp_loss": 5 if outcome == "loss" else 0,
        "features": {"stage_num": 2, "self_unit_count": 4, "self_level": 4, "hp_before": 90},
        "evidence_kind": "real",
    }


class CombatDatasetBuilderTests(unittest.TestCase):
    def test_active_learning_segments_are_extracted_without_cross_clip_pairing(self):
        batch = {
            "schema": "active_learning.v2",
            "segments": [
                {"manifest_path": "clips/vod-a/manifest.json", "frames": frames(90, 80, 0)},
                {"manifest_path": "clips/vod-b/manifest.json", "frames": frames(70, 60, 0)},
            ],
        }
        dataset = build_combat_dataset([batch])
        self.assertEqual(dataset["sample_count"], 2)
        self.assertEqual(dataset["video_groups"], ["vod-a", "vod-b"])
        self.assertEqual({sample["video_group"] for sample in dataset["samples"]}, {"vod-a", "vod-b"})
        self.assertEqual([(s["t_prev"], s["t_cur"]) for s in dataset["samples"]], [(0, 30), (0, 30)])

    def test_samples_are_deduplicated_by_clip_stage_and_timestamps(self):
        payload = {"source_id": "vod-a", "frames": frames()}
        dataset = build_combat_dataset([payload, payload])
        self.assertEqual(dataset["sample_count"], 1)

    def test_consensus_json_sources_remain_separate_vod_groups(self):
        dataset = build_combat_dataset([
            {"source_id": "vod-a-10x.json", "summary": {"consensus_frames": frames()}},
            {"source_id": "vod-b-10x.json", "summary": {"consensus_frames": frames(70, 60)}},
        ])
        self.assertEqual(dataset["video_groups"], ["vod-a-10x", "vod-b-10x"])
        self.assertEqual(dataset["sample_count"], 2)

    def test_logo_cv_and_stratified_fallback(self):
        logo_samples = [
            labeled_sample(group, outcome, i)
            for group in ("a", "b", "c")
            for i, outcome in enumerate(("win", "loss"))
        ]
        logo = evaluate_combat_model_cv({"evidence_kind": "real", "samples": logo_samples}, epochs=1)
        self.assertEqual(logo["split_strategy"], "leave_one_video_group_out")
        self.assertEqual(logo["evaluated_count"], 6)

        fallback_samples = [labeled_sample("a", "win"), labeled_sample("b", "loss", 1)]
        fallback = evaluate_combat_model_cv({"evidence_kind": "real", "samples": fallback_samples}, epochs=1)
        self.assertEqual(fallback["split_strategy"], "stratified_kfold")
        self.assertEqual(fallback["evaluated_count"], 2)

    def test_skewed_dataset_reports_honest_baselines_and_balanced_accuracy(self):
        samples = [labeled_sample("one", "win", i) for i in range(9)]
        samples.append(labeled_sample("one", "loss", 9))
        with patch("tft_sim.combat_dataset_builder.CombatOutcomeModel") as model_type:
            model_type.return_value.predict.return_value = {
                "abstained": False, "win_prob": 0.8, "expected_hp_loss": 0.0,
            }
            report = evaluate_combat_model_cv(
                {"evidence_kind": "real", "samples": samples}, epochs=1,
            )
        self.assertEqual(report["majority_baseline_accuracy"], 0.9)
        self.assertEqual(report["balanced_accuracy"], 0.5)
        self.assertEqual(report["lift_over_baseline"], 0.0)
        self.assertTrue(report["insufficient_minority_class"])
        self.assertTrue(report["minority_class_warning"])
        self.assertEqual(report["win_count"], 9)
        self.assertEqual(report["loss_count"], 1)
        self.assertEqual(report["total_samples"], 10)

    def test_balanced_dataset_has_no_minority_warning(self):
        samples = [
            labeled_sample("one", outcome, i)
            for i, outcome in enumerate(("win",) * 5 + ("loss",) * 5)
        ]
        with patch("tft_sim.combat_dataset_builder.CombatOutcomeModel") as model_type:
            model_type.return_value.predict.return_value = {
                "abstained": False, "win_prob": 0.8, "expected_hp_loss": 0.0,
            }
            report = evaluate_combat_model_cv(
                {"evidence_kind": "real", "samples": samples}, epochs=1,
            )
        self.assertFalse(report["insufficient_minority_class"])
        self.assertIsNone(report["minority_class_warning"])
        self.assertEqual(report["balanced_accuracy"], 0.5)

    def test_zero_evaluated_samples_report_unknown_metrics_as_none(self):
        missing_core = [labeled_sample("a", "win"), labeled_sample("b", "loss", 1)]
        for sample in missing_core:
            sample["features"].pop("stage_num")
        report = evaluate_combat_model_cv(
            {"evidence_kind": "real", "samples": missing_core}, epochs=1,
        )
        self.assertEqual(report["evaluated_count"], 0)
        self.assertEqual(report["abstained_count"], 2)
        self.assertIsNone(report["accuracy"])
        self.assertIsNone(report["brier_score"])
        self.assertIsNone(report["hp_loss_mae"])
        self.assertIsNone(report["balanced_accuracy"])
        self.assertTrue(report["insufficient_minority_class"])

    def test_single_class_zero_evaluated_has_no_balanced_accuracy(self):
        report = evaluate_combat_model_cv(
            {"evidence_kind": "real", "samples": [labeled_sample("only", "win")]},
            epochs=1,
        )
        self.assertEqual(report["evaluated_count"], 0)
        self.assertIsNone(report["balanced_accuracy"])
        self.assertTrue(report["insufficient_minority_class"])

    def test_evaluated_minority_warning_distinguished_from_dataset_count(self):
        # Dataset has 5 samples per class, but 4 losses abstain so only 1 loss is evaluated.
        samples = [labeled_sample("a", "win", i) for i in range(5)]
        for i in range(5):
            s = labeled_sample("a", "loss", 5 + i)
            if i < 4:
                s["features"].pop("stage_num")
            samples.append(s)
        report = evaluate_combat_model_cv({"evidence_kind": "real", "samples": samples}, epochs=1)
        self.assertTrue(report["insufficient_minority_class"])
        self.assertIn("Evaluated minority class has", report["minority_class_warning"])
        self.assertIn("minimum required is 2", report["minority_class_warning"])
        self.assertNotIn("Dataset minority class", report["minority_class_warning"])

    def test_holdout_sealed_strings_are_rejected(self):
        with self.assertRaises(ValueError):
            build_combat_dataset([{"source_id": "example-HOLDOUT-SEALED", "frames": []}])
        with self.assertRaises(ValueError):
            build_combat_dataset([{"frames": [{"notes": "holdout_sealed data"}]}])
        with self.assertRaises(ValueError):
            build_combat_dataset(["private/holdout-sealed.json"])
        with self.assertRaises(ValueError):
            build_combat_dataset([{
                "schema": "active_learning.v2",
                "segments": [{"manifest_path": "private/holdout-sealed/manifest.json", "frames": []}],
            }])


if __name__ == "__main__":
    unittest.main()
