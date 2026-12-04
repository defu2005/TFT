from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from companions import validate_coverage, validate_labels, validate_projection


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

    def test_per_frame_profile_rejects_partial_review_and_unsupported_spans(self):
        with self.assertRaisesRegex(ValueError, "per-frame review incomplete"):
            validate_coverage(self.coverage, self.frame_map, self.labels, per_frame=True)
        self.coverage["fields"]["planning_board.cell"] = [{"range": [0, 4], "status": "reviewed"}]
        with self.assertRaisesRegex(ValueError, "frame 0 needs a matching evidenced reviewed reading"):
            validate_coverage(self.coverage, self.frame_map, self.labels, per_frame=True)

    def test_per_frame_profile_matches_abstention_and_checks_its_evidence(self):
        coverage = self.coverage
        coverage["core"] = [1, 3]
        coverage["fields"]["planning_board.cell"] = [
            {"range": [1, 2], "status": "reviewed"},
            {"range": [2, 3], "status": "obscured", "visibility": "not_displayed",
             "reason": "The view hides the board"},
        ]
        reading = {
            **self.labels["observations"][0], "frame": 2, "pts": 305, "status": "obscured",
            "value": None, "visibility": "not_displayed", "reason": "The view hides the board",
        }
        self.labels["observations"].append(reading)
        with self.assertRaisesRegex(ValueError, "needs evidence at its source frame"):
            validate_labels(self.labels, self.frame_map, per_frame=True)

        self.frame_map["images"].append({"frame": 2, "pts": 305, "asset": "frame-000002.png"})
        reading["evidence"] = ["frame-000002.png"]
        validate_labels(self.labels, self.frame_map, per_frame=True)
        validate_coverage(coverage, self.frame_map, self.labels, per_frame=True)

        reading.pop("visibility")
        with self.assertRaisesRegex(ValueError, "frame 2 needs a matching evidenced obscured reading"):
            validate_coverage(coverage, self.frame_map, self.labels, per_frame=True)
        reading.update(status="ambiguous", evidence=["frame-000001.png"])
        with self.assertRaisesRegex(ValueError, "per-frame review needs evidence"):
            validate_labels(self.labels, self.frame_map, per_frame=True)

    def test_visibility_causes_distinguish_missing_panel_from_overlay(self):
        row = self.labels["observations"][0]
        entry = self.coverage["fields"]["planning_board.cell"][1]
        row.update(status="obscured", value=None, reason="The carousel view does not show the bench.",
                   visibility="not_displayed")
        entry.update(status="obscured", reason=row["reason"], visibility="not_displayed")
        validate_labels(self.labels, self.frame_map)
        validate_coverage(self.coverage, self.frame_map, self.labels)

        entry["visibility"] = "external_overlay"
        with self.assertRaisesRegex(ValueError, "visibility cause differs"):
            validate_coverage(self.coverage, self.frame_map, self.labels)
        row["evidence"] = []
        with self.assertRaisesRegex(ValueError, "visibility cause needs evidence"):
            validate_labels(self.labels, self.frame_map)
        row.pop("visibility")
        validate_labels(self.labels, self.frame_map)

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

    def test_video_evidence_uses_verified_source_range_and_bytes(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            video = root / "part-002.mp4"
            pinned_bytes = b"transport bytes registered by the verifier"
            video.write_bytes(pinned_bytes)
            self.frame_map["transports"] = [{
                "filename": video.name, "source_frame_range": [2, 4],
                "sha256": sha256(pinned_bytes).hexdigest(),
            }]
            observation = self.labels["observations"][0]
            observation.update(frame=2, pts=305, evidence=[video.name])
            self.labels["events"] = [{
                "type": "reroll", "owner": "pov", "status": "observed",
                "start": {"frame": 2, "pts": 305}, "end": {"frame": 2, "pts": 305},
                "evidence": [video.name],
            }]
            validate_labels(self.labels, self.frame_map, root)
            observation.update(frame=1, pts=200)
            with self.assertRaisesRegex(ValueError, "own|evidence"):
                validate_labels(self.labels, self.frame_map, root)
            observation.update(frame=2, pts=305)
            event = self.labels["events"][0]
            event.update(start={"frame": 1, "pts": 200}, end={"frame": 1, "pts": 200})
            with self.assertRaisesRegex(ValueError, "event-window"):
                validate_labels(self.labels, self.frame_map, root)
            event.update(start={"frame": 2, "pts": 305}, end={"frame": 2, "pts": 305})
            video.write_bytes(b"altered")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                validate_labels(self.labels, self.frame_map, root)

    def test_unknown_cell_cannot_hold_empty(self):
        row = self.labels["observations"][0]
        row["status"] = "obscured"
        row["reason"] = "Covered by a tooltip."
        with self.assertRaisesRegex(ValueError, "null"):
            validate_labels(self.labels, self.frame_map)

    def test_combat_hud_cues_use_ui_change(self):
        point = {"frame": 1, "pts": 200}
        event = {"type": "ui_change", "owner": "pov", "status": "observed",
                 "start": point, "end": point, "evidence": ["frame-000001.png"]}
        for subject in ("combat-banner", "combat-timer-reset"):
            with self.subTest(subject=subject):
                cue = dict(event, subject=subject)
                self.labels["events"] = [cue]
                validate_labels(self.labels, self.frame_map)
                cue["type"] = "combat_start"
                with self.assertRaisesRegex(ValueError, "must use ui_change"):
                    validate_labels(self.labels, self.frame_map)

    def test_first_confirmed_hit_distinguishes_exact_frame_from_uncertain_bounds(self):
        first_hit = {"type": "first_confirmed_hit", "owner": "pov", "status": "observed",
                     "start": {"frame": 1, "pts": 200}, "end": {"frame": 1, "pts": 200},
                     "evidence": ["frame-000001.png"]}
        self.labels["events"] = [first_hit]
        validate_labels(self.labels, self.frame_map)
        first_hit["end"] = {"frame": 2, "pts": 305}
        with self.assertRaisesRegex(ValueError, "first_confirmed_hit needs a single frame"):
            validate_labels(self.labels, self.frame_map)
        first_hit.update(status="ambiguous", reason="The target is hidden until the second frame.")
        validate_labels(self.labels, self.frame_map)

    def test_combat_action_tracks_finish_and_later_impacts(self):
        point = {"frame": 1, "pts": 200}
        impact_point = {"frame": 2, "pts": 305}
        asset = "frame-000001.png"
        exact_finish = {"status": "observed", "start": point, "end": point,
                        "evidence": [asset], "reason": None}
        hidden = {"status": "obscured", "start": None, "end": None,
                  "evidence": [], "reason": "The unit is behind an effect."}
        impact = {"status": "ambiguous", "start": impact_point, "end": impact_point,
                  "evidence": [], "reason": "The shield change has two possible sources.",
                  "target_track_id": "enemy-1", "effect": "shield"}
        attempt = {"kind": "ability_cast", "actor_track_id": "unit-1", "ability": None,
                   "outcome": "completed", "windup": dict(hidden), "active": dict(hidden),
                   "finish": exact_finish, "impacts": [impact]}
        event = {"type": "combat_action", "owner": "pov", "subject": "unit-1:cast-1",
                 "status": "observed", "start": point, "end": impact_point,
                 "evidence": [asset], "action": attempt}
        self.labels["events"] = [event]
        validate_labels(self.labels, self.frame_map)

        self.labels["events"] = [event, dict(event)]
        with self.assertRaisesRegex(ValueError, "duplicate combat_action ID"):
            validate_labels(self.labels, self.frame_map)
        self.labels["events"] = [event]
        event["end"] = point
        with self.assertRaisesRegex(ValueError, "impact outside event bounds"):
            validate_labels(self.labels, self.frame_map)
        event["end"] = impact_point
        attempt["active"] = dict(exact_finish)
        with self.assertRaisesRegex(ValueError, "phases must be ordered"):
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

    def test_observed_pov_economy_must_match_same_frame_rich_label(self):
        base = {"match": {"pov_player_id": "self"}, "snapshots": [{
            "at": {"frame": 1, "pts": 200}, "self": {"gold": {"status": "observed", "value": 25}},
        }]}
        row = dict(self.labels["observations"][0], region="economy", field="gold",
                   subject="gold", owner="pov", value=25)
        labels = dict(self.labels, observations=[row])
        validate_projection(base, labels)
        for damage in ({"owner": "opponent"}, {"frame": 2}, {"value": 26},
                       {"status": "obscured", "value": None}):
            labels["observations"] = [dict(row, **damage)]
            with self.assertRaisesRegex(ValueError, "gold"):
                validate_projection(base, labels)
        labels["observations"] = [row, dict(row, owner="self", subject="another-reading", value=26)]
        with self.assertRaisesRegex(ValueError, "gold"):
            validate_projection(base, labels)

    def test_projection_can_keep_unobserved_fields_missing(self):
        base = {"match": {"pov_player_id": "self"}, "snapshots": [{
            "at": {"frame": 1, "pts": 200}, "self": {"gold": {"status": "obscured", "value": None}},
        }]}
        validate_projection(base, self.labels)
