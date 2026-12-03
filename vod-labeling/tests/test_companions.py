import unittest

from companions import validate_coverage, validate_labels


class CompanionTests(unittest.TestCase):
    def setUp(self):
        self.frame_map = {
            "media_sha256": "f" * 64, "time_base": [1, 90_000],
            "pts": [100, 200, 305, 400],
            "images": [{"frame": 1, "pts": 200, "asset": "frame-000001.png"}],
        }
        self.labels = {
            "source_sha256": "f" * 64,
            "observations": [{
                "frame": 1, "pts": 200, "region": "planning_board", "field": "cell",
                "subject": "r0c0", "owner": "pov", "status": "observed", "value": "empty",
                "evidence": ["frame-000001.png"],
            }],
            "events": [],
        }
        self.coverage = {
            "source_sha256": "f" * 64, "core": [0, 4], "frames_decoded": 4,
            "fields": {"planning_board.cell": [
                {"range": [0, 1], "status": "unreviewed", "reason": "No image"},
                {"range": [1, 2], "status": "reviewed"},
                {"range": [2, 4], "status": "unreviewed", "reason": "No image"},
            ]},
        }

    def test_valid_partial_review(self):
        validate_labels(self.labels, self.frame_map)
        validate_coverage(self.coverage, self.frame_map)

    def test_missing_coverage_frame(self):
        self.coverage["fields"]["planning_board.cell"][-1]["range"] = [3, 4]
        with self.assertRaisesRegex(ValueError, "gap"):
            validate_coverage(self.coverage, self.frame_map)

    def test_occupied_cell_without_owner_rejected(self):
        row = self.labels["observations"][0]
        row["value"] = "occupied"
        row["owner"] = None
        with self.assertRaisesRegex(ValueError, "owner"):
            validate_labels(self.labels, self.frame_map)

    def test_observed_value_needs_own_frame_asset(self):
        self.labels["observations"][0]["evidence"] = ["frame-000002.png"]
        with self.assertRaisesRegex(ValueError, "evidence"):
            validate_labels(self.labels, self.frame_map)

    def test_unknown_cell_cannot_hold_empty(self):
        row = self.labels["observations"][0]
        row["status"] = "obscured"
        row["reason"] = "Covered by a tooltip."
        with self.assertRaisesRegex(ValueError, "null"):
            validate_labels(self.labels, self.frame_map)

    def test_detects_required_fields_omitted_from_coverage(self):
        with self.assertRaisesRegex(ValueError, "economy.gold"):
            validate_coverage(self.coverage, self.frame_map, required_fields=["economy.gold"])

    def test_observed_label_conflicts_with_unreviewed_coverage(self):
        self.coverage["fields"]["planning_board.cell"][1].update(
            status="unreviewed", reason="Skipped this image.",
        )
        with self.assertRaisesRegex(ValueError, "lacks reviewed coverage"):
            validate_coverage(self.coverage, self.frame_map, self.labels)

    def test_both_sides_need_distinct_subject_keys(self):
        row = self.labels["observations"][0]
        row.update(subject="near-side:r0c0")
        self.labels["observations"].append(dict(row, owner="other"))
        with self.assertRaisesRegex(ValueError, "duplicate observation"):
            validate_labels(self.labels, self.frame_map)
        self.labels["observations"][1]["subject"] = "far-side:r0c0"
        validate_labels(self.labels, self.frame_map)
