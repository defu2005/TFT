"""Tests for syncing Drive holdout-sealed manifests cleanly into the repo."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

EVIDENCE_DIR = Path(__file__).resolve().parent
if str(EVIDENCE_DIR) not in sys.path:
    sys.path.insert(0, str(EVIDENCE_DIR))

import drive_manifest  # noqa: E402
import sync_holdout_manifest as syncer  # noqa: E402


def _entry(
    seed: int,
    video_id: str,
    *,
    split: str = "holdout-sealed",
    evidence_kind: str = "real",
    drive_id: str | None = None,
) -> dict:
    sha = f"{seed:064x}"
    url = f"https://www.youtube.com/watch?v={video_id}"
    return {
        "file_name": f"youtube-{video_id}.mp4",
        "sha256": sha,
        "size_bytes": 123456 + seed,
        "split": split,
        "evidence_kind": evidence_kind,
        "patch": "19.x",
        "source": url,
        "drive_file_id": drive_id or f"1DriveFileId_{seed:010d}",
        "recorded_at": "2026-12-06T12:00:00Z",
        "video_id": video_id,
        "canonical_url": url,
    }


def _manifest(split: str, entries: list[dict], *, schema: str = "tft.evidence.manifest.v1", kind: str = "real") -> dict:
    return {"schema": schema, "split": split, "evidence_kind": kind, "entries": entries}


class SyncHoldoutManifestTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

        self.calib_path = self.root / "calibration.manifest.json"
        self.crops_path = self.root / "ocr-crops.manifest.json"
        self.target_path = self.root / "holdout-sealed.manifest.json"
        self.drive_path = self.root / "drive-holdout.manifest.json"
        self.queue_path = self.root / "queue.json"

        calib_entry = _entry(1, "CalibVod001", split="calibration")
        crop_entry = {
            "file_name": f"{2:064x}-gold-000001.png",
            "sha256": f"{2:064x}",
            "size_bytes": 800,
            "split": "ocr-crops",
            "evidence_kind": "real",
            "patch": "19.x",
            "source": "https://www.youtube.com/watch?v=OcrOnlyVod1",
            "source_sha256": f"{3:064x}",
            "drive_file_id": "1CropDriveFile00001",
            "recorded_at": "2026-12-06T12:01:00Z",
            "video_id": "OcrOnlyVod1",
            "canonical_url": "https://www.youtube.com/watch?v=OcrOnlyVod1",
        }
        self.calib_path.write_text(json.dumps(_manifest("calibration", [calib_entry])), encoding="utf-8")
        self.crops_path.write_text(json.dumps(_manifest("ocr-crops", [crop_entry])), encoding="utf-8")

        existing = _entry(10, "HoldoutVodA")
        self.target_path.write_text(json.dumps(_manifest("holdout-sealed", [existing])), encoding="utf-8")
        self.queue_path.write_text(json.dumps({
            "schema": "tft.vod.intake.queue.v1",
            "items": [
                {"platform": "youtube", "video_id": "HoldoutVodA", "canonical_url": "https://www.youtube.com/watch?v=HoldoutVodA", "status": "queued"},
                {"platform": "youtube", "video_id": "HoldoutVodB", "canonical_url": "https://www.youtube.com/watch?v=HoldoutVodB", "status": "queued"},
                {"platform": "youtube", "video_id": "HoldoutVodC", "canonical_url": "https://www.youtube.com/watch?v=HoldoutVodC", "status": "verified", "split": "holdout-sealed"},
                {"platform": "youtube", "video_id": "OtherVod999", "canonical_url": "https://www.youtube.com/watch?v=OtherVod999", "status": "queued"},
            ],
        }), encoding="utf-8")

    def test_merges_new_entries_deduplicates_and_updates_queue_atomically(self):
        drive_entries = [_entry(10, "HoldoutVodA"), _entry(11, "HoldoutVodB"), _entry(12, "HoldoutVodC")]
        self.drive_path.write_text(json.dumps(_manifest("holdout-sealed", drive_entries)), encoding="utf-8")

        dry = syncer.sync_holdout_manifest(
            drive_manifest_path=self.drive_path,
            target_manifest_path=self.target_path,
            calibration_manifest_path=self.calib_path,
            ocr_crops_manifest_path=self.crops_path,
            queue_path=self.queue_path,
            dry_run=True,
        )
        self.assertTrue(dry["dry_run"])
        self.assertEqual(dry["added_entries"], 2)
        self.assertEqual(dry["skipped_duplicates"], 1)
        self.assertEqual(dry["total_entries"], 3)
        # Dry run must leave files untouched
        self.assertEqual(len(json.loads(self.target_path.read_text(encoding="utf-8"))["entries"]), 1)
        self.assertEqual(json.loads(self.queue_path.read_text(encoding="utf-8"))["items"][1]["status"], "queued")

        rc = syncer.main([
            "--drive-manifest", str(self.drive_path),
            "--target-manifest", str(self.target_path),
            "--calibration-manifest", str(self.calib_path),
            "--ocr-crops-manifest", str(self.crops_path),
            "--queue", str(self.queue_path),
        ])
        self.assertEqual(rc, 0)

        merged = json.loads(self.target_path.read_text(encoding="utf-8"))
        self.assertEqual(len(merged["entries"]), 3)
        self.assertEqual(drive_manifest.validate_manifest_doc(merged), [])

        queue_items = {row["video_id"]: row for row in json.loads(self.queue_path.read_text(encoding="utf-8"))["items"]}
        self.assertEqual(queue_items["HoldoutVodA"]["status"], "uploaded")
        self.assertEqual(queue_items["HoldoutVodB"]["status"], "uploaded")
        self.assertEqual(queue_items["HoldoutVodB"]["split"], "holdout-sealed")
        self.assertEqual(queue_items["HoldoutVodC"]["status"], "verified")
        self.assertEqual(queue_items["OtherVod999"]["status"], "queued")

    def test_rejects_calibration_overlap_by_sha_or_alias_without_mutating_files(self):
        overlap_alias = _entry(99, "CalibVod001")
        self.drive_path.write_text(json.dumps(_manifest("holdout-sealed", [overlap_alias])), encoding="utf-8")
        with self.assertRaises(syncer.HoldoutSyncError):
            syncer.sync_holdout_manifest(
                drive_manifest_path=self.drive_path,
                target_manifest_path=self.target_path,
                calibration_manifest_path=self.calib_path,
                ocr_crops_manifest_path=self.crops_path,
                queue_path=self.queue_path,
            )

        overlap_sha = _entry(1, "BrandNewVod1")
        self.drive_path.write_text(json.dumps(_manifest("holdout-sealed", [overlap_sha])), encoding="utf-8")
        with self.assertRaises(syncer.HoldoutSyncError):
            syncer.sync_holdout_manifest(
                drive_manifest_path=self.drive_path,
                target_manifest_path=self.target_path,
                calibration_manifest_path=self.calib_path,
                ocr_crops_manifest_path=self.crops_path,
                queue_path=self.queue_path,
            )
        self.assertEqual(len(json.loads(self.target_path.read_text(encoding="utf-8"))["entries"]), 1)

    def test_rejects_synthetic_wrong_split_wrong_schema_and_queue_split_conflict(self):
        self.drive_path.write_text(
            json.dumps(_manifest("holdout-sealed", [_entry(20, "SynVod", evidence_kind="synthetic")], kind="synthetic")),
            encoding="utf-8",
        )
        with self.assertRaises(syncer.HoldoutSyncError):
            syncer.sync_holdout_manifest(
                drive_manifest_path=self.drive_path,
                target_manifest_path=self.target_path,
                calibration_manifest_path=self.calib_path,
                ocr_crops_manifest_path=self.crops_path,
                queue_path=self.queue_path,
            )

        self.drive_path.write_text(
            json.dumps(_manifest("holdout-sealed", [_entry(20, "BadSchemaVod")], schema="tft.evidence.manifest.v2")),
            encoding="utf-8",
        )
        with self.assertRaises(syncer.HoldoutSyncError):
            syncer.sync_holdout_manifest(
                drive_manifest_path=self.drive_path,
                target_manifest_path=self.target_path,
                calibration_manifest_path=self.calib_path,
                ocr_crops_manifest_path=self.crops_path,
                queue_path=self.queue_path,
            )

        self.drive_path.write_text(json.dumps(_manifest("holdout-sealed", [_entry(21, "ConflictVod")])), encoding="utf-8")
        q_doc = json.loads(self.queue_path.read_text(encoding="utf-8"))
        q_doc["items"].append({"platform": "youtube", "video_id": "ConflictVod", "status": "uploaded", "split": "calibration"})
        self.queue_path.write_text(json.dumps(q_doc), encoding="utf-8")
        with self.assertRaises(syncer.HoldoutSyncError):
            syncer.sync_holdout_manifest(
                drive_manifest_path=self.drive_path,
                target_manifest_path=self.target_path,
                calibration_manifest_path=self.calib_path,
                ocr_crops_manifest_path=self.crops_path,
                queue_path=self.queue_path,
            )
        # Manifest must remain unmutated on queue split conflict
        self.assertEqual(len(json.loads(self.target_path.read_text(encoding="utf-8"))["entries"]), 1)

    def test_validates_live_repo_manifests_in_dry_run(self):
        repo_manifest_dir = drive_manifest.DEFAULT_MANIFEST_DIR
        live_holdout = repo_manifest_dir / "holdout-sealed.manifest.json"
        if not live_holdout.exists():
            self.skipTest("Repo holdout manifest not present")
        rc = syncer.main(["--drive-manifest", str(live_holdout), "--dry-run"])
        self.assertEqual(rc, 0)

    def test_ocr_crops_isolation_wrong_split_alias_conflict_labeled_status_and_new_target(self):
        # 1. Wrong manifest split
        self.drive_path.write_text(
            json.dumps(_manifest("calibration", [_entry(30, "WrongSplitVod", split="calibration")])),
            encoding="utf-8",
        )
        with self.assertRaises(syncer.HoldoutSyncError):
            syncer.sync_holdout_manifest(
                drive_manifest_path=self.drive_path,
                target_manifest_path=self.target_path,
                calibration_manifest_path=self.calib_path,
                ocr_crops_manifest_path=self.crops_path,
                queue_path=self.queue_path,
            )

        # 2. Isolated overlap against ocr-crops.manifest.json (alias, sha256, source_sha256)
        for bad in (_entry(31, "OcrOnlyVod1"), _entry(2, "FreshVodOcrSha"), _entry(3, "FreshVodSrcSha")):
            self.drive_path.write_text(json.dumps(_manifest("holdout-sealed", [bad])), encoding="utf-8")
            with self.assertRaises(syncer.HoldoutSyncError):
                syncer.sync_holdout_manifest(
                    drive_manifest_path=self.drive_path,
                    target_manifest_path=self.target_path,
                    calibration_manifest_path=self.calib_path,
                    ocr_crops_manifest_path=self.crops_path,
                    queue_path=self.queue_path,
                )

        # 3. Intra-manifest alias conflict (same video_id, different sha256)
        self.drive_path.write_text(
            json.dumps(_manifest("holdout-sealed", [_entry(32, "DupAliasVod"), _entry(33, "DupAliasVod")])),
            encoding="utf-8",
        )
        with self.assertRaises(syncer.HoldoutSyncError):
            syncer.sync_holdout_manifest(
                drive_manifest_path=self.drive_path,
                target_manifest_path=self.target_path,
                calibration_manifest_path=self.calib_path,
                ocr_crops_manifest_path=self.crops_path,
                queue_path=self.queue_path,
            )

        # 4. Missing target manifest creation + preserving "labeled" queue status
        q_doc = json.loads(self.queue_path.read_text(encoding="utf-8"))
        q_doc["items"].append({"platform": "youtube", "video_id": "NewLabeledVod", "status": "labeled"})
        self.queue_path.write_text(json.dumps(q_doc), encoding="utf-8")

        new_target = self.root / "new-holdout.manifest.json"
        self.drive_path.write_text(
            json.dumps(_manifest("holdout-sealed", [_entry(34, "NewLabeledVod")])),
            encoding="utf-8",
        )
        res = syncer.sync_holdout_manifest(
            drive_manifest_path=self.drive_path,
            target_manifest_path=new_target,
            calibration_manifest_path=self.calib_path,
            ocr_crops_manifest_path=self.crops_path,
            queue_path=self.queue_path,
        )
        self.assertEqual(res["total_entries"], 1)
        self.assertEqual(len(json.loads(new_target.read_text(encoding="utf-8"))["entries"]), 1)
        items = {row["video_id"]: row for row in json.loads(self.queue_path.read_text(encoding="utf-8"))["items"]}
        self.assertEqual(items["NewLabeledVod"]["status"], "labeled")
        self.assertEqual(items["NewLabeledVod"]["split"], "holdout-sealed")

    def test_validates_target_assignments_duplicate_metadata_backfill_and_non_object_ref_rows(self):
        # 1. Target holdout vod_assignments colliding with calibration rejects sync
        bad_target = self.root / "bad-target-assign.manifest.json"
        target_doc = _manifest("holdout-sealed", [_entry(10, "HoldoutVodA")])
        target_doc["vod_assignments"] = [{"video_id": "CalibVod001", "sha256": f"{1:064x}"}]
        bad_target.write_text(json.dumps(target_doc), encoding="utf-8")
        self.drive_path.write_text(json.dumps(_manifest("holdout-sealed", [_entry(40, "CleanVod40")])), encoding="utf-8")
        with self.assertRaises(syncer.HoldoutSyncError):
            syncer.sync_holdout_manifest(
                drive_manifest_path=self.drive_path,
                target_manifest_path=bad_target,
                calibration_manifest_path=self.calib_path,
                ocr_crops_manifest_path=self.crops_path,
                queue_path=self.queue_path,
            )

        # 2. Duplicate SHA backfills missing video_id/canonical_url so queue row transitions from queued -> uploaded
        legacy_target = self.root / "legacy-holdout.manifest.json"
        legacy_entry = {
            "file_name": "drive-clip-b.mp4",
            "sha256": f"{50:064x}",
            "size_bytes": 999999,
            "split": "holdout-sealed",
            "evidence_kind": "real",
            "patch": "19.x",
            "source": "https://drive.google.com/file/d/1SomeDriveClipB",
            "drive_file_id": "1SomeDriveClipB00001",
            "recorded_at": "2026-12-06T11:00:00Z",
        }
        legacy_target.write_text(json.dumps(_manifest("holdout-sealed", [legacy_entry])), encoding="utf-8")
        self.drive_path.write_text(json.dumps(_manifest("holdout-sealed", [_entry(50, "HoldoutVodB")])), encoding="utf-8")
        res = syncer.sync_holdout_manifest(
            drive_manifest_path=self.drive_path,
            target_manifest_path=legacy_target,
            calibration_manifest_path=self.calib_path,
            ocr_crops_manifest_path=self.crops_path,
            queue_path=self.queue_path,
        )
        self.assertEqual(res["skipped_duplicates"], 1)
        merged_entries = json.loads(legacy_target.read_text(encoding="utf-8"))["entries"]
        self.assertEqual(merged_entries[0]["video_id"], "HoldoutVodB")
        q_items = {row["video_id"]: row for row in json.loads(self.queue_path.read_text(encoding="utf-8"))["items"]}
        self.assertEqual(q_items["HoldoutVodB"]["status"], "uploaded")

        # 3. Non-object rows in reference manifest are rejected
        bad_calib = self.root / "bad-calib.manifest.json"
        bad_calib.write_text(json.dumps(_manifest("calibration", ["not-an-object"])), encoding="utf-8")
        with self.assertRaises(syncer.HoldoutSyncError):
            syncer.sync_holdout_manifest(
                drive_manifest_path=self.drive_path,
                target_manifest_path=self.target_path,
                calibration_manifest_path=bad_calib,
                ocr_crops_manifest_path=self.crops_path,
                queue_path=self.queue_path,
            )

        # 4. drive_doc vod_assignments and sibling vods.manifest.json overlap are rejected
        drive_assign_doc = _manifest("holdout-sealed", [_entry(60, "CleanDriveVod")])
        drive_assign_doc["vod_assignments"] = [{"video_id": "CalibVod001", "sha256": f"{61:064x}"}]
        self.drive_path.write_text(json.dumps(drive_assign_doc), encoding="utf-8")
        with self.assertRaises(syncer.HoldoutSyncError):
            syncer.sync_holdout_manifest(
                drive_manifest_path=self.drive_path,
                target_manifest_path=self.target_path,
                calibration_manifest_path=self.calib_path,
                ocr_crops_manifest_path=self.crops_path,
                queue_path=self.queue_path,
            )

        sibling_vods = self.root / "vods.manifest.json"
        sibling_vods.write_text(json.dumps(_manifest("vods", [_entry(62, "SiblingVod62", split="vods")])), encoding="utf-8")
        self.drive_path.write_text(json.dumps(_manifest("holdout-sealed", [_entry(62, "SiblingVod62")])), encoding="utf-8")
        with self.assertRaises(syncer.HoldoutSyncError):
            syncer.sync_holdout_manifest(
                drive_manifest_path=self.drive_path,
                target_manifest_path=self.target_path,
                calibration_manifest_path=self.calib_path,
                ocr_crops_manifest_path=self.crops_path,
                queue_path=self.queue_path,
            )


if __name__ == "__main__":
    unittest.main()
