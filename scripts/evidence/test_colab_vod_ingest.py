"""Tests for the direct-to-Drive Colab Set 19 VOD ingester."""

import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import colab_vod_ingest_set19 as ingest
import drive_manifest


class ColabVodIngestTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.queue = self.root / "queue.json"
        self.manifests = self.root / "manifests"
        self.output = self.root / "drive" / "holdout-sealed"
        self.item = {"platform": "youtube", "video_id": "abcDEF12345",
                     "canonical_url": "https://www.youtube.com/watch?v=abcDEF12345",
                     "patch": "19.2", "duration_sec": 600, "status": "queued"}
        self.write_queue(self.item)

    def write_queue(self, *items):
        self.queue.write_text(json.dumps({"schema": ingest.QUEUE_SCHEMA, "items": list(items)}), encoding="utf-8")

    def write_manifest(self, name, split, *, source="https://youtu.be/otherABC123", digest=None, video_id=None):
        self.manifests.mkdir(parents=True, exist_ok=True)
        payload = b"fixture" if digest is None else bytes.fromhex(digest)
        entry = {"file_name": "old.mp4", "sha256": hashlib.sha256(payload).hexdigest() if digest is None else digest,
                 "size_bytes": len(payload), "split": split, "evidence_kind": "real", "patch": "19.2",
                 "source": source, "drive_file_id": "drive-id", "recorded_at": "2026-01-01T00:00:00Z"}
        if video_id:
            entry["video_id"] = video_id
        doc = {"schema": "tft.evidence.manifest.v1", "split": split, "evidence_kind": "real", "entries": [entry]}
        path = self.manifests / f"{name}.manifest.json"
        path.write_text(json.dumps(doc), encoding="utf-8")
        return path

    def test_dry_run_is_bounded_and_does_not_download_or_write(self):
        with mock.patch.object(ingest, "download_vod") as download:
            result = ingest.ingest_batch(queue_path=self.queue, manifest_dir=self.manifests,
                                         drive_output_dir=self.output, batch_size=1, dry_run=True)
        self.assertEqual(result["results"][0]["status"], "dry_run_ready")
        download.assert_not_called()
        self.assertFalse(self.manifests.exists())
        self.assertFalse(self.output.exists())

    def test_calibration_identity_blocks_holdout_before_download(self):
        self.write_manifest("calibration", "calibration", source="https://youtube.com/watch?v=abcDEF12345")
        with mock.patch.object(ingest, "download_vod") as download:
            with self.assertRaisesRegex(ValueError, "split_conflict"):
                ingest.ingest_batch(queue_path=self.queue, manifest_dir=self.manifests,
                                    drive_output_dir=self.output, split="holdout-sealed")
        download.assert_not_called()

    def test_opposite_split_sha_conflict_is_detected_after_download_before_manifest_write(self):
        payload = b"same video bytes"
        digest = hashlib.sha256(payload).hexdigest()
        self.write_manifest("calibration", "calibration", source="https://youtu.be/differentVOD1",
                            digest=digest)
        with mock.patch.object(ingest, "download_vod", side_effect=lambda _url, path: path.write_bytes(payload)):
            with self.assertRaisesRegex(ValueError, "SHA-256 is already assigned"):
                ingest.ingest_batch(queue_path=self.queue, manifest_dir=self.manifests,
                                    drive_output_dir=self.output, split="holdout-sealed")
        self.assertFalse((self.manifests / "holdout-sealed.manifest.json").exists())

    def test_same_split_sha_duplicate_is_skipped(self):
        payload = b"same video bytes"
        digest = hashlib.sha256(payload).hexdigest()
        self.write_manifest("holdout-sealed", "holdout-sealed", source="https://youtu.be/differentVOD1",
                            digest=digest)
        with mock.patch.object(ingest, "download_vod", side_effect=lambda _url, path: path.write_bytes(payload)):
            result = ingest.ingest_batch(queue_path=self.queue, manifest_dir=self.manifests,
                                         drive_output_dir=self.output, split="holdout-sealed")
        self.assertEqual(result["results"][0]["status"], "skipped_duplicate")

    def test_any_manifest_identity_is_skipped_before_download(self):
        self.write_manifest("other", "labels", source="https://youtu.be/abcDEF12345")
        with mock.patch.object(ingest, "download_vod") as download:
            result = ingest.ingest_batch(queue_path=self.queue, manifest_dir=self.manifests,
                                         drive_output_dir=self.output)
        self.assertEqual(result["results"][0]["status"], "skipped_duplicate")
        download.assert_not_called()

    def test_ingests_directly_to_output_and_records_real_manifest(self):
        def write_download(url, path):
            self.assertEqual(url, self.item["canonical_url"])
            path.write_bytes(b"video-data")
        with mock.patch.object(ingest, "download_vod", side_effect=write_download):
            result = ingest.ingest_batch(queue_path=self.queue, manifest_dir=self.manifests,
                                         drive_output_dir=self.output, split="holdout-sealed")
        self.assertEqual(result["results"][0]["status"], "ingested")
        self.assertTrue((self.output / "youtube-abcDEF12345.mp4").is_file())
        manifest = json.loads((self.manifests / "holdout-sealed.manifest.json").read_text())
        self.assertEqual(drive_manifest.validate_manifest_doc(manifest), [])
        self.assertEqual(manifest["entries"][0]["evidence_kind"], "real")
        self.assertEqual(manifest["entries"][0]["sha256"], hashlib.sha256(b"video-data").hexdigest())

    def test_patch_and_duration_filters(self):
        result = ingest.ingest_batch(queue_path=self.queue, manifest_dir=self.manifests,
                                     drive_output_dir=self.output, patch="19.1", dry_run=True)
        self.assertEqual(result["results"], [])

    def test_redownloads_zero_byte_leftover_and_preserves_queue_on_error(self):
        self.output.mkdir(parents=True, exist_ok=True)
        dest = self.output / "youtube-abcDEF12345.mp4"
        dest.write_bytes(b"")

        def write_valid(url, path):
            path.write_bytes(b"fresh-bytes")

        with mock.patch.object(ingest, "download_vod", side_effect=write_valid) as dl:
            result = ingest.ingest_batch(queue_path=self.queue, manifest_dir=self.manifests,
                                         drive_output_dir=self.output, split="calibration")
        dl.assert_called_once()
        self.assertEqual(result["results"][0]["status"], "ingested")

        second = {"platform": "youtube", "video_id": "xyz98765432",
                  "canonical_url": "https://www.youtube.com/watch?v=xyz98765432",
                  "patch": "19.2", "duration_sec": None, "status": "queued"}
        self.write_queue(second)
        with mock.patch.object(ingest, "download_vod", side_effect=RuntimeError("network drop")):
            with self.assertRaisesRegex(RuntimeError, "network drop"):
                ingest.ingest_batch(queue_path=self.queue, manifest_dir=self.manifests,
                                    drive_output_dir=self.output, split="holdout-sealed")
        queue_item = json.loads(self.queue.read_text(encoding="utf-8"))["items"][0]
        self.assertEqual(queue_item["status"], "queued")
        self.assertIsNone(queue_item.get("split"))
        self.assertIsNone(queue_item["duration_sec"])


if __name__ == "__main__":
    unittest.main()
