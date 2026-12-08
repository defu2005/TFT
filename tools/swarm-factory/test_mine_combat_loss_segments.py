import json
import tempfile
import unittest
from pathlib import Path

import mine_combat_loss_segments as miner


class CombatLossSegmentTests(unittest.TestCase):
    def test_finds_drops_within_segments_without_crossing_boundaries(self):
        payload = {
            "active_learning": {"v2": {"segments": [
                {"segment_id": "a", "frames": [
                    {"t_sec": 0, "hp": 100}, {"t_sec": 10, "hp": 70},
                    {"t_sec": 20, "hp": 60},
                ]},
                {"segment_id": "b", "frames": [
                    {"t_sec": 0, "hp": 20}, {"t_sec": 10, "hp": 50},
                    {"t_sec": 20, "hp": 40},
                ]},
            ]}}
        }
        result = miner.find_combat_loss_windows([payload])
        self.assertEqual(result["total_segments_scanned"], 2)
        self.assertEqual(result["total_confirmed_losses"], 3)
        counts = {window["segment_id"]: window["loss_count"] for window in result["windows"]}
        self.assertEqual(counts, {"a": 2, "b": 1})

    def test_unknown_hp_resets_previous_and_never_fabricates_gap_drop(self):
        payload = {"frames": [
            {"t_sec": 0, "hp": 100}, {"t_sec": 5, "hp": None},
            {"t_sec": 8, "hp": None}, {"t_sec": 10, "hp": 70},
            {"t_sec": 15, "hp": None}, {"t_sec": 20, "hp": 70},
            {"t_sec": 25, "hp": 60},
        ]}
        result = miner.find_combat_loss_windows([payload])
        self.assertEqual(result["total_confirmed_losses"], 1)
        self.assertEqual(result["windows"][0]["events"][0]["hp_prev"], 70)
        self.assertEqual(result["windows"][0]["events"][0]["hp_cur"], 60)
        self.assertEqual(result["windows"][0]["events"][0]["hp_lost"], 10)

    def test_rejects_sealed_holdout_in_path_or_nested_manifest(self):
        with self.assertRaises(ValueError):
            miner.find_combat_loss_windows([Path("holdout-sealed.json")])
        with self.assertRaises(ValueError):
            miner.extract_hp_timeline({"manifest_path": "holdout_sealed/run.json"})
        with self.assertRaises(ValueError):
            miner.extract_hp_timeline({"manifest_path": "safe.json", "frames": [
                {"t_sec": 0, "hp": 100, "metadata": {"source": "holdout-sealed"}}
            ]})

    def test_rejects_invalid_window_and_evidence_kind(self):
        with self.assertRaises(ValueError):
            miner.find_combat_loss_windows([], window_sec=0)
        with self.assertRaises(ValueError):
            miner.find_combat_loss_windows([], evidence_kind="estimated")

    def test_cli_writes_json_report(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "frames.json"
            output = root / "report.json"
            source.write_text(json.dumps({"frames": [
                {"t_sec": 0, "hp": 100}, {"t_sec": 10, "hp": 80}
            ]}), encoding="utf-8")
            code = miner.main(["--inputs", str(source), "--out", str(output)])
            self.assertEqual(code, 0)
            report = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(report["total_confirmed_losses"], 1)
            self.assertEqual(report["schema"], "tft.swarm.combat_loss_windows.v1")

    def test_extracts_top_level_active_learning_v2_segments_with_nested_hud_hp(self):
        payload = {
            "schema": "tft.vod.active_learning.v2",
            "segments": [
                {
                    "manifest_path": "clips/segA/chunks_manifest.json",
                    "frames": [
                        {"t_sec": 0.0, "hud": {"stage": "3-1", "hp": 88}},
                        {"t_sec": 12.0, "hud": {"stage": "3-2", "hp": 77}},
                    ],
                },
                {
                    "manifest_path": "clips/segB/chunks_manifest.json",
                    "frames": [
                        {"t_sec": 0.0, "hud": {"stage": "4-1", "hp": 95}},
                        {"t_sec": 12.0, "hud": {"stage": "4-1", "hp": 95}},
                    ],
                },
            ],
        }
        report = miner.find_combat_loss_windows([payload], evidence_kind="real")
        self.assertEqual(report["total_segments_scanned"], 2)
        self.assertEqual(report["total_frames_scanned"], 4)
        self.assertEqual(report["total_confirmed_losses"], 1)
        self.assertEqual(report["windows"][0]["events"][0]["hp_lost"], 11)
        self.assertEqual(report["windows"][0]["events"][0]["stage"], "3-2")


if __name__ == "__main__":
    unittest.main()
