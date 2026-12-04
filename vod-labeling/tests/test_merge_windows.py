from copy import deepcopy
from pathlib import Path
import unittest

from merge_windows import merge_windows
from review_batch import plan_windows
from validate import read_json


EXAMPLE = Path(__file__).resolve().parents[2] / ".agents/skills/tft-set19-vod-labeling/references/examples"


class MergeWindowsTests(unittest.TestCase):
    def setUp(self):
        self.frame_map = read_json(EXAMPLE / "frame-map.json")
        self.frame_map["transports"] = [
            {"filename": "source.mp4", "source_frame_range": [0, 3], "sha256": "0" * 64},
        ]
        self.frame_map["images"].append(dict(self.frame_map["images"][0], frame=2, pts=3000, asset="frame-000002.png"))
        manifest = {"source": {"sha256": self.frame_map["media_sha256"]},
                    "time_base": self.frame_map["time_base"], "frames_decoded": 3,
                    "core": [0, 3], "required_fields": ["economy.gold"]}
        self.plan = plan_windows(manifest, self.frame_map, 2, 1)
        self.first = self.window(0, 2, 1)
        self.second = self.window(2, 3, 2)

    def window(self, start, end, frame):
        base, labels, coverage = (read_json(EXAMPLE / name) for name in ("input.json", "labels.json", "coverage.json"))
        asset = self.frame_map["images"][frame - 1]["asset"]
        point = {"frame": frame, "pts": self.frame_map["pts"][frame]}
        base["source"]["core"] = {"start_frame": start, "end_frame_exclusive": end}
        base["snapshots"][0]["at"] = point
        base["evidence"][0].update(at=point, asset=asset)
        base["events"] = [{
            "id": "round-change", "type": "round_change", "status": "observed",
            "timing": {"kind": "first_visible", "at": point, "settled_at": None},
            "evidence_ids": [base["evidence"][0]["id"]], "reason": None,
            "before_snapshot_id": None, "after_snapshot_id": base["snapshots"][0]["id"], "details": {},
        }]
        labels["observations"][0].update(point, evidence=[asset])
        labels["events"] = [{
            "type": "round_change", "owner": "match", "subject": "round", "status": "observed",
            "start": point, "end": point, "evidence": [asset],
        }]
        coverage["core"] = [start, end]
        coverage["fields"]["economy.gold"] = coverage["fields"]["economy.gold"][:2] if frame == 1 else [
            {"range": [start, end], "status": "reviewed"},
        ]
        return base, labels, coverage

    def test_merges_reused_ids_and_preserves_original_submissions(self):
        before = deepcopy(self.first)
        result, labels, coverage = merge_windows(self.plan, [self.second, self.first], self.frame_map, None)
        self.assertEqual(self.first, before)
        self.assertEqual(coverage["core"], [0, 3])
        self.assertEqual([row["frame"] for row in labels["observations"]], [1, 2])
        self.assertEqual(len({row["id"] for row in result["snapshots"]}), 2)
        for event, snapshot, evidence in zip(result["events"], result["snapshots"], result["evidence"]):
            self.assertEqual(event["after_snapshot_id"], snapshot["id"])
            self.assertEqual(event["evidence_ids"], [evidence["id"]])

    def test_rejects_missing_window_and_cross_window_event_overlap(self):
        with self.assertRaisesRegex(ValueError, "missing windows"):
            merge_windows(self.plan, [self.first], self.frame_map, None)
        self.first[1]["events"][0]["end"] = {"frame": 2, "pts": 3000}
        with self.assertRaisesRegex(ValueError, "reconcile overlapping"):
            merge_windows(self.plan, [self.first, self.second], self.frame_map, None)

    def test_rejects_observations_in_overlap_context(self):
        self.first[1]["observations"].extend(self.second[1]["observations"])
        with self.assertRaisesRegex(ValueError, "observation outside owned core"):
            merge_windows(self.plan, [self.first, self.second], self.frame_map, None)
