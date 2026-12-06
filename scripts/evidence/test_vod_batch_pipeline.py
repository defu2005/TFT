"""Batch intake and crop extraction tests with external tools mocked."""

from concurrent.futures import ThreadPoolExecutor, TimeoutError
from contextlib import redirect_stdout
import hashlib
import io
import json
import os
import pathlib
import shutil
import tempfile
from threading import Event
import unittest
from unittest import mock

import drive_manifest
import extract_hud_crops as crops
import gdrive_uploader_bridge as bridge
import vod_batch_pipeline as batch
import vod_intake_collector as collector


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

    def test_tagged_holdout_v1_entry_is_preflighted_with_custom_registry(self):
        self.write_queue({**self.item(77), "set_id": "set19", "patch_id": "19.2",
                          "patch_status": "ambiguous", "ruleset_id": "set19:19.2:live"})
        registry = self.root / "custom-registry.json"
        registry.write_text(json.dumps({"schema": "tft.patch.registry.v1", "patches": []}), encoding="utf-8")
        with mock.patch.object(batch, "download_vod", side_effect=self.download), \
             mock.patch.object(drive_manifest, "upload_to_drive") as upload:
            with self.assertRaisesRegex(ValueError, "before Drive upload"):
                self.process(split="holdout-sealed", patch_registry_path=registry)
        upload.assert_not_called()

    def test_custom_registry_holdout_upload_and_append_use_same_registry(self):
        import patch_registry

        source_patch = next(
            patch for patch in patch_registry.load_patch_registry()["patches"]
            if patch["set_id"] == "set19" and patch["patch_id"] == "19.2-pbe" and patch["environment"] == "pbe"
        )
        custom_patch = json.loads(json.dumps(source_patch))
        custom_patch.update(set_id="set190")
        custom_patch["ruleset_ref"]["ruleset_id"] = "set190:19.2-pbe:pbe"
        custom_patch["ruleset_ref"]["parent_patch_id"] = None
        custom_patch["aliases"] = ["19.2-pbe"]
        custom_registry_dir = self.root / "contracts"
        custom_registry_dir.mkdir()
        for relative in (custom_patch["lexicon_path"], custom_patch["ruleset_ref"]["ruleset_path"]):
            target = custom_registry_dir / pathlib.Path(relative).relative_to("contracts")
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(drive_manifest.REPO_ROOT / relative, target)
        custom_registry = custom_registry_dir / "custom-registry.json"
        custom_registry.write_text(json.dumps({
            "schema": "tft.patch_registry.v1",
            "sets": {"set190": json.loads(json.dumps(
                patch_registry.load_patch_registry()["sets"]["set19"]
            ))},
            "patches": [custom_patch],
        }), encoding="utf-8")
        item = self.item(78)
        item.update(patch="19.2-pbe", set_id="set190", patch_id="19.2-pbe",
                    patch_status="resolved", ruleset_id="set190:19.2-pbe:pbe")
        self.write_queue(item)

        with mock.patch.object(batch, "download_vod", side_effect=self.download), \
             mock.patch.object(drive_manifest, "upload_to_drive", return_value="drive-custom") as upload:
            result = self.process(split="holdout-sealed", patch_registry_path=custom_registry)

        self.assertEqual(result["results"][0]["status"], "uploaded")
        upload.assert_called_once()
        manifest_path = self.manifests / "holdout-sealed.manifest.json"
        doc = crops.read_manifest(manifest_path, "holdout-sealed", registry_path=custom_registry)
        self.assertEqual(doc["schema"], "tft.evidence.manifest.v2")
        self.assertEqual(doc["entries"][0]["drive_file_id"], "drive-custom")

    def test_tagged_holdout_entry_upgrades_existing_v1_manifest(self):
        import patch_registry

        patch = next(patch for patch in patch_registry.load_patch_registry()["patches"]
                     if patch["set_id"] == "set19" and patch["environment"] == "live"
                     and patch["effective_to_utc"] is None)
        item = self.item(79)
        item.update(patch=patch["patch_id"], set_id=patch["set_id"], patch_id=patch["patch_id"],
                    patch_status="resolved", ruleset_id=patch["ruleset_ref"]["ruleset_id"])
        self.write_queue(item)
        self.manifests.mkdir(exist_ok=True)
        manifest_path = self.manifests / "holdout-sealed.manifest.json"
        manifest_path.write_text(json.dumps({
            "schema": "tft.evidence.manifest.v1", "split": "holdout-sealed",
            "evidence_kind": "real", "entries": [],
        }), encoding="utf-8")

        with mock.patch.object(batch, "download_vod", side_effect=self.download), \
             mock.patch.object(drive_manifest, "upload_to_drive", return_value="drive-v1"):
            self.process(split="holdout-sealed")

        doc = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(doc["schema"], "tft.evidence.manifest.v2")
        self.assertEqual(doc["entries"][0]["ruleset_id"], item["ruleset_id"])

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
            manifest = crops.read_manifest(self.manifests / "holdout-sealed.manifest.json", "holdout-sealed")
            self.assertEqual(manifest["vod_assignments"][0]["sha256"],
                             hashlib.sha256(self.item(1)["canonical_url"].encode()).hexdigest())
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

    def test_v2_holdout_metadata_is_validated_before_drive_upload(self):
        self.write_queue(self.item(91))
        self.manifests.mkdir(exist_ok=True)
        (self.manifests / "holdout-sealed.manifest.json").write_text(json.dumps({
            "schema": "tft.evidence.manifest.v2", "split": "holdout-sealed",
            "evidence_kind": "real", "entries": [],
        }), encoding="utf-8")
        with mock.patch.object(batch, "download_vod", side_effect=self.download), \
             mock.patch.object(drive_manifest, "upload_to_drive", return_value="drive-id") as upload:
            with self.assertRaisesRegex(ValueError, "before Drive upload"):
                self.process(split="holdout-sealed")
        upload.assert_not_called()

    def test_v2_holdout_appends_queue_patch_metadata(self):
        import patch_registry
        patch = next(p for p in patch_registry.load_patch_registry()["patches"]
                     if p["set_id"] == "set19" and p["environment"] == "live")
        item = self.item(92)
        item.update(patch=patch["patch_id"], set_id=patch["set_id"], patch_id=patch["patch_id"],
                    patch_status="resolved", ruleset_id=patch["ruleset_ref"]["ruleset_id"])
        self.write_queue(item)
        self.manifests.mkdir(exist_ok=True)
        (self.manifests / "holdout-sealed.manifest.json").write_text(json.dumps({
            "schema": "tft.evidence.manifest.v2", "split": "holdout-sealed",
            "evidence_kind": "real", "entries": [],
        }), encoding="utf-8")
        with mock.patch.object(batch, "download_vod", side_effect=self.download), \
             mock.patch.object(drive_manifest, "upload_to_drive", return_value="drive-id"):
            self.process(split="holdout-sealed")
        entry = json.loads((self.manifests / "holdout-sealed.manifest.json").read_text())["entries"][0]
        self.assertEqual({key: entry[key] for key in ("set_id", "patch_id", "patch_status", "ruleset_id")},
                         {key: item[key] for key in ("set_id", "patch_id", "patch_status", "ruleset_id")})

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
                result = self.process(extract_crops=True, crops_dir=self.crops)
                self.assertEqual(result["crop_errors"], [{
                    "video_id": "1", "canonical_url": self.item(1)["canonical_url"],
                    "error": "crop failed",
                }])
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
        kwargs.setdefault("patch", "19.1")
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

    def test_crop_rejects_ambiguous_metadata_and_stamps_ruleset_provenance(self):
        with self.assertRaisesRegex(ValueError, "patch_status='ambiguous'"):
            self.extract(patch_status="ambiguous")
        def write_png(_video, output):
            (output / "known.png").write_bytes(b"known crop")
        lexicon = pathlib.Path(__file__).resolve().parents[2] / "contracts" / "lexicons" / "set19" / "19.1.json"
        lexicon_sha = hashlib.sha256(lexicon.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        with mock.patch.object(crops, "run_ffmpeg_crop", side_effect=write_png), \
             mock.patch.object(drive_manifest, "upload_to_drive", return_value="crop-id"):
            self.extract(patch="19.x", set_id="set19", patch_id="19.1", patch_status="resolved",
                         ruleset_id="set19:19.1:live", lexicon_path=str(lexicon), lexicon_sha256=lexicon_sha)
        manifest = crops.read_manifest(self.manifests / "ocr-crops.manifest.json", "ocr-crops")
        entry = manifest["entries"][0]
        for field, expected in (("set_id", "set19"), ("patch_id", "19.1"),
                                ("ruleset_id", "set19:19.1:live"), ("lexicon_sha256", lexicon_sha),
                                ("patch_status", "resolved")):
            self.assertEqual(entry[field], expected)

    def test_crop_requires_valid_lexicon_digest_for_v2_metadata(self):
        lexicon = pathlib.Path(__file__).resolve().parents[2] / "contracts" / "lexicons" / "set19" / "19.1.json"
        base = dict(patch_status="resolved", set_id="set19", patch_id="19.1",
                    ruleset_id="set19:19.1:live", lexicon_path=str(lexicon))
        with self.assertRaisesRegex(ValueError, "non-empty"):
            self.extract(**base)
        with self.assertRaisesRegex(ValueError, "sha256 mismatch"):
            self.extract(**base, lexicon_sha256="0" * 64)

    def test_crop_resolves_repo_relative_lexicon_when_cwd_does_not_contain_it(self):
        relative = pathlib.Path("contracts/lexicons/set19/19.1.json")
        lexicon = pathlib.Path(__file__).resolve().parents[2] / relative
        digest = hashlib.sha256(lexicon.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        old_cwd = pathlib.Path.cwd()
        try:
            os.chdir(self.root)
            result = self.extract(
                dry_run=True, set_id="set19", patch_id="19.1", patch_status="resolved",
                ruleset_id="set19:19.1:live", lexicon_path=relative.as_posix(), lexicon_sha256=digest,
            )
        finally:
            os.chdir(old_cwd)
        self.assertTrue(result["dry_run"])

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

    def test_crop_hash_and_ffmpeg_use_same_private_snapshot(self):
        video = self.root / "local.mp4"
        original_hash = drive_manifest.compute_sha256

        def hash_and_change_original(path):
            digest = original_hash(path)
            if path.suffix == ".mp4":
                video.write_bytes(b"changed after hashing")
            return digest

        def write_png(staged, output):
            self.assertNotEqual(staged, video)
            self.assertEqual(staged.read_bytes(), b"source video")
            self.assertEqual(video.read_bytes(), b"changed after hashing")
            (output / "gold.png").write_bytes(b"crop bytes")

        with (
            mock.patch.object(drive_manifest, "compute_sha256", side_effect=hash_and_change_original) as compute,
            mock.patch.object(crops, "run_ffmpeg_crop", side_effect=write_png) as ffmpeg,
            mock.patch.object(drive_manifest, "upload_to_drive", return_value="crop-id"),
        ):
            self.extract()
        self.assertEqual(compute.call_args_list[0].args[0], ffmpeg.call_args.args[0])
        manifest = crops.read_manifest(self.manifests / "ocr-crops.manifest.json", "ocr-crops")
        self.assertEqual(manifest["entries"][0]["source_sha256"],
                         hashlib.sha256(b"source video").hexdigest())

    def test_crop_rechecks_holdout_before_publishing(self):
        def write_png_and_reserve_holdout(_video, output):
            (output / "gold.png").write_bytes(b"crop bytes")
            with crops.evidence_lock(self.manifests):
                self.record("holdout-sealed", self.item(2)["canonical_url"], b"source video")

        with (
            mock.patch.object(crops, "run_ffmpeg_crop", side_effect=write_png_and_reserve_holdout),
            mock.patch.object(drive_manifest, "upload_to_drive") as upload,
        ):
            with self.assertRaisesRegex(ValueError, "holdout-sealed"):
                self.extract()
        upload.assert_not_called()
        self.assertEqual(list(self.crops.rglob("*.png")), [])

    def test_pending_crop_upload_reuses_drive_id_after_append_failure(self):
        journal = self.manifests / ".pending-crop-uploads.json"
        digest = hashlib.sha256(b"crop bytes").hexdigest()
        expected_pending = {digest: {"drive_id": "crop-id", "folder_id": "crops-folder"}}

        def write_png(_video, output):
            (output / "gold.png").write_bytes(b"crop bytes")

        def fail_append(*_args, **_kwargs):
            self.assertEqual(json.loads(journal.read_text(encoding="utf-8")), expected_pending)
            raise OSError("append failed")

        with (
            mock.patch.object(crops, "run_ffmpeg_crop", side_effect=write_png),
            mock.patch.object(drive_manifest, "upload_to_drive", return_value="crop-id") as upload,
        ):
            with mock.patch.object(crops, "append_entry", side_effect=fail_append):
                with self.assertRaisesRegex(OSError, "append failed"):
                    self.extract()
            self.assertEqual(json.loads(journal.read_text(encoding="utf-8")), expected_pending)
            self.assertEqual(list(self.crops.rglob("*.png")), [])
            self.assertEqual(self.extract()["recorded"], 1)

        upload.assert_called_once()
        manifest = crops.read_manifest(self.manifests / "ocr-crops.manifest.json", "ocr-crops")
        self.assertEqual(manifest["entries"][0]["drive_file_id"], "crop-id")
        self.assertFalse(journal.exists() and json.loads(journal.read_text()))

    def test_pending_crop_upload_reuploads_after_folder_change(self):
        def write_png(_video, output):
            (output / "gold.png").write_bytes(b"crop bytes")

        with (
            mock.patch.object(crops, "run_ffmpeg_crop", side_effect=write_png),
            mock.patch.object(drive_manifest, "upload_to_drive", side_effect=["old-id", "new-id"]) as upload,
        ):
            with mock.patch.object(crops, "append_entry", side_effect=OSError("append failed")):
                with self.assertRaisesRegex(OSError, "append failed"):
                    self.extract()

            config = json.loads(self.config.read_text(encoding="utf-8"))
            config["folders"]["ocr-crops"] = "new-crops-folder"
            self.config.write_text(json.dumps(config), encoding="utf-8")
            self.assertEqual(self.extract()["recorded"], 1)

        self.assertEqual([call.args[1] for call in upload.call_args_list],
                         ["crops-folder", "new-crops-folder"])
        manifest = crops.read_manifest(self.manifests / "ocr-crops.manifest.json", "ocr-crops")
        self.assertEqual(manifest["entries"][0]["drive_file_id"], "new-id")

    def test_all_queue_writers_wait_for_shared_lock(self):
        def collect():
            return collector.main([
                "--existing-queue", str(self.queue), "--output", str(self.queue),
                "--config", str(self.config),
            ])

        writers = (
            ("batch", lambda: batch.advance_queue(self.queue, self.item(1), "calibration", "downloaded"),
             "verified"),
            ("bridge", lambda: bridge.process_intake_queue(
                queue_path=self.queue, staging_dir=self.staging, manifest_dir=self.manifests,
                config_path=self.config,
            ), "missing_local_file"),
            ("collector", collect, "verified"),
        )
        for writer, operation, final_status in writers:
            with self.subTest(writer=writer):
                self.write_queue(self.item(1))
                started = Event()

                def run():
                    started.set()
                    return operation()

                with ThreadPoolExecutor(max_workers=1) as pool, redirect_stdout(io.StringIO()):
                    with collector.queue_lock(self.queue):
                        future = pool.submit(run)
                        self.assertTrue(started.wait(2))
                        with self.assertRaises(TimeoutError):
                            future.result(timeout=0.2)
                        self.write_queue(self.item(1, "verified"), self.item(2))
                    future.result(timeout=5)
                second_status = "missing_local_file" if writer == "bridge" else "queued"
                self.assertEqual(self.statuses(), [final_status, second_status])

    def test_digest_reservation_precedes_queue_advance_and_blocks_opposite_split(self):
        item = self.item(1)
        self.write_queue(item)
        digest = hashlib.sha256(item["canonical_url"].encode()).hexdigest()
        manifest_path = self.manifests / "calibration.manifest.json"

        def fail_advance(_path, _item, _split, status):
            self.assertEqual(status, "downloaded")
            self.assertTrue(manifest_path.exists(), "reservation must precede queue advance")
            manifest = crops.read_manifest(manifest_path, "calibration")
            self.assertEqual(manifest["vod_assignments"][0]["sha256"], digest)
            raise OSError("queue write failed")

        with (
            mock.patch.object(batch, "download_vod", side_effect=self.download),
            mock.patch.object(drive_manifest, "upload_to_drive", return_value="drive-id") as upload,
        ):
            with mock.patch.object(batch, "advance_queue", side_effect=fail_advance):
                with self.assertRaisesRegex(OSError, "queue write failed"):
                    self.process()
            upload.assert_not_called()
            self.assertEqual(self.statuses(), ["queued"])

            self.write_queue(self.item(2))
            (self.staging / "twitch-2.mp4").write_bytes(item["canonical_url"].encode())
            with self.assertRaisesRegex(ValueError, "split_conflict.*SHA-256"):
                self.process(split="holdout-sealed")
            upload.assert_not_called()
            self.assertEqual(self.statuses(), ["queued"])

            self.write_queue(item)
            self.process()
            upload.assert_called_once()
            self.assertEqual(self.statuses(), ["uploaded"])

    def test_crop_failure_reports_error_and_runs_remaining_jobs(self):
        self.write_queue(self.item(1), self.item(2))

        def extract(_video, _out_dir, *, video_id, **kwargs):
            if video_id == "1":
                raise RuntimeError("crop failed")

        output = io.StringIO()
        with (
            mock.patch.object(batch, "download_vod", side_effect=self.download),
            mock.patch.object(drive_manifest, "upload_to_drive", return_value="drive-id"),
            mock.patch.object(crops, "extract_hud_crops", side_effect=extract) as crop,
            redirect_stdout(output),
        ):
            status = batch.main([
                "--queue", str(self.queue), "--staging-dir", str(self.staging),
                "--manifest-dir", str(self.manifests), "--config", str(self.config),
                "--crops-dir", str(self.crops), "--extract-crops",
            ])

        self.assertEqual(status, 1)
        self.assertEqual([call.kwargs["video_id"] for call in crop.call_args_list], ["1", "2"])
        self.assertEqual(json.loads(output.getvalue())["crop_errors"], [{
            "video_id": "1", "canonical_url": self.item(1)["canonical_url"], "error": "crop failed",
        }])
        self.assertEqual(self.statuses(), ["uploaded", "uploaded"])
        manifest = crops.read_manifest(self.manifests / "calibration.manifest.json", "calibration")
        first, second = manifest["vod_assignments"]
        self.assertTrue(first["crops_pending"])
        self.assertFalse(second.get("crops_pending"))

    def test_platform_and_max_duration_filters_select_bounded_youtube_vod(self):
        tw = self.item(1)
        yt_missing_dur = {
            "platform": "youtube", "video_id": "missingDur0",
            "canonical_url": "https://www.youtube.com/watch?v=missingDur0",
            "status": "queued", "patch": "19.1",
        }
        yt_nan_dur = {
            "platform": "youtube", "video_id": "nanDurVid01",
            "canonical_url": "https://www.youtube.com/watch?v=nanDurVid01",
            "status": "queued", "patch": "19.1", "duration_sec": float("nan"),
        }
        yt_too_long = {
            "platform": "youtube", "video_id": "tooLongVid1",
            "canonical_url": "https://www.youtube.com/watch?v=tooLongVid1",
            "status": "queued", "patch": "19.1", "duration_sec": 3600,
        }
        yt_fit = {
            "platform": "youtube", "video_id": "fitShort002",
            "canonical_url": "https://www.youtube.com/watch?v=fitShort002",
            "status": "queued", "patch": "19.1", "duration_sec": 900,
        }
        self.write_queue(tw, yt_missing_dur, yt_nan_dur, yt_too_long, yt_fit)
        result = self.process(platform="youtube", max_duration_sec=1500, dry_run=True)
        self.assertEqual([r["video_id"] for r in result["results"]], ["fitShort002"])
        mixed = self.process(batch_size=5, dry_run=True)
        self.assertEqual(len(mixed["results"]), 5)

    def test_crop_interval_and_max_crops_per_vod_cap_uploads(self):
        yt_fit = {
            "platform": "youtube", "video_id": "fitShort002",
            "canonical_url": "https://www.youtube.com/watch?v=fitShort002",
            "status": "queued", "patch": "19.1", "duration_sec": 900,
        }
        self.write_queue(yt_fit)
        recorded_intervals = []

        def write_many_pngs(_video, output, *, interval_seconds=10):
            recorded_intervals.append(interval_seconds)
            for frame in (1, 2):
                for roi in ("gold", "level"):
                    (output / f"{roi}-{frame:06d}.png").write_bytes(f"{roi}-{frame}".encode())
            (output / "stage-000001.png").write_bytes(b"gold-1")

        with mock.patch.object(batch, "download_vod", side_effect=self.download), \
             mock.patch.object(drive_manifest, "upload_to_drive", return_value="drive-id") as upload, \
             mock.patch.object(crops, "run_ffmpeg_crop", side_effect=write_many_pngs):
            result = self.process(
                extract_crops=True, crops_dir=self.crops,
                platform="youtube", max_duration_sec=1500,
                crop_interval_sec=120, max_crops_per_vod=2,
            )

        self.assertEqual(result["results"], [{"video_id": "fitShort002", "status": "uploaded"}])
        self.assertEqual(recorded_intervals, [120])
        # 1 upload for calibration VOD + 2 capped unique crop uploads.
        self.assertEqual(upload.call_count, 3)
        crops_manifest = crops.read_manifest(self.manifests / "ocr-crops.manifest.json", "ocr-crops")
        self.assertEqual(len(crops_manifest["entries"]), 2)
        self.assertEqual([e["file_name"].split("-", 1)[1] for e in crops_manifest["entries"]],
                         ["gold-000001.png", "level-000001.png"])

    def test_min_duration_and_video_ids_filters_and_validation(self):
        yt_short = {
            "platform": "youtube", "video_id": "shortDev001",
            "canonical_url": "https://www.youtube.com/watch?v=shortDev001",
            "status": "queued", "patch": "19.1", "duration_sec": 700,
        }
        yt_dev = {
            "platform": "youtube", "video_id": "devDrop1189",
            "canonical_url": "https://www.youtube.com/watch?v=devDrop1189",
            "status": "queued", "patch": "19.1", "duration_sec": 1189,
        }
        yt_real_1 = {
            "platform": "youtube", "video_id": "realGame001",
            "canonical_url": "https://www.youtube.com/watch?v=realGame001",
            "status": "queued", "patch": "19.1", "duration_sec": 1374,
        }
        yt_real_2 = {
            "platform": "youtube", "video_id": "realGame002",
            "canonical_url": "https://www.youtube.com/watch?v=realGame002",
            "status": "queued", "patch": "19.1", "duration_sec": 1537,
        }
        self.write_queue(yt_short, yt_dev, yt_real_1, yt_real_2)

        r_min = self.process(platform="youtube", min_duration_sec=1300, max_duration_sec=1600, dry_run=True)
        self.assertEqual([r["video_id"] for r in r_min["results"]], ["realGame001", "realGame002"])

        r_ids = self.process(platform="youtube", video_ids="realGame002,shortDev001", dry_run=True)
        self.assertEqual([r["video_id"] for r in r_ids["results"]], ["shortDev001", "realGame002"])

        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = batch.main([
                "--queue", str(self.queue),
                "--staging-dir", str(self.staging),
                "--manifest-dir", str(self.manifests),
                "--config", str(self.config),
                "--platform", "youtube",
                "--min-duration-sec", "1300",
                "--video-ids", "realGame002",
                "--dry-run",
            ])
        self.assertEqual(rc, 0)
        cli_out = json.loads(buf.getvalue())
        self.assertEqual([r["video_id"] for r in cli_out["results"]], ["realGame002"])

        with self.assertRaisesRegex(ValueError, "min_duration_sec cannot exceed max_duration_sec"):
            self.process(min_duration_sec=1500, max_duration_sec=1200, dry_run=True)
        for bad_min in (True, 0, -1, 12.5):
            with self.assertRaisesRegex(ValueError, "min_duration_sec must be a positive integer"):
                self.process(min_duration_sec=bad_min, dry_run=True)
        for bad_ids in (" , ", [], 123, b"abc", [None]):
            with self.assertRaisesRegex(ValueError, "video_ids"):
                self.process(video_ids=bad_ids, dry_run=True)

        self.record("holdout-sealed", yt_real_1["canonical_url"], video_id="realGame001")
        with self.assertRaisesRegex(ValueError, "split_conflict"):
            self.process(split="calibration", platform="youtube", video_ids=["realGame001"], dry_run=True)

    def test_batch_syncs_promoted_v2_schema_and_blocks_subsequent_untagged_holdout(self):
        holdout_path = self.manifests / "holdout-sealed.manifest.json"
        self.manifests.mkdir(exist_ok=True)
        holdout_path.write_text(json.dumps({
            "split": "holdout-sealed", "evidence_kind": "real", "entries": [],
        }), encoding="utf-8")
        tagged = {
            **self.item(81),
            "patch": "19.1b",
            "set_id": "set19",
            "patch_id": "19.1b",
            "patch_status": "resolved",
            "ruleset_id": "set19:19.1b:live",
        }
        untagged = self.item(82)
        self.write_queue(tagged, untagged)

        with mock.patch.object(batch, "download_vod", side_effect=self.download), \
             mock.patch.object(drive_manifest, "upload_to_drive", return_value="drive-81") as upload:
            with self.assertRaisesRegex(ValueError, "before Drive upload"):
                self.process(split="holdout-sealed")

        upload.assert_called_once()
        manifest = json.loads(holdout_path.read_text(encoding="utf-8"))
        self.assertEqual(manifest.get("schema"), "tft.evidence.manifest.v2")
        self.assertEqual(len(manifest["entries"]), 1)
        self.assertEqual(manifest["entries"][0]["video_id"], "81")

    def test_calibration_unresolved_patch_rejected_before_upload_when_extract_crops(self):
        item = {
            **self.item(83),
            "patch": "19.1b",
            "set_id": "set19",
            "patch_id": "19.1b",
            "patch_status": "unresolved",
            "ruleset_id": "set19:19.1b:live",
        }
        self.write_queue(item)
        with mock.patch.object(batch, "download_vod", side_effect=self.download), \
             mock.patch.object(drive_manifest, "upload_to_drive") as upload:
            with self.assertRaisesRegex(ValueError, "patch_status='unresolved'"):
                self.process(extract_crops=True, crops_dir=self.crops)
        upload.assert_not_called()

    def test_valid_item_finishes_crop_extraction_before_later_admission_error(self):
        valid = {
            **self.item(84),
            "patch": "19.1b",
            "set_id": "set19",
            "patch_id": "19.1b",
            "patch_status": "resolved",
            "ruleset_id": "set19:19.1b:live",
        }
        unresolved = {
            **self.item(85),
            "patch": "19.1b",
            "set_id": "set19",
            "patch_id": "19.1b",
            "patch_status": "unresolved",
            "ruleset_id": "set19:19.1b:live",
        }
        self.write_queue(valid, unresolved)
        with mock.patch.object(batch, "download_vod", side_effect=self.download), \
             mock.patch.object(drive_manifest, "upload_to_drive", return_value="drive-84") as upload, \
             mock.patch.object(crops, "extract_hud_crops") as crop:
            with self.assertRaisesRegex(ValueError, "patch_status='unresolved'"):
                self.process(extract_crops=True, crops_dir=self.crops)
        upload.assert_called_once()
        self.assertEqual([call.kwargs["video_id"] for call in crop.call_args_list], ["84"])
        manifest = crops.read_manifest(self.manifests / "calibration.manifest.json", "calibration")
        by_id = {entry["video_id"]: entry for entry in manifest["vod_assignments"]}
        self.assertFalse(by_id["84"].get("crops_pending"))


if __name__ == "__main__":
    unittest.main()
