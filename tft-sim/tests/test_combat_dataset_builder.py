import unittest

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

    def test_holdout_sealed_strings_are_rejected(self):
        with self.assertRaises(ValueError):
            build_combat_dataset([{"source_id": "example-HOLDOUT-SEALED", "frames": []}])
        with self.assertRaises(ValueError):
            build_combat_dataset([{"frames": [{"notes": "holdout_sealed data"}]}])
        with self.assertRaises(ValueError):
            build_combat_dataset(["private/holdout-sealed.json"])


if __name__ == "__main__":
    unittest.main()
