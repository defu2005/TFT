"""Synthetic evidence builder and manifest validator tests."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image

from check_set19_calibration_bundle import check_bundle
import test_set19_replay_context as context_fixture
from test_set19_replay_context import BOTTOM, CHECKER, HORIZONTAL, LEFT, VERTICAL, anchor, frame


def write_fixture(root):
    root.mkdir()
    base = context_fixture.ReplayContextTest()
    base.setUp()
    profile = {**base.profile, "occluded": [anchor(BOTTOM, CHECKER)]}
    (root / "profile.json").write_text(json.dumps(profile, indent=2), encoding="utf-8")
    good = ((LEFT, HORIZONTAL), *base.own_view)
    tiles = (
        ("self_planning", good), ("self_planning", good),
        ("scout", (*good, (BOTTOM, VERTICAL))),
        ("combat", ((LEFT, VERTICAL), *base.own_view)),
        ("transition", (*good, (BOTTOM, HORIZONTAL))),
        ("occlusion", (*good, (BOTTOM, CHECKER))),
    )
    manifest = {
        "schemaVersion": "tft.set19.calibration-bundle.v1",
        "source": "synthetic", "live": "NOT_RUN",
        "layout": {"patch": "19.1", "uiScalePercent": 100, "dpiScalePercent": 100,
                   "clientOriginPx": [0, 0], "clientSizePx": [24, 16], "backend": "window"},
        "profile": "profile.json", "streams": [], "samples": [],
    }
    for split in ("calibration", "evaluation"):
        manifest["streams"].append({"streamId": split, "sessionId": f"synthetic-{split}", "split": split,
                                    "timeBase": [1, 1000], "clock": "monotonic_ns"})
        for index, (label, patterns) in enumerate(tiles):
            path = root / f"{split}-{index}.png"
            frame(*patterns).save(path)
            manifest["samples"].append({"streamId": split, "frame": index, "pts": 2100 + index * 50,
                                        "captureStartedNs": 8_000_000 + index * 50_000_000,
                                        "capturedNs": 9_000_000 + index * 50_000_000,
                                        "label": label, "image": path.name,
                                        "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
    path = root / "manifest.json"
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return path


class BundleTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = write_fixture(Path(temp.name) / "fixture")
        self.manifest = json.loads(self.path.read_text())

    def write(self, value):
        self.path.write_text(json.dumps(value), encoding="utf-8")

    def test_synthetic_bundle_is_complete(self):
        report = check_bundle(self.path)
        self.assertEqual((report["status"], report["live"], report["frames"]), ("bundle_valid", "NOT_RUN", 12))

    def test_each_negative_label_is_required_in_holdout(self):
        for label in ("scout", "combat", "transition", "occlusion"):
            with self.subTest(label=label):
                variant = copy.deepcopy(self.manifest)
                variant["samples"] = [row for row in variant["samples"]
                                      if (row["streamId"], row["label"]) != ("evaluation", label)]
                self.write(variant)
                with self.assertRaisesRegex(ValueError, f"evaluation: missing labels: {label}"):
                    check_bundle(self.path)

    def test_optional_candidate_profile_needs_all_negative_groups(self):
        path = self.path.parent / "profile.json"
        profile = json.loads(path.read_text())
        for group in ("scouting", "combat", "transition", "occluded"):
            with self.subTest(group=group):
                candidate = {key: value for key, value in profile.items() if key != group}
                path.write_text(json.dumps(candidate), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, f"profile: missing negative groups: {group}"):
                    check_bundle(self.path)
        del self.manifest["profile"]
        self.write(self.manifest)
        self.assertEqual(check_bundle(self.path)["status"], "bundle_valid")

    def test_duplicate_and_one_coordinate_only_are_rejected(self):
        samples = self.manifest["samples"]
        original = copy.deepcopy(samples[1])
        for fields, reason in (
            ({"frame": 0, "pts": 2100}, "duplicate frame identity"),
            ({"pts": 2100}, "must advance"),
            ({"frame": 0}, "must advance"),
        ):
            with self.subTest(fields=fields):
                samples[1] = {**original, **fields}
                self.write(self.manifest)
                with self.assertRaisesRegex(ValueError, reason):
                    check_bundle(self.path)

    def test_wrong_png_geometry_is_rejected_even_with_matching_hash(self):
        sample = self.manifest["samples"][0]
        image_path = self.path.parent / sample["image"]
        Image.new("L", (32, 16)).save(image_path)
        sample["sha256"] = hashlib.sha256(image_path.read_bytes()).hexdigest()
        self.write(self.manifest)
        with self.assertRaisesRegex(ValueError, "image geometry"):
            check_bundle(self.path)

    def test_capture_clock_must_be_ordered(self):
        self.manifest["samples"][1]["capturedNs"] = 1
        self.write(self.manifest)
        with self.assertRaisesRegex(ValueError, "invalid frame, PTS or capture clock"):
            check_bundle(self.path)

    def test_session_cannot_cross_splits(self):
        first, second = self.manifest["streams"]
        second["sessionId"] = first["sessionId"]
        self.write(self.manifest)
        with self.assertRaisesRegex(ValueError, "session crosses"):
            check_bundle(self.path)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--write-fixture":
        print(write_fixture(Path(sys.argv[2])))
    else:
        unittest.main()
