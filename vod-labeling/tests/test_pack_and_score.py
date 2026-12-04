import unittest
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pack import build_pack
from score import score


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg")
class PackTests(unittest.TestCase):
    def test_short_video_keeps_exact_pts_and_only_claims_decode(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "input.mp4"
            subprocess.run(
                ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=64x64:rate=5:duration=1",
                 "-c:v", "mpeg4", str(source)],
                check=True,
            )
            manifest = build_pack(source, root / "pack", [1, 3])
            self.assertEqual(len(manifest["pts"]), 5)
            self.assertEqual([row["frame"] for row in manifest["images"]], [0, 1, 3, 4])
            self.assertEqual(manifest["semantic_frames_reviewed"], 0)
            for image in manifest["images"]:
                self.assertEqual(manifest["pts"][image["frame"]], image["pts"])
                self.assertTrue((root / "pack" / image["asset"]).is_file())


    def test_dense_selection_keeps_all_frame_pts_and_asset_hashes(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "input.mp4"
            subprocess.run(
                ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=32x32:rate=60:duration=3",
                 "-c:v", "mpeg4", str(source)], check=True,
            )
            with patch("pack.subprocess.run", wraps=subprocess.run) as run:
                manifest = build_pack(source, root / "dense", range(180))
            ffmpeg_extractions = [call for call in run.call_args_list if call.args[0][0] == "ffmpeg"]
            self.assertEqual(len(ffmpeg_extractions), 1, "dense extraction must decode the input once")
            single = build_pack(source, root / "single", [65])
            self.assertEqual([row["frame"] for row in manifest["images"]], list(range(180)))
            self.assertEqual([row["pts"] for row in manifest["images"]], manifest["pts"])
            self.assertEqual(manifest["images"][65], next(row for row in single["images"] if row["frame"] == 65))


class ScoreTests(unittest.TestCase):
    def test_correct_value_for_wrong_owner_is_an_error(self):
        answer = {"observations": [
            {"frame": 4, "region": "economy", "field": "gold", "status": "observed", "owner": "A", "value": 19},
            {"frame": 9, "region": "economy", "field": "gold", "status": "obscured", "owner": None, "value": None},
        ], "events": []}
        submitted = {"observations": [
            dict(answer["observations"][0], owner="B"),
            dict(answer["observations"][1], status="observed", owner="A", value=19),
        ], "events": []}
        result = score(answer, submitted)
        self.assertEqual(result["observations"]["owner_errors"], 1)
        self.assertEqual(result["observations"]["unsupported_observed"], 1)
        self.assertEqual(result["observations"]["correct_visible"], 0)

    def test_case_field_report_counts_wrong_inference_and_unsupported_claim(self):
        row = {"frame": 1, "region": "economy", "field": "gold", "status": "inferred",
               "owner": "A", "value": 7, "case_id": "economy-gap"}
        obscured = dict(row, frame=2, owner=None, status="obscured", value=None)
        missing = dict(row, frame=3)
        truth = {"observations": [row, obscured, missing], "events": []}
        submitted = {"observations": [dict(row, owner="B"), dict(obscured, status="inferred", value=7)],
                     "events": []}
        result, = score(truth, submitted)["observations"]["by_case_field"]
        self.assertEqual(result["case_id"], "economy-gap")
        self.assertEqual(result["expected"], 3)
        self.assertEqual(result["owner_errors"], 1)
        self.assertEqual(result["exact_known"], 0)
        self.assertEqual(result["unsupported_known"], 1)
        self.assertEqual(result["missing_or_abstained_on_known"], 1)

    def test_scores_visibility_cause_separately_from_null_status(self):
        row = {"frame": 1, "region": "economy", "field": "gold", "status": "obscured",
               "owner": "pov", "value": None, "visibility": "not_displayed"}
        truth = {"observations": [row], "events": []}
        submitted = {"observations": [dict(row, visibility="external_overlay")], "events": []}
        stats = score(truth, submitted)["observations"]
        self.assertEqual(stats["status_correct"], 1)
        self.assertEqual(stats["visibility_causes"]["expected"], 1)
        self.assertEqual(stats["visibility_causes"]["correct"], 0)
        self.assertEqual(stats["visibility_causes"]["confusion"], [
            {"expected": "not_displayed", "submitted": "external_overlay", "count": 1}
        ])

    def test_events_use_maximum_one_to_one_matching(self):
        def observation(start, end):
            return {"type": "reroll", "owner": "A", "subject": None, "status": "observed",
                    "start": {"frame": start}, "end": {"frame": end}}

        answer = {"observations": [], "events": [observation(4, 6), observation(8, 9)]}
        submitted = {"observations": [], "events": [observation(5, 9), observation(4, 4), observation(20, 21)]}
        result = score(answer, submitted, tolerance_frames=0)
        self.assertEqual(result["events"]["matched"], 2)
        self.assertEqual(result["events"]["extra"], 1)
        self.assertEqual(result["events"]["matches_wider_than_reference"], 1)

    def test_boolean_does_not_equal_a_numeric_reading(self):
        row = {"frame": 4, "region": "economy", "field": "gold", "status": "observed", "owner": "A", "value": 1}
        counts = score({"observations": [row], "events": []},
                       {"observations": [dict(row, value=True)], "events": []})
        self.assertEqual(counts["observations"]["correct_visible"], 0)

    def test_absent_event_group_does_not_claim_recall(self):
        result = score({"observations": [], "events": []}, {"observations": [], "events": []})
        self.assertIsNone(result["events"]["recall"])

    def test_registered_no_event_windows_count_only_overlapping_eligible_claims(self):
        locked = {
            "observations": [],
            "events": [],
            "no_event_windows": [
                {"case_id": "quiet-shop", "type": "reroll", "range": [40, 50]},
                {"case_id": "quiet-combat", "type": "reroll", "range": [60, 70]},
            ],
        }
        submitted = {"observations": [], "events": [
            {"type": "reroll", "status": "inferred", "start": {"frame": 49}, "end": {"frame": 50}},
            {"type": "reroll", "status": "observed", "start": {"frame": 70}, "end": {"frame": 70}},
            {"type": "buy", "status": "observed", "start": {"frame": 65}, "end": {"frame": 65}},
        ]}
        negative = score(locked, submitted)["events"]["no_event_windows"]
        self.assertEqual((negative["clean"], negative["registered"]), (1, 2))
        self.assertEqual(negative["by_case"][0]["false_claims"], 1)
        self.assertEqual(negative["by_case"][1]["false_claims"], 0)

    def test_wide_event_counts_as_detected_but_not_localized(self):
        def event(start, end):
            return {"type": "reroll", "status": "observed", "owner": "pov", "subject": None,
                    "start": {"frame": start}, "end": {"frame": end}}
        answer = {"source_sha256": "test", "observations": [], "events": [event(660, 660)]}
        wide = dict(answer, events=[event(0, 1199)])
        result = score(answer, wide, tolerance_frames=2)["events"]
        self.assertEqual(result["matched"], 1)
        self.assertEqual(result["matched_endpoint_errors"][0]["start_abs_frame"], 660)
        self.assertEqual(result["matched_endpoint_errors"][0]["interval_iou"], 1 / 1200)
        self.assertEqual(result["localization"]["matched"], 0)
        self.assertEqual(result["groups"]["reroll"]["localization"]["recall"], 0)
        close = dict(answer, events=[event(658, 662)])
        result = score(answer, close, tolerance_frames=2)["events"]
        self.assertEqual(result["localization"]["matched"], 1)
