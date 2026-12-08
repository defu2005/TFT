from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import vod_weakness_report as report


class VodWeaknessReportTests(unittest.TestCase):
    def test_extracts_segment_and_benchmark_consensus_without_zero_filling(self):
        frame = {"frame_id": "f1", "gold": None, "hp": None, "stage": None}
        segment = report.extract_timeline_from_vod_payload(
            {"schema": "tft.vod.active_learning.v2", "segments": [{"frames": [frame], "events": []}]}
        )
        benchmark = report.extract_timeline_from_vod_payload(
            {
                "schema": "tft.vod.active_learning.v2",
                "summary": {"consensus_frames": [frame]},
                "runs": [{"events": [{"type": "scout"}]}],
            }
        )
        for timeline in (segment, benchmark):
            self.assertIsNone(timeline["frames"][0]["gold"])
            self.assertIsNone(timeline["frames"][0]["hp"])
            self.assertIsNone(timeline["frames"][0]["stage"])
        self.assertEqual(benchmark["events"], [{"type": "scout"}])

    def test_holdout_input_and_output_paths_are_rejected(self):
        for path in (Path("holdout-sealed/input.json"), Path("data/holdout_sealed/out.json")):
            with self.subTest(path=path), self.assertRaises(ValueError):
                report.reject_holdout_path(path)
        with tempfile.TemporaryDirectory() as temp_dir:
            fixture = Path(temp_dir) / "fixture.json"
            fixture.write_text("{}", encoding="utf-8")
            sealed_input = Path(temp_dir) / "holdout-sealed" / "fixture.json"
            with self.assertRaises(ValueError):
                report.build_vod_weakness_report(sealed_input)
            with self.assertRaises(ValueError):
                report.main(["--input", str(fixture), "--out", str(Path(temp_dir) / "holdout-sealed.json")])

    def test_invalid_evidence_kind_raises_value_error(self):
        with self.assertRaises(ValueError):
            report.extract_timeline_from_vod_payload({}, evidence_kind="guessed")
        with tempfile.TemporaryDirectory() as temp_dir:
            fixture = Path(temp_dir) / "fixture.json"
            fixture.write_text("{}", encoding="utf-8")
            with self.assertRaises(ValueError):
                report.main(["--input", str(fixture), "--out", str(Path(temp_dir) / "report.json"), "--evidence-kind", "guessed"])

    def test_end_to_end_tracker_and_node_profiler(self):
        frames = [
            {"frame_id": "f0", "t_sec": 0, "phase": "planning", "gold": 19, "hp": 90, "stage": "2-1", "item_bench": [], "lobby_hp": [
                {"player": "Me", "hp": 90, "is_self": True}, {"player": "P1", "hp": 80}, {"player": "P2", "hp": 70}
            ]},
            {"frame_id": "f1", "t_sec": 15, "phase": "planning", "gold": None, "hp": None, "stage": None, "lobby_hp": [
                {"player": "Me", "hp": 90, "is_self": True}, {"player": "P1", "hp": 70}, {"player": "P2", "hp": 0}
            ]},
        ]
        with tempfile.TemporaryDirectory() as temp_dir:
            input_path = Path(temp_dir) / "vod.json"
            input_path.write_text(json.dumps({
                "schema": "tft.vod.active_learning.v2",
                "segments": [{"frames": frames, "events": []}],
            }), encoding="utf-8")
            result = report.build_vod_weakness_report(input_path, evidence_kind="synthetic")
        profile = result["weakness_profile"]
        self.assertEqual(profile["schema"], "tft.coach.weakness_profile.v1")
        self.assertGreater(profile["leaksByType"]["econ_interest_leak"], 0)
        self.assertGreater(profile["skippedDueToUnknownCount"], 0)
        self.assertEqual(result["lobby_summary"]["alive_count"], 1)
        self.assertGreater(result["lobby_summary"]["hp_drops"], 0)

    def test_audit_regressions_multi_segment_dedup_runs_and_non_numeric_t_sec(self):
        # Multiple segments concatenate cleanly; repeated valid runs do not duplicate events 10x.
        multi = report.extract_timeline_from_vod_payload({
            "segments": [
                {"frames": [{"t_sec": 0}], "events": [{"type": "a"}]},
                {"frames": [{"t_sec": 4}], "events": [{"type": "b"}]},
            ]
        })
        self.assertEqual(len(multi["frames"]), 2)
        self.assertEqual(len(multi["events"]), 2)

        bench = report.extract_timeline_from_vod_payload({
            "summary": {"consensus_frames": [{"t_sec": 0}]},
            "runs": [
                {"valid": True, "events": [{"type": "buy"}]},
                {"valid": True, "events": [{"type": "buy"}]},
            ],
        })
        self.assertEqual(bench["events"], [{"type": "buy"}])

        # Non-numeric t_sec and {"player": None, "player_name": "OppX"} do not crash.
        lobby = report.summarize_lobby_from_frames([
            {"t_sec": "unknown", "lobby_hp": [{"player": None, "player_name": "OppX", "hp": 80}]},
            {"t_sec": 4.0, "lobby_hp": [{"player": "Me", "hp": 90, "is_self": True}, {"player_name": "OppX", "hp": 70}]},
        ])
        self.assertEqual(lobby["alive_count"], 1)
        self.assertEqual(lobby["hp_drops"], 1)


if __name__ == "__main__":
    unittest.main()
