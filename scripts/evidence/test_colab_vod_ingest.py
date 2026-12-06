"""Tests for the direct-to-Drive Colab Set 19 VOD ingester."""

import hashlib
import json
from pathlib import Path
import subprocess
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

    def test_retryable_bridge_statuses_are_accepted_and_selected(self):
        for status in ("missing_local_file", "failed_upload"):
            with self.subTest(status=status):
                item = {**self.item, "status": status}
                self.write_queue(item)
                self.assertEqual(ingest.read_queue(self.queue), [item])
                selected, _ = ingest.select_batch(
                    [item], batch_size=1, split="holdout-sealed", manifest_docs=[]
                )
                self.assertEqual(selected[0][1], self.item["video_id"])

    def test_ocr_source_hash_blocks_opposite_split_digest_match(self):
        payload = b"source video bytes"
        source_digest = hashlib.sha256(payload).hexdigest()
        crop_digest = "b" * 64
        doc = {"split": "ocr-crops", "entries": [{
            "file_name": "crop.png", "split": "ocr-crops", "video_id": "otherVID12345",
            "sha256": crop_digest, "source_sha256": source_digest, "size_bytes": 1,
            "evidence_kind": "real", "patch": "19.2", "source": "https://youtu.be/otherVID12345",
            "drive_file_id": "drive-id", "recorded_at": "2026-01-01T00:00:00Z",
        }]}
        self.assertEqual(ingest._manifest_identity(doc)[1], {crop_digest, source_digest})
        self.manifests.mkdir(parents=True, exist_ok=True)
        (self.manifests / "ocr-crops.manifest.json").write_text(json.dumps({
            "schema": "tft.evidence.manifest.v1", "split": "ocr-crops",
            "evidence_kind": "real", "entries": doc["entries"],
        }), encoding="utf-8")
        with mock.patch.object(ingest, "download_vod", side_effect=lambda _url, path: path.write_bytes(payload)):
            with self.assertRaisesRegex(ValueError, "SHA-256 is already assigned"):
                ingest.ingest_batch(queue_path=self.queue, manifest_dir=self.manifests,
                                    drive_output_dir=self.output, split="holdout-sealed",
                                    repo_manifest_dir=None)

    def test_terminal_alias_split_conflict_fails_before_download(self):
        terminal = {**self.item, "status": "skipped_duplicate", "split": "calibration"}
        queued = {**self.item, "status": "queued"}
        self.write_queue(terminal, queued)
        with mock.patch.object(ingest, "download_vod") as download:
            with self.assertRaisesRegex(ValueError, "split_conflict"):
                ingest.ingest_batch(queue_path=self.queue, manifest_dir=self.manifests,
                                    drive_output_dir=self.output, split="holdout-sealed")
        download.assert_not_called()
        self.assertFalse((self.manifests / "holdout-sealed.manifest.json").exists())

    def test_legacy_holdout_stays_v1_and_preflight_rejects_before_download(self):
        self.manifests.mkdir(parents=True, exist_ok=True)
        legacy_entry = {"file_name": "legacy.mp4", "sha256": "c" * 64, "size_bytes": 1,
                        "split": "holdout-sealed", "evidence_kind": "real", "patch": "19.1",
                        "source": "https://youtu.be/legacyVID1234", "drive_file_id": "drive-id",
                        "recorded_at": "2026-01-01T00:00:00Z"}
        (self.manifests / "holdout-sealed.manifest.json").write_text(json.dumps({
            "schema": "tft.evidence.manifest.v1", "split": "holdout-sealed",
            "evidence_kind": "real", "entries": [legacy_entry],
        }), encoding="utf-8")
        item = {**self.item, "patch": "19.1b", "patch_id": "19.1b", "patch_status": "resolved",
                "ruleset_id": "set19:19.1b:live", "set_id": "set19"}
        self.write_queue(item)
        with mock.patch.object(ingest, "download_vod", side_effect=lambda _url, path: path.write_bytes(b"new")):
            result = ingest.ingest_batch(queue_path=self.queue, manifest_dir=self.manifests,
                                         drive_output_dir=self.output, split="holdout-sealed")
        self.assertEqual(result["results"][0]["status"], "ingested")
        doc = json.loads((self.manifests / "holdout-sealed.manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(doc["schema"], "tft.evidence.manifest.v1")

        (self.manifests / "holdout-sealed.manifest.json").unlink()
        self.write_queue({**self.item, "patch_status": "resolved", "patch_id": "invalid-patch",
                          "ruleset_id": "invalid-ruleset", "set_id": "19"})
        with mock.patch.object(ingest, "download_vod") as download:
            with self.assertRaisesRegex(ValueError, "Invalid evidence entry"):
                ingest.ingest_batch(queue_path=self.queue, manifest_dir=self.manifests,
                                    drive_output_dir=self.output, split="holdout-sealed")
        download.assert_not_called()

    def test_repo_manifest_dir_supplies_disjointness_and_seeds_only_missing_drive_manifest(self):
        repo = self.root / "repo-manifests"
        repo.mkdir()
        repo_entry = {"file_name": "repo.mp4", "sha256": "d" * 64, "size_bytes": 1,
                      "split": "holdout-sealed", "evidence_kind": "real", "patch": "19.2",
                      "source": "https://youtu.be/repoVID12345", "video_id": "repoVID12345",
                      "drive_file_id": "repo-drive-id", "recorded_at": "2026-01-01T00:00:00Z"}
        repo_doc = {"schema": "tft.evidence.manifest.v1", "split": "holdout-sealed",
                    "evidence_kind": "real", "entries": [repo_entry]}
        (repo / "holdout-sealed.manifest.json").write_text(json.dumps(repo_doc), encoding="utf-8")
        repo_alias_item = {**self.item, "video_id": "repoVID12345",
                           "canonical_url": "https://youtu.be/repoVID12345"}
        self.write_queue(repo_alias_item)
        result = ingest.ingest_batch(queue_path=self.queue, manifest_dir=self.manifests,
                                     drive_output_dir=self.output, repo_manifest_dir=repo)
        self.assertEqual(result["results"][0]["status"], "skipped_duplicate")

        self.write_queue(self.item)
        with mock.patch.object(ingest, "download_vod", side_effect=lambda _url, path: path.write_bytes(b"fresh")):
            ingest.ingest_batch(queue_path=self.queue, manifest_dir=self.manifests,
                                drive_output_dir=self.output, repo_manifest_dir=repo)
        seeded = json.loads((self.manifests / "holdout-sealed.manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(seeded["entries"][0]["file_name"], "repo.mp4")

        newer = {**repo_doc, "entries": [{**repo_entry, "file_name": "drive-newer.mp4",
                                            "video_id": "unrelatedVID123"}]}
        (self.manifests / "holdout-sealed.manifest.json").write_text(json.dumps(newer), encoding="utf-8")
        self.write_queue({**self.item, "video_id": "anotherVID12345",
                          "canonical_url": "https://youtu.be/anotherVID12345"})
        with mock.patch.object(ingest, "download_vod", side_effect=lambda _url, path: path.write_bytes(b"another")):
            ingest.ingest_batch(queue_path=self.queue, manifest_dir=self.manifests,
                                drive_output_dir=self.output, repo_manifest_dir=repo)
        drive_doc = json.loads((self.manifests / "holdout-sealed.manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(drive_doc["entries"][0]["file_name"], "drive-newer.mp4")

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

    def test_missing_repo_manifest_dir_fails_before_download(self):
        missing_repo = self.root / "missing-repo-manifests"
        with mock.patch.object(ingest, "download_vod") as dl:
            with self.assertRaisesRegex(ValueError, "Repository manifest directory does not exist"):
                ingest.ingest_batch(queue_path=self.queue, manifest_dir=self.manifests,
                                    drive_output_dir=self.output, repo_manifest_dir=missing_repo)
        dl.assert_not_called()

    def test_legacy_holdout_rejects_invalid_v2_patch_metadata_before_download(self):
        self.write_manifest("holdout-sealed", "holdout-sealed", source="https://youtu.be/legacyVID1111")
        bad_tagged = {**self.item, "patch": "19.1b", "set_id": "set19", "patch_id": "19.1b",
                      "patch_status": "ambiguous", "ruleset_id": "set19:19.1b:live"}
        self.write_queue(bad_tagged)
        with mock.patch.object(ingest, "download_vod") as dl:
            with self.assertRaisesRegex(ValueError, "Invalid evidence entry"):
                ingest.ingest_batch(queue_path=self.queue, manifest_dir=self.manifests,
                                    drive_output_dir=self.output, split="holdout-sealed")
        dl.assert_not_called()

        valid_tagged = {**self.item, "patch": "19.1b", "set_id": "set19", "patch_id": "19.1b",
                        "patch_status": "resolved", "ruleset_id": "set19:19.1b:live"}
        self.write_queue(valid_tagged)
        with mock.patch.object(ingest, "download_vod", side_effect=lambda _url, path: path.write_bytes(b"ok")):
            res = ingest.ingest_batch(queue_path=self.queue, manifest_dir=self.manifests,
                                      drive_output_dir=self.output, split="holdout-sealed")
        self.assertEqual(res["results"][0]["status"], "ingested")
        doc = json.loads((self.manifests / "holdout-sealed.manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(doc["schema"], "tft.evidence.manifest.v1")
        self.assertEqual(doc["entries"][1]["ruleset_id"], "set19:19.1b:live")

    def test_notebook_bootstrap_reconciles_dirty_queue_on_retained_runtime(self):
        nb_path = Path(__file__).with_name("colab_vod_ingest_set19.ipynb")
        nb = json.loads(nb_path.read_text(encoding="utf-8"))
        bootstrap_cell = next(cell for cell in nb["cells"] if cell["id"] == "bootstrap-repo")
        source = "".join(bootstrap_cell["source"])

        git_root = self.root / "git-test"
        origin = git_root / "origin.git"
        author = git_root / "author"
        colab_clone = git_root / "colab"
        origin.mkdir(parents=True)
        subprocess.run(["git", "init", "--bare", str(origin)], check=True, capture_output=True)
        subprocess.run(["git", "clone", str(origin), str(author)], check=True, capture_output=True)
        for cmd in (
            ["git", "-C", str(author), "config", "user.email", "ci@example.com"],
            ["git", "-C", str(author), "config", "user.name", "CI"],
        ):
            subprocess.run(cmd, check=True, capture_output=True)

        q_rel = Path("compute-queue/vod-intake/queue.json")
        (author / q_rel).parent.mkdir(parents=True, exist_ok=True)
        # Copy scripts/evidence modules needed by reconciled locked write if run standalone.
        (author / "scripts" / "evidence").mkdir(parents=True, exist_ok=True)
        for mod_name in ("extract_hud_crops.py", "vod_intake_collector.py", "drive_manifest.py", "patch_registry.py"):
            src_mod = Path(__file__).with_name(mod_name)
            if src_mod.exists():
                (author / "scripts" / "evidence" / mod_name).write_text(src_mod.read_text(encoding="utf-8"), encoding="utf-8")
        initial_queue = {
            "schema": ingest.QUEUE_SCHEMA,
            "items": [
                {"platform": "youtube", "video_id": "vidUploaded1", "canonical_url": "https://www.youtube.com/watch?v=vidUploaded1", "patch": "19.1", "status": "queued"},
                {"platform": "youtube", "video_id": "vidSkipped2", "canonical_url": "https://www.youtube.com/watch?v=vidSkipped2", "status": "queued"},
                {"platform": "youtube", "video_id": "vidQueued3", "canonical_url": "https://www.youtube.com/watch?v=vidQueued3", "status": "queued"},
            ],
        }
        (author / q_rel).write_text(json.dumps(initial_queue, indent=2), encoding="utf-8")
        subprocess.run(["git", "-C", str(author), "add", "."], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(author), "commit", "-m", "init"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(author), "push", "origin", "HEAD"], check=True, capture_output=True)
        subprocess.run(["git", "clone", str(origin), str(colab_clone)], check=True, capture_output=True)

        # Simulate prior Colab batch mutating queue.json locally while upstream updates patch & adds rows.
        local_queue = json.loads((colab_clone / q_rel).read_text(encoding="utf-8"))
        local_queue["items"][0]["status"] = "uploaded"
        local_queue["items"][0]["split"] = "holdout-sealed"
        local_queue["items"][1]["status"] = "skipped_duplicate"
        (colab_clone / q_rel).write_text(json.dumps(local_queue, indent=2), encoding="utf-8")

        remote_queue = json.loads((author / q_rel).read_text(encoding="utf-8"))
        remote_queue["items"][0]["patch"] = "19.2"
        remote_queue["items"].append({"platform": "youtube", "video_id": "vidNewUpstream4", "canonical_url": "https://www.youtube.com/watch?v=vidNewUpstream4", "status": "queued"})
        (author / q_rel).write_text(json.dumps(remote_queue, indent=2), encoding="utf-8")
        subprocess.run(["git", "-C", str(author), "add", str(q_rel)], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(author), "commit", "-m", "upstream queue"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(author), "push"], check=True, capture_output=True)

        patched_src = source.replace(
            "REPO_ROOT = Path('/content/tft-coach-monorepo')",
            f"REPO_ROOT = Path({repr(str(colab_clone))})",
        )
        # Skip pip install; first test that a failed git pull restores the local queue.
        real_run = subprocess.run

        def fail_pull_run(cmd, *args, **kwargs):
            if "pull" in cmd:
                raise subprocess.CalledProcessError(1, cmd)
            if len(cmd) >= 4 and cmd[1:4] == ["-m", "pip", "install"]:
                return subprocess.CompletedProcess(cmd, 0)
            return real_run(cmd, *args, **kwargs)

        with mock.patch("subprocess.run", side_effect=fail_pull_run):
            with self.assertRaises(subprocess.CalledProcessError):
                exec(compile(patched_src, str(nb_path), "exec"), {})
        restored = json.loads((colab_clone / q_rel).read_text(encoding="utf-8"))
        restored_statuses = {row["video_id"]: row["status"] for row in restored["items"]}
        self.assertEqual(restored_statuses["vidUploaded1"], "uploaded")
        self.assertEqual(restored_statuses["vidSkipped2"], "skipped_duplicate")
        self.assertFalse((colab_clone / q_rel).with_name("queue.json.prepull.bak").exists())

        # Failed pull after an interrupted checkout: backup-only terminal rows survive and higher rank wins.
        bak_with_extra = json.loads(json.dumps(restored))
        bak_with_extra["items"].append({
            "platform": "youtube",
            "video_id": "vidBackupOnly5",
            "canonical_url": "https://www.youtube.com/watch?v=vidBackupOnly5",
            "status": "uploaded",
        })
        (colab_clone / q_rel).with_name("queue.json.prepull.bak").write_text(
            json.dumps(bak_with_extra, indent=2), encoding="utf-8"
        )
        checked_out = json.loads(json.dumps(initial_queue))
        checked_out["items"][0]["status"] = "skipped_duplicate"
        (colab_clone / q_rel).write_text(json.dumps(checked_out, indent=2), encoding="utf-8")
        with mock.patch("subprocess.run", side_effect=fail_pull_run):
            with self.assertRaises(subprocess.CalledProcessError):
                exec(compile(patched_src, str(nb_path), "exec"), {})
        restored_after_interrupt = json.loads((colab_clone / q_rel).read_text(encoding="utf-8"))
        restored_map = {r["video_id"]: r["status"] for r in restored_after_interrupt["items"]}
        self.assertEqual(restored_map["vidUploaded1"], "uploaded")
        self.assertEqual(restored_map["vidBackupOnly5"], "uploaded")

        # Simulate newer live queue progress plus a stale backup left from an interrupted run.
        restored["items"][2]["status"] = "uploaded"
        (colab_clone / q_rel).write_text(json.dumps(restored, indent=2), encoding="utf-8")
        stale_bak = json.loads(json.dumps(initial_queue))
        stale_bak["items"][0]["status"] = "uploaded"
        (colab_clone / q_rel).with_name("queue.json.prepull.bak").write_text(json.dumps(stale_bak), encoding="utf-8")

        def fake_run(cmd, *args, **kwargs):
            if len(cmd) >= 4 and cmd[1:4] == ["-m", "pip", "install"]:
                return subprocess.CompletedProcess(cmd, 0)
            return real_run(cmd, *args, **kwargs)

        with mock.patch("subprocess.run", side_effect=fake_run):
            exec(compile(patched_src, str(nb_path), "exec"), {})

        merged = json.loads((colab_clone / q_rel).read_text(encoding="utf-8"))
        by_id = {row["video_id"]: row for row in merged["items"]}
        self.assertEqual(by_id["vidUploaded1"]["status"], "uploaded")
        self.assertEqual(by_id["vidUploaded1"]["split"], "holdout-sealed")
        self.assertEqual(by_id["vidUploaded1"]["patch"], "19.2")
        self.assertEqual(by_id["vidSkipped2"]["status"], "skipped_duplicate")
        self.assertEqual(by_id["vidQueued3"]["status"], "uploaded")
        self.assertEqual(by_id["vidNewUpstream4"]["status"], "queued")

    def test_continue_on_error_isolates_failed_download_and_completes_rest_of_batch(self):
        bad_item = {
            "platform": "youtube",
            "video_id": "badVOD12345",
            "canonical_url": "https://www.youtube.com/watch?v=badVOD12345",
            "patch": "19.2",
            "duration_sec": 600,
            "status": "queued",
        }
        good_item = {**self.item}
        self.write_queue(bad_item, good_item)
        receipt = self.output / "ingest-receipt.json"

        def flaky_download(url, path):
            if "badVOD12345" in url:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"corrupt-partial")
                raise subprocess.CalledProcessError(1, ["yt-dlp", url])
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"good-video-bytes")

        with mock.patch.object(ingest, "download_vod", side_effect=flaky_download):
            rc = ingest.main([
                "--queue", str(self.queue),
                "--manifest-dir", str(self.manifests),
                "--drive-output-dir", str(self.output),
                "--split", "holdout-sealed",
                "--batch-size", "2",
                "--output-receipt", str(receipt),
                "--continue-on-error",
            ])
        self.assertEqual(rc, 0)
        self.assertFalse((self.output / "youtube-badVOD12345.mp4").exists())
        self.assertTrue((self.output / "youtube-abcDEF12345.mp4").is_file())
        receipt_doc = json.loads(receipt.read_text(encoding="utf-8"))
        statuses = {r["video_id"]: r["status"] for r in receipt_doc["results"]}
        self.assertEqual(statuses, {"badVOD12345": "failed_download", "abcDEF12345": "ingested"})
        manifest = json.loads((self.manifests / "holdout-sealed.manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(len(manifest["entries"]), 1)
        self.assertEqual(manifest["entries"][0]["video_id"], "abcDEF12345")
        queue_rows = {row["video_id"]: row for row in json.loads(self.queue.read_text(encoding="utf-8"))["items"]}
        self.assertEqual(queue_rows["badVOD12345"]["status"], "queued")
        self.assertIsNone(queue_rows["badVOD12345"].get("split"))
        self.assertEqual(queue_rows["abcDEF12345"]["status"], "uploaded")
        self.assertEqual(queue_rows["abcDEF12345"]["split"], "holdout-sealed")

    def test_continue_on_error_records_unlink_cleanup_failure_without_aborting_batch(self):
        bad_item = {
            "platform": "youtube",
            "video_id": "badUnlink12",
            "canonical_url": "https://www.youtube.com/watch?v=badUnlink12",
            "patch": "19.2",
            "duration_sec": 600,
            "status": "queued",
        }
        good_item = {**self.item}
        self.write_queue(bad_item, good_item)
        receipt = self.output / "ingest-receipt.json"
        bad_dest = self.output / ".downloading-youtube-badUnlink12.mp4"
        final_bad = self.output / "youtube-badUnlink12.mp4"
        orig_unlink = Path.unlink

        def flaky_download(url, path):
            path.parent.mkdir(parents=True, exist_ok=True)
            if "badUnlink12" in url:
                path.write_bytes(b"corrupt")
                raise subprocess.CalledProcessError(1, ["yt-dlp", url])
            path.write_bytes(b"good-video-bytes")

        def fail_bad_unlink(path_self, *args, **kwargs):
            if path_self == bad_dest:
                raise OSError("drive read-only unlink refused")
            return orig_unlink(path_self, *args, **kwargs)

        with mock.patch.object(ingest, "download_vod", side_effect=flaky_download), \
                mock.patch.object(Path, "unlink", fail_bad_unlink):
            rc = ingest.main([
                "--queue", str(self.queue),
                "--manifest-dir", str(self.manifests),
                "--drive-output-dir", str(self.output),
                "--split", "holdout-sealed",
                "--batch-size", "2",
                "--output-receipt", str(receipt),
                "--continue-on-error",
            ])
        self.assertEqual(rc, 0)
        self.assertFalse(final_bad.exists())
        receipt_doc = json.loads(receipt.read_text(encoding="utf-8"))
        by_id = {r["video_id"]: r for r in receipt_doc["results"]}
        self.assertEqual(by_id["badUnlink12"]["status"], "failed_download")
        self.assertIn("returned non-zero exit status 1", by_id["badUnlink12"]["error"])
        self.assertIn("cleanup failed: drive read-only unlink refused", by_id["badUnlink12"]["error"])
        self.assertEqual(by_id["abcDEF12345"]["status"], "ingested")

    def test_incremental_receipt_persists_earlier_outcomes_before_fatal_split_conflict(self):
        payload = b"same-calibration-video"
        self.write_manifest("calibration", "calibration", source="https://youtu.be/otherCalib1",
                            digest=hashlib.sha256(payload).hexdigest())
        first_fail = {
            "platform": "youtube",
            "video_id": "firstFail12",
            "canonical_url": "https://www.youtube.com/watch?v=firstFail12",
            "patch": "19.2",
            "duration_sec": 600,
            "status": "queued",
        }
        conflict_item = {
            "platform": "youtube",
            "video_id": "conflict234",
            "canonical_url": "https://www.youtube.com/watch?v=conflict234",
            "patch": "19.2",
            "duration_sec": 600,
            "status": "queued",
        }
        self.write_queue(first_fail, conflict_item)
        receipt = self.output / "ingest-receipt.json"

        def scripted_download(url, path):
            path.parent.mkdir(parents=True, exist_ok=True)
            if "firstFail12" in url:
                raise RuntimeError("transient 503")
            path.write_bytes(payload)

        with mock.patch.object(ingest, "download_vod", side_effect=scripted_download):
            rc = ingest.main([
                "--queue", str(self.queue),
                "--manifest-dir", str(self.manifests),
                "--drive-output-dir", str(self.output),
                "--split", "holdout-sealed",
                "--batch-size", "2",
                "--output-receipt", str(receipt),
                "--continue-on-error",
            ])
        self.assertEqual(rc, 1)
        self.assertFalse((self.output / "youtube-conflict234.mp4").exists())
        receipt_doc = json.loads(receipt.read_text(encoding="utf-8"))
        self.assertEqual([r["video_id"] for r in receipt_doc["results"]], ["firstFail12"])
        self.assertEqual(receipt_doc["results"][0]["status"], "failed_download")


if __name__ == "__main__":
    unittest.main()
