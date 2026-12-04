"""Synthetic evidence builder and manifest validator tests."""
import copy
import hashlib
import json
from pathlib import Path
import shutil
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
            image = frame(*patterns)
            # Vary the holdout background outside the detector's anchors.
            if split == "evaluation":
                image.paste(120, (8, 8, 24, 16))
            image.save(path)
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

    def set_evaluation_scout(self, image):
        self.manifest["samples"][8].update(image=image.name, sha256=hashlib.sha256(image.read_bytes()).hexdigest())
        self.write(self.manifest)

    def test_image_path_cannot_cross_splits(self):
        self.set_evaluation_scout(self.path.parent / "calibration-2.png")
        with self.assertRaisesRegex(ValueError, "image path crosses"):
            check_bundle(self.path)

    def test_renamed_copy_cannot_cross_splits(self):
        source = self.path.parent / "calibration-2.png"
        duplicate = self.path.parent / "renamed-scout.png"
        shutil.copyfile(source, duplicate)
        self.set_evaluation_scout(duplicate)
        with self.assertRaisesRegex(ValueError, "image SHA-256 crosses"):
            check_bundle(self.path)

    def test_reencoded_pixels_cannot_cross_splits(self):
        source = self.path.parent / "calibration-2.png"
        duplicate = self.path.parent / "reencoded-scout.png"
        with Image.open(source) as image:
            image.convert("RGB").save(duplicate, compress_level=0)
        self.assertNotEqual(hashlib.sha256(source.read_bytes()).digest(), hashlib.sha256(duplicate.read_bytes()).digest())
        self.set_evaluation_scout(duplicate)
        with self.assertRaisesRegex(ValueError, "image pixel digest crosses"):
            check_bundle(self.path)

    def test_each_split_needs_two_successive_planning_frames_in_one_stream(self):
        for split in ("calibration", "evaluation"):
            for case in ("single", "different_stream", "negative_between", "same_path", "reversed"):
                with self.subTest(split=split, case=case):
                    variant = copy.deepcopy(self.manifest)
                    samples = variant["samples"]
                    offset = 0 if split == "calibration" else 6
                    first, second, scout = samples[offset:offset + 3]
                    if case == "single":
                        samples.pop(offset + 1)
                    elif case == "different_stream":
                        stream = next(item for item in variant["streams"] if item["streamId"] == split)
                        variant["streams"].append({**stream, "streamId": f"{split}-other"})
                        second["streamId"] = f"{split}-other"
                    elif case == "negative_between":
                        for field in ("label", "image", "sha256"):
                            second[field], scout[field] = scout[field], second[field]
                    elif case == "same_path":
                        second.update(image=first["image"], sha256=first["sha256"])
                    else:
                        samples[offset:offset + 2] = second, first
                    self.write(variant)
                    reason = "must advance" if case == "reversed" else f"{split}: expected two successive self_planning"
                    with self.assertRaisesRegex(ValueError, reason):
                        check_bundle(self.path)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--write-fixture":
        print(write_fixture(Path(sys.argv[2])))
    else:
        unittest.main()
