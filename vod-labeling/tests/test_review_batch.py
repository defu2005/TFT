import unittest

from review_batch import assemble_coverage, plan_windows, window_manifest


class ReviewBatchTests(unittest.TestCase):
    def setUp(self):
        self.frame_map = {
            "media_sha256": "source",
            "time_base": [1, 90000],
            "pts": [44, 54, 59, 72, 81, 90, 101, 116],
            "transports": [
                {"filename": "first.mp4", "source_frame_range": [0, 4]},
                {"filename": "second.mp4", "source_frame_range": [4, 8]},
            ],
            "images": [{"frame": 4, "pts": 81, "asset": "frame.png"}],
        }
        self.manifest = {
            "source": {"sha256": "source"},
            "time_base": [1, 90000],
            "frames_decoded": 8,
            "core": [1, 7],
            "required_fields": ["economy.gold", "round.stage"],
        }

    def test_preserves_native_pts_across_transport_boundaries(self):
        plan = plan_windows(self.manifest, self.frame_map, 3, 1)
        first, second = plan["windows"]
        self.assertEqual([first["core"], second["core"]], [[1, 4], [4, 7]])
        self.assertEqual([first["context"], second["context"]], [[0, 5], [3, 8]])
        self.assertEqual(first["core_first_last_pts"], [54, 72])
        self.assertEqual(second["core_first_last_pts"], [81, 101])
        self.assertEqual(first["transports"], self.frame_map["transports"])
        self.assertEqual(first["images_for_path_b"], self.frame_map["images"])
        self.frame_map["transports"][1]["source_frame_range"] = [5, 8]
        with self.assertRaisesRegex(ValueError, "gap"):
            plan_windows(self.manifest, self.frame_map, 3, 1)

    def test_assembles_partial_coverage_without_counting_context(self):
        plan = plan_windows(self.manifest, self.frame_map, 3, 1)
        coverage = {
            "source_sha256": "source", "core": [4, 7], "frames_decoded": 8,
            "fields": {
                "economy.gold": [{"range": [4, 7], "status": "obscured", "reason": "Camera away."}],
                "round.stage": [{"range": [4, 7], "status": "reviewed"}],
            },
        }
        assembled, summary = assemble_coverage(plan, [coverage], self.frame_map)
        self.assertEqual(assembled["core"], [1, 7])
        self.assertEqual(summary["missing_windows"], [plan["windows"][0]["id"]])
        self.assertEqual(summary["required_field_frames"], 12)
        self.assertEqual(summary["field_frames_by_status"], {
            "unreviewed": 6, "obscured": 3, "reviewed": 3,
        })
        with self.assertRaisesRegex(ValueError, "multiple submissions"):
            assemble_coverage(plan, [coverage, coverage], self.frame_map)

    def test_window_manifest_keeps_distinct_source_context_and_coverage_counts(self):
        plan = plan_windows(self.manifest, self.frame_map, 3, 1)
        window = window_manifest(plan, plan["windows"][0]["id"])
        self.assertEqual(window["coverage_header"], {
            "source_sha256": "source", "core": [1, 4], "frames_decoded": 8,
        })
        self.assertEqual(window["context_frame_count"], 5)
        self.assertEqual(window["required_field_frames"], 6)
        with self.assertRaisesRegex(ValueError, "unknown review window"):
            window_manifest(plan, "missing")
