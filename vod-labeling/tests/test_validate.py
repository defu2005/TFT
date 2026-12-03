import copy
import json
import unittest
from pathlib import Path

from validate import validate_input


class InputValidationTests(unittest.TestCase):
    def setUp(self):
        self.record = json.loads(Path(__file__).with_name("vod-input-v1.example.json").read_text())
        source = self.record["source"]
        self.frame_map = {
            "media_sha256": source["media_sha256"],
            "time_base": source["time_base"],
            "stream_index": source["stream_index"],
            "width": source["width"],
            "height": source["height"],
            "pts": list(range(0, 1500 * source["frame_count"], 1500)),
        }

    def test_valid_upstream_fixture(self):
        validate_input(self.record, self.frame_map)

    def test_coherent_but_wrong_pts_is_rejected(self):
        self.record["evidence"][1]["at"]["pts"] += 1
        self.record["events"][0]["timing"]["at"]["pts"] += 1
        with self.assertRaisesRegex(ValueError, "source PTS"):
            validate_input(self.record, self.frame_map)

    def test_future_before_snapshot_is_rejected(self):
        self.record["snapshots"][0]["at"] = {"frame": 62, "pts": 93000}
        self.record["evidence"][0]["at"] = {"frame": 62, "pts": 93000}
        with self.assertRaisesRegex(ValueError, "before snapshot"):
            validate_input(self.record, self.frame_map)

    def test_snapshot_cannot_read_a_later_frame(self):
        self.record["snapshots"][0]["self"]["gold"]["evidence_ids"] = ["frame-61"]
        with self.assertRaisesRegex(ValueError, "same-frame evidence"):
            validate_input(self.record, self.frame_map)

    def test_inferred_snapshot_cannot_use_future_evidence(self):
        gold = self.record["snapshots"][0]["self"]["gold"]
        gold.update(status="inferred", reason="Later frame", evidence_ids=["frame-61"])
        with self.assertRaisesRegex(ValueError, "future evidence"):
            validate_input(self.record, self.frame_map)

    def test_frame_metadata_must_match_source(self):
        self.frame_map["width"] += 1
        with self.assertRaisesRegex(ValueError, "frame map width"):
            validate_input(self.record, self.frame_map)

    def test_float_frame_index_gets_a_validation_error(self):
        self.record["evidence"][0]["at"]["frame"] = 60.0
        with self.assertRaisesRegex(ValueError, "source PTS"):
            validate_input(self.record, self.frame_map)

    def test_missing_required_event_detail(self):
        del self.record["events"][0]["details"]["shop_slot"]
        validate_input(self.record, self.frame_map)
        with self.assertRaisesRegex(ValueError, "shop_slot"):
            validate_input(self.record, self.frame_map, labeling_profile=True)

    def test_observed_event_cannot_use_reference_only(self):
        self.record["evidence"].append({"id": "guide", "kind": "reference", "locator": "guide", "sha256": None})
        self.record["events"][0]["evidence_ids"] = ["guide"]
        with self.assertRaisesRegex(ValueError, "event-window evidence"):
            validate_input(self.record, self.frame_map)

    def test_explicit_ambiguity_remains_valid(self):
        event = self.record["events"][0]
        event["status"] = "ambiguous"
        event["reason"] = "Card cannot be tracked through animation."
        event["details"]["shop_slot"] = {
            "status": "ambiguous", "value": None, "reason": "Animation", "evidence_ids": [],
        }
        validate_input(self.record, self.frame_map)

    def test_gold_before_cannot_use_later_frame(self):
        self.record["events"][0]["details"]["gold_before"]["evidence_ids"] = ["frame-61"]
        with self.assertRaisesRegex(ValueError, "gold_before.*pre-event"):
            validate_input(self.record, self.frame_map)

    def test_an_image_from_another_frame_cannot_be_relabelled(self):
        self.frame_map["images"] = [
            {**item["at"], "asset": item["asset"], "sha256": item["sha256"]}
            for item in self.record["evidence"]
        ]
        self.record["evidence"][0]["asset"] = self.record["evidence"][1]["asset"]
        self.record["evidence"][0]["sha256"] = self.record["evidence"][1]["sha256"]
        with self.assertRaisesRegex(ValueError, "source pack"):
            validate_input(self.record, self.frame_map)

    def test_inferred_gold_before_cannot_use_an_event_frame(self):
        gold = self.record["events"][0]["details"]["gold_before"]
        gold.update(status="inferred", reason="Later image", evidence_ids=["frame-61"])
        with self.assertRaisesRegex(ValueError, "gold_before.*pre-event"):
            validate_input(self.record, self.frame_map)

    def test_frame_map_must_match_source_identity(self):
        wrong = copy.deepcopy(self.frame_map)
        wrong["media_sha256"] = "f" * 64
        with self.assertRaisesRegex(ValueError, "media_sha256"):
            validate_input(self.record, wrong)


if __name__ == "__main__":
    unittest.main()
