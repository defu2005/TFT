#!/usr/bin/env python3
"""Unit tests for Wave 5A evidence pipeline (drive_manifest, vod_intake_collector, gdrive_uploader_bridge)."""

from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

EVIDENCE_DIR = pathlib.Path(__file__).resolve().parent
if str(EVIDENCE_DIR) not in sys.path:
    sys.path.insert(0, str(EVIDENCE_DIR))

import drive_manifest  # noqa: E402
import gdrive_uploader_bridge  # noqa: E402
import vod_intake_collector  # noqa: E402


class DriveManifestTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        self.cfg_path = self.root / "folders.json"
        self.manifest_dir = self.root / "manifests"
        drive_manifest.cmd_init_config(
            argparse.Namespace(
                root_id="1RootFolderId1234567890",
                vods_id="1VodsFolderId1234567890",
                holdout_id="1HoldoutFolderId123456",
                ocr_crops_id="1OcrFolderId12345678901",
                labels_id="1LabelsFolderId1234567",
                manifests_id="1ManifestsFolder123456",
                checkpoints_id="1CkptFolderId123456789",
                config=str(self.cfg_path),
            )
        )

    def test_record_and_verify_real_manifest(self) -> None:
        sample = self.root / "clip1.mp4"
        sample.write_bytes(b"real-set19-bytes")
        rc = drive_manifest.main(
            [
                "record",
                str(sample),
                "--split",
                "calibration",
                "--patch",
                "19.2",
                "--source",
                "https://www.twitch.tv/videos/2940354550",
                "--drive-id",
                "1DriveFileIdAbcDef12345",
                "--config",
                str(self.cfg_path),
                "--manifest-dir",
                str(self.manifest_dir),
            ]
        )
        self.assertEqual(rc, 0)
        manifest_file = self.manifest_dir / "calibration.manifest.json"
        self.assertEqual(drive_manifest.main(["verify", str(manifest_file)]), 0)
        doc = json.loads(manifest_file.read_text(encoding="utf-8"))
        self.assertEqual(doc["entries"][0]["sha256"], hashlib.sha256(b"real-set19-bytes").hexdigest())

    def test_reject_synthetic_in_holdout_sealed(self) -> None:
        sample = self.root / "synth.mp4"
        sample.write_bytes(b"synthetic")
        rc = drive_manifest.main(
            [
                "record",
                str(sample),
                "--split",
                "holdout-sealed",
                "--patch",
                "19.2",
                "--source",
                "synthetic://duel",
                "--drive-id",
                "1DriveFileIdAbcDef12345",
                "--evidence-kind",
                "synthetic",
                "--manifest-dir",
                str(self.manifest_dir),
            ]
        )
        self.assertNotEqual(rc, 0)

    def test_reject_mixed_synthetic_and_real_and_bad_sha(self) -> None:
        doc_mixed = {
            "schema": "tft.evidence.manifest.v1",
            "split": "calibration",
            "entries": [
                {
                    "file_name": "a.mp4",
                    "sha256": "a" * 64,
                    "size_bytes": 10,
                    "split": "calibration",
                    "evidence_kind": "real",
                    "patch": "19.1",
                    "source": "https://www.twitch.tv/videos/111",
                    "drive_file_id": "1DriveFileIdAbcDef12345",
                    "recorded_at": "2026-12-05T00:00:00Z",
                },
                {
                    "file_name": "b.mp4",
                    "sha256": "not-a-sha",
                    "size_bytes": 10,
                    "split": "calibration",
                    "evidence_kind": "synthetic",
                    "patch": "19.1",
                    "source": "synthetic://b",
                    "drive_file_id": "1DriveFileIdAbcDef67890",
                    "recorded_at": "2026-12-05T00:00:00Z",
                },
            ],
        }
        errors = drive_manifest.validate_manifest_doc(doc_mixed)
        self.assertTrue(any("invalid sha256" in e for e in errors))
        self.assertTrue(any("mixes evidence_kind" in e for e in errors))


class VodIntakeCollectorTests(unittest.TestCase):
    def test_trusted_registered_source_accepted_and_blocked_source_rejected(self) -> None:
        sources = [
            {
                "url": "https://www.twitch.tv/videos/19190001",
                "status": "registered",
                "title": "Registered source without inline set metadata",
            },
            {
                "url": "https://www.twitch.tv/videos/19190002",
                "status": "blocked",
                "set": 19,
                "title": "Blocked source with otherwise eligible metadata",
            },
        ]

        strict_queue = vod_intake_collector.collect_intake_queue(
            sources,
            target_drive_folder_id="1BHFN3MkupcMjVL0eozyrxn2ylX6c7hOF",
        )
        trusted_queue = vod_intake_collector.collect_intake_queue(
            sources,
            target_drive_folder_id="1BHFN3MkupcMjVL0eozyrxn2ylX6c7hOF",
            trust_registered_sources=True,
        )

        self.assertEqual(strict_queue["items"], [])
        self.assertEqual([item["video_id"] for item in trusted_queue["items"]], ["19190001"])
        self.assertEqual(trusted_queue["stats"]["rejected_non_set19"], 1)

    def test_canonicalization_filtering_unknown_duration_and_allowlist(self) -> None:
        raw_entries = [
            {
                "url": "https://youtu.be/EruDldVOOO4?t=120",
                "title": "TFT Set 19 Challenger VOD",
                "channel": "Kiyoon",
                "patch": "19.2",
                "cookies": "SECRET_SHOULD_STRIP",
                "local_path": "C:/secret/file.mp4",
            },
            {
                "url": "https://twitch.tv/videos/2940354550?t=01h02m",
                "set": 19,
                "title": "High elo climb",
                "duration": 2400,
                "token": "SECRET_TOKEN",
            },
            {
                "url": "https://www.twitch.tv/videos/2940354550",
                "set": 19,
                "title": "Duplicate Twitch URL",
                "duration": 2400,
            },
            {
                "url": "https://www.youtube.com/watch?v=5SgAu_5Opeo",
                "set": 18,
                "title": "Old Set 18 match",
                "duration": 1800,
            },
            {
                "url": "https://www.youtube.com/watch?v=short1234",
                "set": 19,
                "title": "TFT Set 19 too short",
                "duration": 120,
            },
            {
                "url": "https://example.com/not-supported",
                "set": 19,
            },
        ]

        queue = vod_intake_collector.collect_intake_queue(
            raw_entries,
            target_drive_folder_id="1BHFN3MkupcMjVL0eozyrxn2ylX6c7hOF",
            min_duration_sec=600,
            default_patch="19.x",
        )

        self.assertEqual(queue["stats"], {
            "accepted": 2,
            "rejected_non_set19": 1,
            "rejected_duplicate": 1,
            "rejected_invalid": 2,
        })
        items = queue["items"]
        self.assertEqual([(i["platform"], i["video_id"]) for i in items], [
            ("twitch", "2940354550"),
            ("youtube", "EruDldVOOO4"),
        ])
        yt_item = items[1]
        self.assertEqual(yt_item["canonical_url"], "https://www.youtube.com/watch?v=EruDldVOOO4")
        # Unknown duration stays None, never coerced to 0
        self.assertIsNone(yt_item["duration_sec"])
        for forbidden in ("cookies", "local_path", "token"):
            self.assertNotIn(forbidden, yt_item)


class GdriveUploaderBridgeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        self.staging = self.root / "staging"
        self.staging.mkdir()
        self.manifest_dir = self.root / "manifests"
        self.cfg_path = self.root / "folders.json"
        self.cfg_path.write_text(
            json.dumps(
                {
                    "schema": "tft.evidence.drive-folders.v1",
                    "folders": {
                        "root": "1RootId1234567890",
                        "vods": "1BHFN3MkupcMjVL0eozyrxn2ylX6c7hOF",
                        "holdout-sealed": "1Oivt02HmBXE4fBcX3w4NrrCp45gvio78",
                    },
                    "split_to_folder": {
                        "vods": "vods",
                        "calibration": "vods",
                        "holdout-sealed": "holdout-sealed",
                    },
                }
            ),
            encoding="utf-8",
        )
        self.queue_path = self.root / "queue.json"
        self.queue_path.write_text(
            json.dumps(
                {
                    "schema": "tft.vod.intake.queue.v1",
                    "target_drive_folder_id": "1BHFN3MkupcMjVL0eozyrxn2ylX6c7hOF",
                    "items": [
                        {
                            "platform": "twitch",
                            "video_id": "2940354550",
                            "canonical_url": "https://www.twitch.tv/videos/2940354550",
                            "patch": "19.2",
                            "status": "queued",
                        },
                        {
                            "platform": "youtube",
                            "video_id": "Missing999",
                            "canonical_url": "https://www.youtube.com/watch?v=Missing999",
                            "patch": "19.2",
                            "status": "queued",
                        },
                    ],
                }
            ),
            encoding="utf-8",
        )
        self.local_vod = self.staging / "twitch-2940354550.mp4"
        self.local_vod.write_bytes(b"fake-vod-bytes-set19")

    def test_dry_run_does_not_upload_or_create_manifest(self) -> None:
        with mock.patch.object(drive_manifest, "upload_to_drive") as mocked_upload:
            summary = gdrive_uploader_bridge.process_intake_queue(
                queue_path=self.queue_path,
                staging_dir=self.staging,
                split="vods",
                manifest_dir=self.manifest_dir,
                config_path=self.cfg_path,
                dry_run=True,
            )
            mocked_upload.assert_not_called()
        self.assertEqual(summary["counts"]["dry_run_ready"], 1)
        self.assertEqual(summary["counts"]["missing_local_file"], 1)
        self.assertFalse((self.manifest_dir / "vods.manifest.json").exists())

    def test_upload_and_deduplicate_repeat(self) -> None:
        with mock.patch.object(drive_manifest, "upload_to_drive", return_value="1UploadedDriveFileId99") as mocked_upload:
            summary1 = gdrive_uploader_bridge.process_intake_queue(
                queue_path=self.queue_path,
                staging_dir=self.staging,
                split="vods",
                manifest_dir=self.manifest_dir,
                config_path=self.cfg_path,
                dry_run=False,
            )
            self.assertEqual(mocked_upload.call_count, 1)
        self.assertEqual(summary1["counts"]["uploaded"], 1)
        self.assertEqual(summary1["counts"]["missing_local_file"], 1)
        manifest_file = self.manifest_dir / "vods.manifest.json"
        self.assertEqual(drive_manifest.main(["verify", str(manifest_file)]), 0)

        with mock.patch.object(drive_manifest, "upload_to_drive") as mocked_upload2:
            summary2 = gdrive_uploader_bridge.process_intake_queue(
                queue_path=self.queue_path,
                staging_dir=self.staging,
                split="vods",
                manifest_dir=self.manifest_dir,
                config_path=self.cfg_path,
                dry_run=False,
            )
            mocked_upload2.assert_not_called()
        self.assertEqual(summary2["counts"]["skipped_duplicate"], 1)


if __name__ == "__main__":
    unittest.main()
