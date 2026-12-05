"""Batch intake and crop extraction tests with external tools mocked."""

import hashlib
import json
import pathlib
import tempfile
import unittest
from unittest import mock

import drive_manifest
import extract_hud_crops as crops
import vod_batch_pipeline as batch


class VodBatchTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = pathlib.Path(temporary.name)
        self.queue = self.root / "queue.json"
        self.staging = self.root / "staging"
        self.manifests = self.root / "manifests"
        self.crops = self.root / "crops"
        self.config = self.root / "folders.json"
        self.config.write_text(json.dumps({
            "folders": {"vods": "cal-folder", "holdout-sealed": "sealed-folder",
                        "ocr-crops": "crops-folder"},
            "split_to_folder": {"calibration": "vods", "holdout-sealed": "holdout-sealed"},
        }), encoding="utf-8")

    @staticmethod
    def item(number, status="queued"):
        return {
            "platform": "twitch",
            "video_id": str(number),
            "canonical_url": f"https://www.twitch.tv/videos/{number}",
            "patch": "19.2",
            "status": status,
        }

    def write_queue(self, *items):
        self.queue.write_text(json.dumps({"schema": "tft.vod.intake.queue.v1", "items": items}),
                              encoding="utf-8")

    def statuses(self):
        return [item["status"] for item in json.loads(self.queue.read_text())["items"]]

    def process(self, **kwargs):
        return batch.process_batch(queue_path=self.queue, staging_dir=self.staging,
                                   manifest_dir=self.manifests, config_path=self.config, **kwargs)

    def record(self, split, source, content=b"fixture", **metadata):
        path = self.manifests / f"{split}.manifest.json"
        self.manifests.mkdir(exist_ok=True)
        doc = {"split": split, "evidence_kind": "real", "entries": [{
            "split": split, "source": source, "sha256": hashlib.sha256(content).hexdigest(),
            "drive_file_id": "fixture-drive-id", "evidence_kind": "real", "patch": "19.2",
            "file_name": "existing.bin", "size_bytes": len(content),
            "recorded_at": "2026-01-01T00:00:00Z", **metadata,
        }]}
        path.write_text(json.dumps(doc), encoding="utf-8")
        return path

    @staticmethod
    def download(url, destination):
        destination.write_bytes(url.encode())

    def test_batch_limit_defaults_to_five(self):
        self.write_queue(*(self.item(number) for number in range(7)))
        with mock.patch.object(batch, "download_vod", side_effect=self.download) as download, \
             mock.patch.object(drive_manifest, "upload_to_drive", return_value="drive-id") as upload:
            self.process()
        self.assertEqual(self.statuses(), ["uploaded"] * 5 + ["queued"] * 2)
        self.assertEqual(download.call_count, 5)
        self.assertEqual(upload.call_count, 5)
        self.assertTrue(all(call.args[1] == "cal-folder" for call in upload.call_args_list))
        doc = json.loads((self.manifests / "calibration.manifest.json").read_text())
        self.assertEqual(drive_manifest.validate_manifest_doc(doc), [])
        self.assertEqual({entry["video_id"] for entry in doc["entries"]}, set("01234"))
        self.assertTrue(all(entry["evidence_kind"] == "real" for entry in doc["entries"]))

    def test_split_conflicts_use_id_and_canonical_url_in_all_manifests(self):
        cases = (
            ("calibration", "holdout-sealed", "https://www.twitch.tv/videos/99", {"video_id": "1"}),
            ("holdout-sealed", "calibration", "https://twitch.tv/videos/1?t=30s", {}),
            ("vods", "holdout-sealed", "https://www.twitch.tv/videos/1", {}),
        )
        for existing_split, target, source, metadata in cases:
            with self.subTest(existing_split=existing_split):
                self.write_queue(self.item(1))
                manifest = self.record(existing_split, source, **metadata)
                with mock.patch.object(batch, "download_vod") as download, \
                     mock.patch.object(drive_manifest, "upload_to_drive") as upload:
                    with self.assertRaisesRegex(ValueError, "split_conflict"):
                        self.process(split=target)
                download.assert_not_called()
                upload.assert_not_called()
                self.assertEqual(self.statuses(), ["queued"])
                manifest.unlink()

    def test_legacy_vod_assignment_blocks_holdout_before_download(self):
        self.write_queue(self.item(1))
        self.manifests.mkdir()
        (self.manifests / "vods.manifest.json").write_text(json.dumps({
            "split": "vods",
            "evidence_kind": "real",
            "entries": [],
            "vod_assignments": [{
                "canonical_url": "https://twitch.tv/videos/1?t=30s",
                "crops_pending": True,
            }],
        }), encoding="utf-8")
        original = self.queue.read_bytes()

        with mock.patch.object(batch, "download_vod", side_effect=self.download) as download, \
             mock.patch.object(drive_manifest, "upload_to_drive", return_value="drive-id"):
            with self.assertRaisesRegex(ValueError, "split_conflict"):
                self.process(split="holdout-sealed")

        download.assert_not_called()
        self.assertEqual(self.queue.read_bytes(), original)

    def test_blocked_hash_leaves_queue_and_target_manifest_untouched(self):
        item = self.item(1)
        self.write_queue(item)
        original = self.queue.read_bytes()
        self.record("vods", self.item(2)["canonical_url"], item["canonical_url"].encode())
        digest = hashlib.sha256(item["canonical_url"].encode()).hexdigest()

        for reported_digest in (digest, digest.upper()):
            with self.subTest(reported_digest=reported_digest):
                self.write_queue(item)
                with mock.patch.object(batch, "download_vod", side_effect=self.download), \
                     mock.patch.object(drive_manifest, "compute_sha256", return_value=reported_digest), \
                     mock.patch.object(drive_manifest, "upload_to_drive", return_value="drive-id") as upload:
                    with self.assertRaisesRegex(ValueError, "split_conflict.*SHA-256"):
                        self.process(split="holdout-sealed")
                self.assertEqual(self.queue.read_bytes(), original)
                self.assertFalse((self.manifests / "holdout-sealed.manifest.json").exists())
                upload.assert_not_called()

    def test_same_split_duplicate_is_skipped_without_manifest_or_crops(self):
        item = self.item(1)
        self.write_queue(item)
        manifest = self.record("calibration", self.item(2)["canonical_url"],
                               item["canonical_url"].encode())
        original_manifest = manifest.read_bytes()

        with mock.patch.object(batch, "download_vod", side_effect=self.download), \
             mock.patch.object(drive_manifest, "upload_to_drive", return_value="drive-id") as upload, \
             mock.patch.object(crops, "run_ffmpeg_crop") as ffmpeg:
            result = self.process(extract_crops=True, crops_dir=self.crops)
            retry = self.process(extract_crops=True, crops_dir=self.crops)

        self.assertEqual(result["results"], [{"video_id": "1", "status": "skipped_duplicate"}])
        self.assertEqual(retry["results"], [])
        self.assertEqual(self.statuses(), ["skipped_duplicate"])
        self.assertEqual(manifest.read_bytes(), original_manifest)
        self.assertFalse((self.manifests / "ocr-crops.manifest.json").exists())
        upload.assert_not_called()
        ffmpeg.assert_not_called()

    def test_unknown_queue_status_is_rejected_beyond_batch_limit(self):
        self.write_queue(self.item(1), self.item(2, "unknown"))
        original = self.queue.read_bytes()

        with self.assertRaisesRegex(ValueError, "unknown"):
            self.process(batch_size=1, dry_run=True)

        self.assertEqual(self.queue.read_bytes(), original)

    def test_synthetic_evidence_manifests_are_rejected(self):
        self.write_queue(self.item(1))
        for name in ("holdout-sealed", "calibration", "vods", "ocr-crops"):
            with self.subTest(name=name):
                manifest = self.record(name, "unrelated source")
                doc = json.loads(manifest.read_text(encoding="utf-8"))
                doc["evidence_kind"] = "synthetic"
                manifest.write_text(json.dumps(doc), encoding="utf-8")
                try:
                    with self.assertRaisesRegex(ValueError, "synthetic manifest"):
                        self.process(split="holdout-sealed", dry_run=True)
                finally:
                    manifest.unlink()

    def test_queue_progress_survives_upload_failure_and_preserves_later_statuses(self):
        self.write_queue(self.item(1), self.item(2, "labeled"), self.item(3, "verified"))

        def fail_upload(*_args):
            self.assertEqual(self.statuses(), ["downloaded", "labeled", "verified"])
            raise RuntimeError("upload failed")

        with mock.patch.object(batch, "download_vod", side_effect=self.download), \
             mock.patch.object(drive_manifest, "upload_to_drive", side_effect=fail_upload):
            with self.assertRaisesRegex(RuntimeError, "upload failed"):
                self.process(batch_size=1, split="holdout-sealed")

        with mock.patch.object(batch, "download_vod") as download, \
             mock.patch.object(drive_manifest, "upload_to_drive", return_value="drive-id") as upload:
            with self.assertRaisesRegex(ValueError, "split_conflict"):
                self.process(batch_size=1)
            self.process(batch_size=1, split="holdout-sealed")
        download.assert_not_called()
        self.assertEqual(upload.call_args.args[1], "sealed-folder")
        self.assertEqual(self.statuses(), ["uploaded", "labeled", "verified"])

    def test_dry_run_selects_at_most_batch_size_without_writes_or_external_tools(self):
        self.write_queue(self.item(1), self.item(2))
        original = self.queue.read_bytes()
        with mock.patch.object(batch, "download_vod") as download, \
             mock.patch.object(drive_manifest, "upload_to_drive") as upload, \
             mock.patch.object(crops, "run_ffmpeg_crop") as ffmpeg:
            result = self.process(batch_size=1, dry_run=True, extract_crops=True, crops_dir=self.crops)
        self.assertEqual([item["video_id"] for item in result["results"]], ["1"])
        self.assertEqual(self.queue.read_bytes(), original)
        self.assertFalse(self.staging.exists())
        self.assertFalse(self.manifests.exists())
        self.assertFalse(self.crops.exists())
        download.assert_not_called()
        upload.assert_not_called()
        ffmpeg.assert_not_called()

    def test_split_assignment_survives_queue_refresh_after_upload_failure(self):
        self.write_queue(self.item(1))
        with mock.patch.object(batch, "download_vod", side_effect=self.download), \
             mock.patch.object(drive_manifest, "upload_to_drive", side_effect=RuntimeError("offline")):
            with self.assertRaisesRegex(RuntimeError, "offline"):
                self.process()
        self.write_queue(self.item(1, "downloaded"))
        with self.assertRaisesRegex(ValueError, "split_conflict"):
            self.process(split="holdout-sealed", dry_run=True)

    def test_calibration_crop_failure_can_resume_without_reuploading_video(self):
        self.write_queue(self.item(1))

        def write_png(_video, output):
            (output / "gold.png").write_bytes(b"crop bytes")

        with mock.patch.object(batch, "download_vod", side_effect=self.download) as download, \
             mock.patch.object(drive_manifest, "upload_to_drive", return_value="drive-id") as upload:
            with mock.patch.object(crops, "run_ffmpeg_crop", side_effect=RuntimeError("crop failed")):
                with self.assertRaisesRegex(RuntimeError, "crop failed"):
                    self.process(extract_crops=True, crops_dir=self.crops)
            self.assertEqual(self.statuses(), ["uploaded"])
            with mock.patch.object(crops, "run_ffmpeg_crop", side_effect=write_png):
                self.process(extract_crops=True, crops_dir=self.crops)
        self.assertEqual(self.statuses(), ["uploaded"])
        download.assert_called_once()
        self.assertEqual([call.args[1] for call in upload.call_args_list],
                         ["cal-folder", "crops-folder"])

    def test_rejects_mismatched_queue_id_and_url_before_download(self):
        self.write_queue({**self.item(1), "video_id": "2"})
        with mock.patch.object(batch, "download_vod") as download:
            with self.assertRaisesRegex(ValueError, "Invalid VOD queue item"):
                self.process()
        download.assert_not_called()

    def test_holdout_batch_cannot_extract_crops(self):
        self.write_queue(self.item(1))
        with mock.patch.object(batch, "download_vod") as download:
            with self.assertRaisesRegex(ValueError, "holdout-sealed"):
                self.process(split="holdout-sealed", extract_crops=True)
        download.assert_not_called()

    def extract(self, source=None, **kwargs):
        video = self.root / "local.mp4"
        video.write_bytes(b"source video")
        return crops.extract_hud_crops(
            video, self.crops, canonical_url=source or self.item(1)["canonical_url"],
            manifest_dir=self.manifests, config_path=self.config, **kwargs,
        )

    def test_crop_dedup_uses_png_content_and_existing_manifest(self):
        manifest = self.record("ocr-crops", "https://www.twitch.tv/videos/2", b"old pixels")

        def write_pngs(_video, output):
            (output / "existing.png").write_bytes(b"old pixels")
            (output / "first.png").write_bytes(b"new pixels")
            (output / "copy.png").write_bytes(b"new pixels")

        with mock.patch.object(crops, "run_ffmpeg_crop", side_effect=write_pngs), \
             mock.patch.object(drive_manifest, "upload_to_drive", return_value="crop-id") as upload:
            self.extract()
            self.extract()
        upload.assert_called_once()
        self.assertEqual(upload.call_args.args[1], "crops-folder")
        self.assertEqual(len(list(self.crops.rglob("*.png"))), 1)
        doc = json.loads(manifest.read_text())
        self.assertEqual(drive_manifest.validate_manifest_doc(doc), [])
        self.assertEqual({entry["sha256"] for entry in doc["entries"]},
                         {hashlib.sha256(value).hexdigest() for value in (b"old pixels", b"new pixels")})

    def test_crop_holdout_rejected_by_url_id_or_video_hash_even_in_dry_run(self):
        sealed_url = "https://www.twitch.tv/videos/1"
        cases = (
            (sealed_url, "https://twitch.tv/videos/1?tracking=1", b"unrelated", {}),
            ("unknown source", self.item(2)["canonical_url"], b"unrelated", {"video_id": "2"}),
            (sealed_url, self.item(2)["canonical_url"], b"source video", {}),
        )
        for recorded, supplied, content, metadata in cases:
            with self.subTest(recorded=recorded, supplied=supplied):
                self.record("holdout-sealed", recorded, content, **metadata)
                with mock.patch.object(crops, "run_ffmpeg_crop") as ffmpeg, \
                     mock.patch.object(drive_manifest, "upload_to_drive") as upload:
                    with self.assertRaisesRegex(ValueError, "holdout-sealed"):
                        self.extract(supplied, dry_run=True)
                ffmpeg.assert_not_called()
                upload.assert_not_called()
                self.assertFalse(self.crops.exists())

    def test_crop_dry_run_needs_no_drive_or_config(self):
        self.config.unlink()
        with mock.patch.object(crops, "run_ffmpeg_crop") as ffmpeg, \
             mock.patch.object(drive_manifest, "upload_to_drive") as upload:
            self.extract(dry_run=True)
        ffmpeg.assert_not_called()
        upload.assert_not_called()
        self.assertFalse(self.crops.exists())
        self.assertFalse(self.manifests.exists())


if __name__ == "__main__":
    unittest.main()
