"""Tests for strict per-VOD promotion and merged calibration manifest export."""

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))

import build_calibration_manifest as builder  # noqa: E402
from colab_calibrate_set19 import load_joined_entries, read_join_manifest  # noqa: E402
from tft_hud_ocr.colab_budget import PolicyViolationError  # noqa: E402


class BuildCalibrationManifestTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.crops_manifest = self.root / "ocr-crops.manifest.json"
        self.truth_path = self.root / "all_ground_truth.json"
        self.obs_path = self.root / "observations.json"
        self.out_path = self.root / "labels_set19.manifest.json"

    def _crop_entry(self, video_id: str, suffix: str, tag: str) -> tuple[str, dict]:
        digest = hashlib.sha256(f"{video_id}:{suffix}:{tag}".encode("utf-8")).hexdigest()
        return digest, {
            "file_name": f"{digest}-{suffix}.png",
            "sha256": digest,
            "size_bytes": 128,
            "split": "ocr-crops",
            "evidence_kind": "real",
            "patch": "19.1",
            "video_id": video_id,
        }

    def test_promotes_and_exports_multi_vod_while_filtering_unknown_crops(self):
        d_gold0, e_gold0 = self._crop_entry("0CseJ-zAMdw", "gold-000001", "g0")
        d_lvl, e_lvl = self._crop_entry("0CseJ-zAMdw", "level-000001", "lvl")
        d_stage, e_stage = self._crop_entry("0CseJ-zAMdw", "stage-000001", "stg")
        d_unk, e_unk = self._crop_entry("0CseJ-zAMdw", "gold-000002", "unk")
        d_shop, e_shop = self._crop_entry("CAaL9bik3wM", "shop_slot_1-000001", "gnar")
        d_empty, e_empty = self._crop_entry("CAaL9bik3wM", "shop_slot_3-000001", "empty")

        self.crops_manifest.write_text(json.dumps({
            "split": "ocr-crops",
            "evidence_kind": "real",
            "entries": [e_gold0, e_lvl, e_stage, e_unk, e_shop, e_empty],
        }), encoding="utf-8")
        self.truth_path.write_text(json.dumps({
            "crop_ground_truth": {
                d_gold0: {"field": "gold", "crop_status": "observed", "value": 0},
                d_lvl: {"field": "level", "crop_status": "observed", "value": 4},
                d_stage: {"field": "stage", "crop_status": "observed", "value": "3-2"},
                d_unk: {"field": "gold", "crop_status": "unknown", "value": None},
                d_shop: {"field": "shop_slot_1", "crop_status": "observed", "value": "Gnar"},
                d_empty: {"field": "shop_slot_3", "crop_status": "observed", "value": "empty"},
            }
        }), encoding="utf-8")
        self.obs_path.write_text(json.dumps({
            d_gold0: {"confidence": 91, "correct": True},
            d_lvl: {"confidence": 85, "correct": True},
            d_stage: {"confidence": 72, "correct": False},
            # Even if observations contains an extra unknown entry, shared filtering skips both sides.
            d_unk: {"confidence": 40, "correct": False},
            d_shop: {"confidence": 88, "correct": True},
            d_empty: {"confidence": 65, "correct": False},
        }), encoding="utf-8")

        rc = builder.main([
            "--crops-manifest", str(self.crops_manifest),
            "--ground-truth", str(self.truth_path),
            "--observations", str(self.obs_path),
            "--out", str(self.out_path),
        ])
        self.assertEqual(rc, 0)

        merged = json.loads(self.out_path.read_text(encoding="utf-8"))
        self.assertEqual(merged["split"], "labels")
        self.assertEqual(merged["evidence_kind"], "real")
        shas = {entry["crop_sha256"] for entry in merged["entries"]}
        self.assertEqual(shas, {d_gold0, d_lvl, d_stage, d_shop, d_empty})

        labels = read_join_manifest(self.out_path, "labels")
        self.assertEqual(len(labels), 5)
        joined = load_joined_entries(self.crops_manifest, self.out_path)
        self.assertEqual(len(joined), 5)

    def test_six_identical_hud_rows_avoid_false_frozen_timeline_error(self):
        crops = [
            self._crop_entry("9Fp0ANW4xhk", f"stage-00000{i + 1}", f"identical-{i}")
            for i in range(6)
        ]
        self.crops_manifest.write_text(json.dumps({
            "split": "ocr-crops",
            "evidence_kind": "real",
            "entries": [entry for _, entry in crops],
        }), encoding="utf-8")
        self.truth_path.write_text(json.dumps({
            "crop_ground_truth": {
                digest: {"field": "stage", "crop_status": "observed", "value": "2-1"}
                for digest, _ in crops
            }
        }), encoding="utf-8")
        self.obs_path.write_text(json.dumps({
            digest: {"confidence": 80 + idx, "correct": True}
            for idx, (digest, _) in enumerate(crops)
        }), encoding="utf-8")

        manifest = builder.build_calibration_manifest(
            self.crops_manifest, self.truth_path, self.obs_path, self.out_path,
        )
        self.assertEqual(len(manifest["entries"]), 6)

    def test_all_unknown_or_empty_fails_policy_check(self):
        d_unk, e_unk = self._crop_entry("0CseJ-zAMdw", "gold-000001", "only-unknown")
        self.crops_manifest.write_text(json.dumps({
            "split": "ocr-crops",
            "evidence_kind": "real",
            "entries": [e_unk],
        }), encoding="utf-8")
        self.truth_path.write_text(json.dumps({
            "crop_ground_truth": {
                d_unk: {"field": "gold", "crop_status": "unknown", "value": None},
            }
        }), encoding="utf-8")
        self.obs_path.write_text(json.dumps({
            d_unk: {"confidence": 10, "correct": False},
        }), encoding="utf-8")

        with self.assertRaises(PolicyViolationError):
            builder.build_calibration_manifest(
                self.crops_manifest, self.truth_path, self.obs_path, self.out_path,
            )

        self.crops_manifest.write_text(json.dumps({
            "split": "ocr-crops",
            "evidence_kind": "real",
            "entries": [],
        }), encoding="utf-8")
        with self.assertRaises((PolicyViolationError, ValueError)):
            builder.build_calibration_manifest(
                self.crops_manifest, self.truth_path, self.obs_path, self.out_path,
            )

    def test_rejects_malformed_observed_truth_and_unicode_digits(self):
        bad_cases = [
            ("gold-000001", {"field": "gold", "crop_status": "observed", "value": -1}),
            ("gold-000002", {"field": "gold", "crop_status": "observed", "value": "١٢"}),
            ("level-000001", {"field": "level", "crop_status": "observed", "value": 0}),
            ("stage-000001", {"field": "stage", "crop_status": "observed", "value": "bad"}),
            ("stage-000002", {"field": "stage", "crop_status": "observed", "value": "٢-٣"}),
        ]
        for suffix, truth in bad_cases:
            digest, entry = self._crop_entry("0CseJ-zAMdw", suffix, suffix)
            self.crops_manifest.write_text(json.dumps({
                "split": "ocr-crops",
                "evidence_kind": "real",
                "entries": [entry],
            }), encoding="utf-8")
            self.truth_path.write_text(json.dumps({"crop_ground_truth": {digest: truth}}), encoding="utf-8")
            self.obs_path.write_text(json.dumps({digest: {"confidence": 80, "correct": True}}), encoding="utf-8")
            with self.assertRaises(PolicyViolationError):
                builder.build_calibration_manifest(
                    self.crops_manifest, self.truth_path, self.obs_path, self.out_path,
                )

    def test_rejects_conflicting_vod_url_and_non_fresh_workdir_and_bounds_token(self):
        digest, entry = self._crop_entry("0CseJ-zAMdw", "gold-000001", "conflict")
        entry["canonical_url"] = "https://www.youtube.com/watch?v=DIFFERENTID"
        self.crops_manifest.write_text(json.dumps({
            "split": "ocr-crops",
            "evidence_kind": "real",
            "entries": [entry],
        }), encoding="utf-8")
        self.truth_path.write_text(json.dumps({
            "crop_ground_truth": {digest: {"field": "gold", "crop_status": "observed", "value": 5}}
        }), encoding="utf-8")
        self.obs_path.write_text(json.dumps({digest: {"confidence": 90, "correct": True}}), encoding="utf-8")
        with self.assertRaises(PolicyViolationError):
            builder.build_calibration_manifest(
                self.crops_manifest, self.truth_path, self.obs_path, self.out_path,
            )

        long_token = builder._safe_dir_token("v" * 200)
        self.assertLessEqual(len(long_token), 57)

        del entry["canonical_url"]
        self.crops_manifest.write_text(json.dumps({
            "split": "ocr-crops",
            "evidence_kind": "real",
            "entries": [entry],
        }), encoding="utf-8")
        work_dir = self.root / "work"
        work_dir.mkdir()
        (work_dir / builder._safe_dir_token("youtube/0CseJ-zAMdw")).write_text("collision", encoding="utf-8")
        with self.assertRaises(PolicyViolationError):
            builder.build_calibration_manifest(
                self.crops_manifest, self.truth_path, self.obs_path, self.out_path, work_dir=work_dir,
            )

        dir_work = self.root / "dir_work"
        existing_dir = dir_work / builder._safe_dir_token("youtube/0CseJ-zAMdw")
        existing_dir.mkdir(parents=True)
        (existing_dir / "stale.json").write_text("{}", encoding="utf-8")
        with self.assertRaises(PolicyViolationError):
            builder.build_calibration_manifest(
                self.crops_manifest, self.truth_path, self.obs_path, self.out_path, work_dir=dir_work,
            )

    def test_empty_shop_only_leading_dash_and_numeric_youtube_url_identity(self):
        d_dash, e_dash = self._crop_entry("-abc1234567", "shop_slot_2-000001", "dash-empty")
        d_ytnum, e_ytnum = self._crop_entry("12345678901", "gold-000001", "yt-numeric")
        del e_ytnum["video_id"]
        e_ytnum["canonical_url"] = "https://www.youtube.com/watch?v=12345678901"

        self.crops_manifest.write_text(json.dumps({
            "split": "ocr-crops",
            "evidence_kind": "real",
            "entries": [e_dash, e_ytnum],
        }), encoding="utf-8")
        self.truth_path.write_text(json.dumps({
            "crop_ground_truth": {
                d_dash: {"field": "shop_slot_2", "crop_status": "observed", "value": "empty"},
                d_ytnum: {"field": "gold", "crop_status": "observed", "value": 10},
            }
        }), encoding="utf-8")
        self.obs_path.write_text(json.dumps({
            d_dash: {"confidence": 82, "correct": True},
            d_ytnum: {"confidence": 93, "correct": True},
        }), encoding="utf-8")

        manifest = builder.build_calibration_manifest(
            self.crops_manifest, self.truth_path, self.obs_path, self.out_path,
        )
        shas = {entry["crop_sha256"] for entry in manifest["entries"]}
        self.assertEqual(shas, {d_dash, d_ytnum})

    def test_groups_bare_and_url_equivalent_vods_and_supports_prefixed_crop_video_id(self):
        d_bare, e_bare = self._crop_entry("0CseJ-zAMdw", "gold-000001", "bare")
        d_both, e_both = self._crop_entry("0CseJ-zAMdw", "level-000001", "bare-and-url")
        e_both["canonical_url"] = "https://www.youtube.com/watch?v=0CseJ-zAMdw"
        d_pref, e_pref = self._crop_entry("youtube/0CseJ-zAMdw", "stage-000001", "prefixed")

        self.crops_manifest.write_text(json.dumps({
            "split": "ocr-crops",
            "evidence_kind": "real",
            "entries": [e_bare, e_both, e_pref],
        }), encoding="utf-8")
        self.truth_path.write_text(json.dumps({
            "crop_ground_truth": {
                d_bare: {"field": "gold", "crop_status": "observed", "value": 10},
                d_both: {"field": "level", "crop_status": "observed", "value": 5},
                d_pref: {"field": "stage", "crop_status": "observed", "value": "3-2"},
            }
        }), encoding="utf-8")
        self.obs_path.write_text(json.dumps({
            d_bare: {"confidence": 90, "correct": True},
            d_both: {"confidence": 88, "correct": True},
            d_pref: {"confidence": 86, "correct": True},
        }), encoding="utf-8")

        manifest = builder.build_calibration_manifest(
            self.crops_manifest, self.truth_path, self.obs_path, self.out_path,
        )
        self.assertEqual({e["crop_sha256"] for e in manifest["entries"]}, {d_bare, d_both, d_pref})

        # Same SHA repeated with and without canonical_url resolves to one grouping identity cleanly.
        e_dup_no_url = dict(e_bare)
        e_dup_with_url = {**e_bare, "canonical_url": "https://www.youtube.com/watch?v=0CseJ-zAMdw"}
        self.crops_manifest.write_text(json.dumps({
            "split": "ocr-crops",
            "evidence_kind": "real",
            "entries": [e_dup_no_url, e_dup_with_url],
        }), encoding="utf-8")
        deduped = builder.build_calibration_manifest(
            self.crops_manifest, self.truth_path, self.obs_path, self.out_path,
        )
        self.assertEqual(len(deduped["entries"]), 1)

        # Prefixed Twitch video_id conflicting with promoted YouTube VOD fails closed.
        _, e_mismatch = self._crop_entry("twitch/0CseJ-zAMdw", "gold-000001", "mismatch-plat")
        e_mismatch["sha256"] = d_bare
        e_mismatch["file_name"] = e_bare["file_name"]
        e_mismatch["canonical_url"] = "https://www.youtube.com/watch?v=0CseJ-zAMdw"
        self.crops_manifest.write_text(json.dumps({
            "split": "ocr-crops",
            "evidence_kind": "real",
            "entries": [e_mismatch],
        }), encoding="utf-8")
        with self.assertRaises(PolicyViolationError):
            builder.build_calibration_manifest(
                self.crops_manifest, self.truth_path, self.obs_path, self.out_path,
            )
        from export_calibration_labels import verify_crop_vod
        with self.assertRaises(PolicyViolationError):
            verify_crop_vod(e_mismatch, d_bare, "0CseJ-zAMdw", ["https://www.youtube.com/watch?v=0CseJ-zAMdw"])

    def test_rejects_empty_existing_vod_dir_and_malformed_slashed_vod_id(self):
        digest, entry = self._crop_entry("0CseJ-zAMdw", "gold-000001", "atomic-dir")
        self.crops_manifest.write_text(json.dumps({
            "split": "ocr-crops",
            "evidence_kind": "real",
            "entries": [entry],
        }), encoding="utf-8")
        self.truth_path.write_text(json.dumps({
            "crop_ground_truth": {digest: {"field": "gold", "crop_status": "observed", "value": 7}}
        }), encoding="utf-8")
        self.obs_path.write_text(json.dumps({digest: {"confidence": 91, "correct": True}}), encoding="utf-8")

        work_dir = self.root / "atomic_work"
        (work_dir / builder._safe_dir_token("youtube/0CseJ-zAMdw")).mkdir(parents=True)
        with self.assertRaises(PolicyViolationError):
            builder.build_calibration_manifest(
                self.crops_manifest, self.truth_path, self.obs_path, self.out_path, work_dir=work_dir,
            )

        for bad_vod in ("youtube/", "/abc", "a/b/c"):
            bad_digest, bad_entry = self._crop_entry(bad_vod, "gold-000001", f"bad-{bad_vod}")
            self.crops_manifest.write_text(json.dumps({
                "split": "ocr-crops",
                "evidence_kind": "real",
                "entries": [bad_entry],
            }), encoding="utf-8")
            with self.assertRaises(PolicyViolationError):
                builder.build_calibration_manifest(
                    self.crops_manifest, self.truth_path, self.obs_path, self.out_path,
                )


if __name__ == "__main__":
    unittest.main()
