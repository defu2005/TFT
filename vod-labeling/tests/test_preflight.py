import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from companions import validate_labels
from preflight import diagnose, diagnose_directory, registered_scope
from validate import file_sha256


class PreflightTests(unittest.TestCase):
    def setUp(self):
        self.base = json.loads(Path(__file__).with_name("vod-input-v1.example.json").read_text())
        source = self.base["source"]
        self.frame_map = {key: source[key] for key in ("media_sha256", "time_base", "stream_index", "width", "height")}
        self.frame_map["pts"] = [1500 * frame for frame in range(120)]
        self.labels = {
            "source_sha256": source["media_sha256"],
            "observations": [
                {"frame": 60, "pts": 90000, "region": "economy", "field": "gold",
                 "owner": None, "status": "observed", "value": 32, "evidence": []},
                {"frame": 61, "pts": 91500, "region": "board", "field": "items",
                 "owner": "pov", "status": "observed", "value": [], "evidence": []},
            ],
            "events": [],
        }
        self.coverage = {
            "source_sha256": source["media_sha256"], "core": [0, 120], "frames_decoded": 120,
            "fields": {"economy.gold": [{"range": [0, 120], "status": "unreviewed", "reason": "Unconfirmed."}]},
        }

    def test_reports_each_ab_failure_in_one_run_without_mutating_inputs(self):
        event = self.base["events"][0]
        event["timing"] = {
            "kind": "bounded", "from": {"frame": 60, "pts": 90000}, "through": {"frame": 61, "pts": 91500},
        }
        before = json.dumps((self.base, self.labels, self.coverage))
        result = diagnose(self.base, self.labels, self.coverage, self.frame_map)
        self.assertFalse(result["valid"])
        self.assertEqual(len(result["events"]), 1)
        self.assertIn("before snapshot crosses event window", result["events"][0]["error"])
        self.assertEqual(result["owners"], [{
            "frame": 60, "pts": 90000, "region": "economy", "field": "gold", "subject": None,
            "owner": None, "error": "observation owner must be nonempty text",
        }])
        self.assertEqual(result["coverage_conflicts"], [
            {"field": "board.items", "frame": 61}, {"field": "economy.gold", "frame": 60},
        ])
        self.assertEqual(json.dumps((self.base, self.labels, self.coverage)), before)

    def test_accepts_explicit_shared_scope_for_round_only(self):
        self.frame_map["images"] = [{"frame": 60, "pts": 90000, "asset": "frame.png"}]
        row = dict(self.labels["observations"][0], region="round", field="stage",
                   value=4, owner="match", evidence=["frame.png"])
        labels = dict(self.labels, observations=[row])
        validate_labels(labels, self.frame_map)
        row["owner"] = "pov"
        with self.assertRaisesRegex(ValueError, "needs owner 'match'"):
            validate_labels(labels, self.frame_map)
        row.update(region="economy", field="gold", owner="match")
        with self.assertRaisesRegex(ValueError, "reserved"):
            validate_labels(labels, self.frame_map)

    def test_reports_reserved_scene_alias_violations_for_each_camera_row(self):
        original = self.labels["observations"][0]
        self.labels["observations"] = [
            dict(original, region="camera", field="arena_owner", owner="scene"),
            dict(original, region="camera", field="target", owner="scene",
                 status="ambiguous", value=None, reason="Target not visible."),
            dict(original, region="camera", field="arena_skin", owner="scene"),
            dict(original, region="round", field="stage", owner="pov"),
        ]
        result = diagnose(self.base, self.labels, self.coverage, self.frame_map)
        self.assertEqual([row["field"] for row in result["owners"]], ["arena_owner", "target", "stage"])
        self.assertEqual(result["owners"][0]["frame"], 60)
        self.assertEqual(result["owners"][0]["pts"], 90000)
        self.assertIn("reserved", result["owners"][0]["error"])
        self.assertIn("needs owner 'match'", result["owners"][2]["error"])

    def test_measures_required_fields_without_credit_for_extra_or_unreviewed_fields(self):
        self.coverage["fields"]["extra.hud"] = [{"range": [0, 120], "status": "reviewed"}]
        self.coverage["fields"]["economy.gold"] = [
            {"range": [0, 1], "status": "reviewed"},
            {"range": [1, 4], "status": "obscured", "reason": "Covered."},
            {"range": [4, 120], "status": "unreviewed", "reason": "No review."},
        ]
        result = diagnose(self.base, self.labels, self.coverage, self.frame_map,
                          required_fields=["economy.gold", "round.stage"])
        self.assertEqual(result["coverage_summary"]["required_field_frames"], 240)
        self.assertEqual(result["coverage_summary"]["field_frames_by_status"], {
            "reviewed": 1, "obscured": 3, "unreviewed": 116, "undeclared": 120,
        })
        self.assertEqual(result["coverage_summary"]["by_field"], {
            "economy.gold": {
                "required_frames": 120,
                "frames_by_status": {"reviewed": 1, "obscured": 3, "unreviewed": 116},
                "reviewed_fraction": 1 / 120,
            },
            "round.stage": {
                "required_frames": 120,
                "frames_by_status": {"undeclared": 120},
                "reviewed_fraction": 0,
            },
        })

    def test_unreadable_input_does_not_hide_other_checks(self):
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / "labels.json").write_text(json.dumps(self.labels))
            (directory / "coverage.json").write_text(json.dumps(self.coverage))
            result = diagnose_directory(directory, self.frame_map)
        self.assertFalse(result["valid"])
        self.assertIn("input.json", result["checks"]["input.json"])
        self.assertIn("requires readable input.json", result["checks"]["owned_core"])
        self.assertEqual(len(result["owners"]), 1)
        self.assertEqual(len(result["coverage_conflicts"]), 2)

    def test_registered_core_rejects_shrinking_both_output_cores(self):
        self.base["source"]["core"] = {"start_frame": 0, "end_frame_exclusive": 100}
        self.coverage["core"] = [0, 100]
        report = diagnose(self.base, self.labels, self.coverage, self.frame_map, registered_core=(0, 120))
        self.assertIsNone(report["checks"]["owned_core"])
        self.assertIn("differs from registered core", report["checks"]["registered_core"])

    def test_missing_labels_still_reports_coverage(self):
        with TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "input.json").write_text(json.dumps(self.base))
            (path / "coverage.json").write_text(json.dumps(self.coverage))
            report = diagnose_directory(path, self.frame_map, registered_core=(0, 120))
        self.assertFalse(report["valid"])
        self.assertIn("labels.json", report["checks"]["labels.json"])
        self.assertIsNone(report["checks"]["coverage.json"])
        self.assertEqual(report["coverage_summary"]["field_frames_by_status"], {"unreviewed": 120})

    def test_registered_scope_refuses_rewritten_frame_map(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "frame-map.json"
            path.write_text(json.dumps(self.frame_map))
            manifest = {
                "common_files": [{"filename": path.name, "sha256": file_sha256(path)}],
                "source": {"sha256": self.frame_map["media_sha256"]},
                "time_base": self.frame_map["time_base"], "core": [0, 120], "frames_decoded": 120,
                "required_fields": ["economy.gold"],
            }
            self.assertEqual(registered_scope(manifest, path, self.frame_map), (["economy.gold"], (0, 120)))
            path.write_text(json.dumps(self.frame_map) + "\n")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                registered_scope(manifest, path, self.frame_map)
