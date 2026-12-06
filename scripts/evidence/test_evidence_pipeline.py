#!/usr/bin/env python3
"""Unit tests for Wave 5A evidence pipeline (drive_manifest, vod_intake_collector, gdrive_uploader_bridge)."""

from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

EVIDENCE_DIR = pathlib.Path(__file__).resolve().parent
if str(EVIDENCE_DIR) not in sys.path:
    sys.path.insert(0, str(EVIDENCE_DIR))

import drive_manifest  # noqa: E402
import gdrive_uploader_bridge  # noqa: E402
import verify_vod_sources  # noqa: E402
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

    def test_verify_accepts_and_forwards_custom_patch_registry(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            manifest_file = pathlib.Path(temp) / "manifest.json"
            registry_file = pathlib.Path(temp) / "registry.json"
            manifest_file.write_text(json.dumps({"entries": []}), encoding="utf-8")
            registry_file.write_text("{}", encoding="utf-8")
            with mock.patch.object(drive_manifest, "validate_manifest_doc", return_value=[]) as validate:
                self.assertEqual(drive_manifest.main([
                    "verify", str(manifest_file), "--patch-registry", str(registry_file),
                ]), 0)
            self.assertEqual(validate.call_args.kwargs["registry_path"], str(registry_file))

    def test_v2_null_patch_status_compatibility_and_safe_record_sort(self) -> None:
        entry = {
            "file_name": "older.mp4", "sha256": "a" * 64, "size_bytes": 1,
            "split": "calibration", "evidence_kind": "real", "patch": None,
            "source": "test", "drive_file_id": "1DriveFileIdAbcDef12345",
            "recorded_at": "2026-12-06T00:00:00Z", "patch_status": "ambiguous",
        }
        self.assertEqual(drive_manifest.validate_manifest_doc({
            "schema": "tft.evidence.manifest.v2", "split": "calibration", "entries": [entry],
        }), [])
        for schema, status in (("tft.evidence.manifest.v1", "ambiguous"),
                               (None, "ambiguous"),
                               ("tft.evidence.manifest.v2", "resolved"),
                               ("tft.evidence.manifest.v2", "pinned")):
            invalid = {"schema": schema, "split": "calibration", "entries": [{**entry, "patch_status": status}]}
            self.assertTrue(drive_manifest.validate_manifest_doc(invalid))

        self.manifest_dir.mkdir(parents=True)
        manifest_path = self.manifest_dir / "calibration.manifest.json"
        manifest_path.write_text(json.dumps({
            "schema": "tft.evidence.manifest.v2", "split": "calibration",
            "evidence_kind": "real", "entries": [entry],
        }), encoding="utf-8")
        sample = self.root / "new.mp4"
        sample.write_bytes(b"new")
        args = argparse.Namespace(
            local_file=str(sample), split="calibration", evidence_kind="real", drive_id="1DriveFileIdAbcDef12345",
            upload=False, config=str(self.cfg_path), manifest_dir=str(self.manifest_dir),
            patch="19.1", source="test",
        )
        self.assertEqual(drive_manifest.cmd_record(args), 0)
        recorded = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual([row["file_name"] for row in recorded["entries"]], ["older.mp4", "new.mp4"])

    def test_v2_holdout_requires_real_resolved_registered_ruleset(self) -> None:
        entry = {
            "file_name": "holdout.mp4", "sha256": "b" * 64, "size_bytes": 1,
            "split": "holdout-sealed", "evidence_kind": "real", "patch": "19.1b",
            "patch_id": "19.1b", "set_id": "set19", "patch_status": "resolved",
            "ruleset_id": "set19:19.1b:live", "source": "https://twitch.tv/videos/1",
            "drive_file_id": "1DriveFileIdAbcDef12345", "recorded_at": "2026-12-06T00:00:00Z",
        }
        doc = {"schema": "tft.evidence.manifest.v2", "split": "holdout-sealed", "entries": [entry]}
        self.assertEqual(drive_manifest.validate_manifest_doc(doc), [])
        for status in ("ambiguous", "unresolved", "conflict", "rejected_mode"):
            with self.subTest(status=status):
                bad = {**doc, "entries": [{**entry, "patch_status": status}]}
                self.assertTrue(any("requires patch_status" in error for error in drive_manifest.validate_manifest_doc(bad)))
        self.assertTrue(drive_manifest.validate_manifest_doc({**doc, "entries": [{**entry, "evidence_kind": "synthetic"}]}))
        self.assertTrue(drive_manifest.validate_manifest_doc({**doc, "entries": [{**entry, "ruleset_id": "unknown"}]}))

    def test_record_upload_preflights_invalid_v2_holdout(self) -> None:
        sample = self.root / "invalid-holdout.mp4"
        sample.write_bytes(b"holdout")
        args = argparse.Namespace(
            local_file=str(sample), split="holdout-sealed", evidence_kind="real", drive_id="",
            upload=True, config=str(self.cfg_path), manifest_dir=str(self.manifest_dir), patch="19.1b",
            source="https://twitch.tv/videos/123", set_id="set19", patch_id="19.1b",
            patch_status="resolved", ruleset_id=None,
        )
        with mock.patch.object(drive_manifest, "upload_to_drive") as upload:
            with self.assertRaisesRegex(ValueError, "Manifest validation failed"):
                drive_manifest.cmd_record(args)
        upload.assert_not_called()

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

    def test_upload_to_drive_parses_json_and_ignores_long_filenames(self) -> None:
        clip = self.root / "youtube-0CseJ-zAMdw.mp4"
        clip.write_bytes(b"clip")

        with (
            mock.patch.object(drive_manifest.shutil, "which", return_value="gdrive"),
            mock.patch.object(
                drive_manifest.subprocess,
                "run",
                return_value=subprocess.CompletedProcess(
                    args=[], returncode=0,
                    stdout='{"id": "16lVp42ZA8xvPiTtn_AvcGPKkWd3_tu7T", "name": "youtube-0CseJ-zAMdw.mp4"}\n',
                    stderr="",
                ),
            ) as run_mock,
        ):
            self.assertEqual(
                drive_manifest.upload_to_drive(clip, "1BHFN3MkupcMjVL0eozyrxn2ylX6c7hOF"),
                "16lVp42ZA8xvPiTtn_AvcGPKkWd3_tu7T",
            )
            self.assertIn("--json", run_mock.call_args.args[0])

        with (
            mock.patch.object(drive_manifest.shutil, "which", return_value="gdrive"),
            mock.patch.object(
                drive_manifest.subprocess,
                "run",
                return_value=subprocess.CompletedProcess(
                    args=[], returncode=0,
                    stdout="Uploaded youtube-0CseJ-zAMdw.mp4 (ID: 1kkh2Y61q3mQ9s4HK_ZVm_fr9gCN09oVa)\n",
                    stderr="",
                ),
            ),
        ):
            self.assertEqual(
                drive_manifest.upload_to_drive(clip, "1Oivt02HmBXE4fBcX3w4NrrCp45gvio78"),
                "1kkh2Y61q3mQ9s4HK_ZVm_fr9gCN09oVa",
            )

    def test_upload_to_drive_wraps_windows_cmd_shim(self) -> None:
        clip = self.root / "clip.mp4"
        clip.write_bytes(b"clip")
        with (
            mock.patch.object(drive_manifest.shutil, "which", return_value=r"C:\shims\gdrive.CMD"),
            mock.patch.object(drive_manifest.os, "name", "nt"),
            mock.patch.dict(drive_manifest.os.environ, {"COMSPEC": r"C:\Windows\System32\cmd.exe"}),
            mock.patch.object(
                drive_manifest.subprocess,
                "run",
                return_value=subprocess.CompletedProcess(
                    args=[], returncode=0, stdout='{"id": "1AbCdEfGhIjKlMnOpQr"}\n', stderr="",
                ),
            ) as run_mock,
        ):
            drive_id = drive_manifest.upload_to_drive(clip, "1FolderId1234567890")
        self.assertEqual(drive_id, "1AbCdEfGhIjKlMnOpQr")
        self.assertEqual(
            run_mock.call_args.args[0][:4],
            [r"C:\Windows\System32\cmd.exe", "/d", "/c", r"C:\shims\gdrive.CMD"],
        )

    def test_upload_to_drive_rejects_bad_folder_id_and_cmd_metacharacters(self) -> None:
        clip = self.root / "bad&clip.mp4"
        clip.write_bytes(b"clip")
        with self.assertRaisesRegex(ValueError, "Invalid Drive folder ID"):
            drive_manifest.upload_to_drive(clip, "--bad-flag")
        with (
            mock.patch.object(drive_manifest.shutil, "which", return_value=r"C:\shims\gdrive.cmd"),
            mock.patch.object(drive_manifest.os, "name", "nt"),
        ):
            with self.assertRaisesRegex(ValueError, "Unsafe characters"):
                drive_manifest.upload_to_drive(clip, "1FolderId1234567890")

    def test_upload_to_drive_retries_rate_limit_and_fails_fast_on_non_transient(self) -> None:
        clip = self.root / "clip.mp4"
        clip.write_bytes(b"clip")
        rate_limited = subprocess.CompletedProcess(
            args=[], returncode=1, stdout="", stderr="googleapi: Error 403: RATE_LIMIT_EXCEEDED",
        )
        uploaded = subprocess.CompletedProcess(
            args=[], returncode=0, stdout='{"id": "1AbCdEfGhIjKlMnOpQr"}\n', stderr="",
        )
        with (
            mock.patch.object(drive_manifest.shutil, "which", return_value="gdrive"),
            mock.patch.object(drive_manifest.subprocess, "run", side_effect=[rate_limited, uploaded]) as run,
            mock.patch.object(drive_manifest.time, "sleep") as sleeper,
        ):
            self.assertEqual(drive_manifest.upload_to_drive(clip, "1FolderId1234567890"), "1AbCdEfGhIjKlMnOpQr")
        self.assertEqual(run.call_count, 2)
        sleeper.assert_called_once_with(drive_manifest._UPLOAD_BACKOFFS[0])

        fatal = subprocess.CompletedProcess(
            args=[], returncode=1, stdout="", stderr="invalid_grant: Token has been expired or revoked.",
        )
        with (
            mock.patch.object(drive_manifest.shutil, "which", return_value="gdrive"),
            mock.patch.object(drive_manifest.subprocess, "run", return_value=fatal) as run,
            mock.patch.object(drive_manifest.time, "sleep") as sleeper,
        ):
            with self.assertRaisesRegex(RuntimeError, "invalid_grant"):
                drive_manifest.upload_to_drive(clip, "1FolderId1234567890")
        run.assert_called_once()
        sleeper.assert_not_called()


class VodIntakeCollectorTests(unittest.TestCase):
    def test_intake_rejects_unresolved_set_only_title_without_tft_context(self) -> None:
        queue = vod_intake_collector.collect_intake_queue(
            [{"url": "https://www.twitch.tv/videos/19190003", "title": "Set 19 of another game"}],
            target_drive_folder_id="folder",
        )
        self.assertEqual(queue["items"], [])

    def test_intake_rejects_contradictory_set_and_patch_even_when_unresolved(self) -> None:
        unresolved = SimpleNamespace(
            patch_id=None, set_id="set18", patch_status="unresolved", reason="unresolved",
            major_patch=None, micro_patch=None, hotfix_id=None, environment=None, ruleset_id=None,
            candidate_patch_ids=(), published_at_utc=None, resolution_source="none", lexicon_path=None,
        )
        with mock.patch.object(vod_intake_collector.patch_registry, "resolve_patch_metadata", return_value=unresolved):
            queue = vod_intake_collector.collect_intake_queue(
                [{"url": "https://www.twitch.tv/videos/19190004", "set": 18,
                  "patch": "19.2", "title": "TFT Set 19 match"}],
                target_drive_folder_id="folder", set_filter="all",
            )
        self.assertEqual(queue["items"], [])

    def test_intake_rejects_whitespace_padded_pbe_environment(self) -> None:
        queue = vod_intake_collector.collect_intake_queue(
            [{"url": "https://www.twitch.tv/videos/19190005", "set": 19,
              "title": "TFT Set 19 match", "environment": " pbe "}],
            target_drive_folder_id="folder",
        )
        self.assertEqual(queue["items"], [])

    def test_queue_merge_updates_resolution_bundle_without_changing_workflow_status(self) -> None:
        url = "https://www.twitch.tv/videos/19190006"
        base = {key: None for key in vod_intake_collector.ALLOWLISTED_ITEM_KEYS}
        base.update(platform="twitch", video_id="19190006", canonical_url=url, status="uploaded",
                    patch="19.x", patch_status="unresolved", candidate_patch_ids=[])
        improved = dict(base, status="queued", patch="19.2", patch_id="19.2", patch_status="resolved",
                        set_id="set19", major_patch=19, micro_patch=2, hotfix_id=None,
                        environment="live", ruleset_id="set19:19.2:live",
                        candidate_patch_ids=["19.2"], published_at_utc="2026-12-01T00:00:00Z",
                        resolution_source="registry", lexicon_path="lexicon.json", lexicon_sha256="a" * 64)
        merged = vod_intake_collector.merge_intake_queues(
            {"items": [base]}, [{"items": [improved]}]
        )["items"][0]
        self.assertEqual(merged["status"], "uploaded")
        for key in ("patch", "patch_id", "patch_status", "set_id", "major_patch", "micro_patch",
                    "hotfix_id", "environment", "ruleset_id", "candidate_patch_ids",
                    "published_at_utc", "resolution_source", "lexicon_path", "lexicon_sha256"):
            self.assertEqual(merged[key], improved[key], key)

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
            "rejected_live_or_unavailable": 0,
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


    def test_flat_youtube_ids_and_tracking_parameters(self) -> None:
        video_id = "EruDldVOOO4"
        canonical = f"https://www.youtube.com/watch?v={video_id}"
        self.assertEqual(
            vod_intake_collector.canonicalize_vod_url(video_id, platform_hint="youtube"),
            ("youtube", video_id, canonical),
        )
        self.assertIsNone(vod_intake_collector.canonicalize_vod_url(video_id))
        for url in (
            video_id,
            f"https://www.youtube.com/watch?v={video_id}&t=1&list=L&si=S&pp=P&feature=share&utm_source=X",
        ):
            with self.subTest(url=url):
                queue = vod_intake_collector.collect_intake_queue(
                    [{"url": url, "webpage_url": "https://www.youtube.com/",
                      "ie_key": "Youtube", "set": 19, "duration": 0}],
                    target_drive_folder_id="folder",
                )
                self.assertEqual(queue["items"][0]["canonical_url"], canonical)
                self.assertIsNone(queue["items"][0]["duration_sec"])

    def test_shorts_and_twitch_clips_are_rejected(self) -> None:
        short = "https://www.youtube.com/shorts/EruDldVOOO4"
        self.assertIsNone(vod_intake_collector.canonicalize_vod_url(short))
        self.assertIsNotNone(vod_intake_collector.canonicalize_vod_url(short, reject_shorts=False))
        self.assertIsNone(vod_intake_collector.canonicalize_vod_url("https://clips.twitch.tv/MyClip"))

    def test_live_upcoming_and_unavailable_items_are_counted(self) -> None:
        rejected = [
            {"live_status": "is_live"},
            {"live_status": "is_upcoming"},
            {"live_status": "post_live"},
            {"availability": "private"},
            {"availability": "subscriber_only"},
            {"availability": "needs_auth"},
            {"availability": "premium_only"},
        ]
        entries = [
            {"url": f"https://www.twitch.tv/videos/{index}", "set": 19, **metadata}
            for index, metadata in enumerate([*rejected, {"live_status": "was_live", "availability": "public"}])
        ]
        queue = vod_intake_collector.collect_intake_queue(entries, target_drive_folder_id="folder")
        self.assertEqual(queue["stats"]["rejected_live_or_unavailable"], len(rejected))
        self.assertEqual([item["video_id"] for item in queue["items"]], [str(len(rejected))])

    def test_set19_filters_and_patch_extraction(self) -> None:
        rejected = [
            {"set": 18, "patch": "19.2", "title": "TFT Set 19"},
            {"set": 19, "patch": "18.2"},
            {"set": 19, "title": "TFT Set 19 Revival"},
            {"patch": "19.2", "title": "TFT Set 19 Double Up"},
            {"title": "TFT 19.2 Hyper Roll"},
            {"title": "TFT Set 19 Choncc's Treasure"},
            {"title": "TFT Set 18", "description": "TFT Set 19"},
            {"title": "Set 19 of another game"},
        ]
        for entry in rejected:
            with self.subTest(entry=entry):
                self.assertFalse(vod_intake_collector.is_set19_eligible(entry))
        self.assertTrue(vod_intake_collector.is_set19_eligible({"tags": ["TFT"], "description": "Patch 19.2"}))
        self.assertTrue(vod_intake_collector.is_set19_eligible({"title": "TFT Set 19 vs Set 18"}))
        queue = vod_intake_collector.collect_intake_queue(
            [{"url": "https://youtu.be/EruDldVOOO4", "title": "TFT 19.2 full game"}],
            target_drive_folder_id="folder",
        )
        self.assertEqual(queue["items"][0]["patch"], "19.2")

        hf = {"url": "https://www.twitch.tv/videos/20000030", "set": 19, "patch": "19.1b-hf1",
              "title": "TFT Set 19", "upload_date": "20261202"}
        hf_item = vod_intake_collector.collect_intake_queue([hf], target_drive_folder_id="folder")["items"][0]
        self.assertEqual(hf_item["patch_status"], "resolved")
        pbe_hyphen = {"url": "https://www.twitch.tv/videos/20000031", "set": 19, "patch": "19.2-pbe",
                      "environment": "pbe", "title": "TFT Set 19 PBE", "upload_date": "20261202"}
        self.assertEqual(vod_intake_collector.collect_intake_queue(
            [pbe_hyphen], target_drive_folder_id="folder", allow_pbe=True
        )["items"][0]["patch_status"], "resolved")
        self.assertEqual(vod_intake_collector.collect_intake_queue(
            [pbe_hyphen], target_drive_folder_id="folder")["items"], [])
        self.assertEqual(vod_intake_collector.collect_intake_queue(
            [{**hf, "set": 18}], target_drive_folder_id="folder")["items"], [])

    def test_registry_intake_multiset_side_modes_and_pbe_default(self) -> None:
        queue = vod_intake_collector.collect_intake_queue(
            [{"url": "https://www.twitch.tv/videos/20000001", "set": 18,
              "patch": "18.1", "title": "TFT Set 18 patch 18.1", "upload_date": "20261110"}],
            target_drive_folder_id="folder", set_filter="all",
        )
        item = queue["items"][0]
        self.assertEqual((item["set_id"], item["patch_id"], item["patch"], item["patch_status"]),
                         ("set18", "18.1", "18.1", "resolved"))
        side_modes = ["Revival", "Hyper Roll", "Double Up", "Choncc"]
        rejected = vod_intake_collector.collect_intake_queue(
            [{"url": f"https://www.twitch.tv/videos/{20000010+i}", "set": 20,
              "patch": "20.1", "title": f"TFT Set 20 {mode}"} for i, mode in enumerate(side_modes)],
            target_drive_folder_id="folder", set_filter="all",
        )
        self.assertEqual(rejected["items"], [])
        self.assertEqual(rejected["stats"]["rejected_mode"], 4)
        pbe = {"url": "https://www.twitch.tv/videos/20000020", "set": 19,
               "patch": "19.2-pbe", "environment": "pbe", "title": "TFT Set 19 PBE 19.2",
               "upload_date": "20261202"}
        self.assertEqual(vod_intake_collector.collect_intake_queue(
            [pbe], target_drive_folder_id="folder", set_filter="all")["items"], [])
        enabled = vod_intake_collector.collect_intake_queue(
            [pbe], target_drive_folder_id="folder", set_filter="all", allow_pbe=True)["items"]
        self.assertEqual(enabled[0]["environment"], "pbe")

        uppercase_pbe = {"url": "https://www.twitch.tv/videos/20000021", "set": 19,
                         "title": "TFT Set 19 PBE Gameplay", "description": "",
                         "duration": 1200}
        self.assertEqual(vod_intake_collector.collect_intake_queue(
            [uppercase_pbe], target_drive_folder_id="folder", set_filter="set19", allow_pbe=False
        )["items"], [])

        unparsed_pbe = {"url": "https://www.twitch.tv/videos/20000022", "set": 19,
                        "patch": "19.1b-hotfix1", "environment": "pbe",
                        "title": "TFT Set 19 PBE", "duration": 1200}
        rejected_pbe = vod_intake_collector.collect_intake_queue(
            [unparsed_pbe], target_drive_folder_id="folder", set_filter="set19", allow_pbe=False
        )
        self.assertEqual(rejected_pbe["items"], [])
        self.assertEqual(rejected_pbe["stats"]["rejected_non_set19"], 1)

    def test_prismatic_tour_titles_are_set19_eligible(self) -> None:
        for title in ("TFT Prismatic Tour full game", "Prismatic Tour Rank 1 lobby"):
            with self.subTest(title=title):
                self.assertTrue(vod_intake_collector.is_set19_eligible({"title": title}))

    def test_prismatic_tour_rejects_side_modes_and_other_sets(self) -> None:
        for text in ("Prismatic Tour Double Up", "Set 18 vs Prismatic Tour"):
            for field in ("title", "description"):
                with self.subTest(field=field, text=text):
                    self.assertFalse(vod_intake_collector.is_set19_eligible({field: text}))
        self.assertFalse(vod_intake_collector.is_set19_eligible({
            "title": "TFT Prismatic Tour full game",
            "description": "Set 18 vs Prismatic Tour",
        }))

    def test_shards_are_deterministic_disjoint_and_cover_all_sources(self) -> None:
        path = vod_intake_collector.REPO_ROOT / "contracts" / "vod-intake-sources.json"
        all_sources = vod_intake_collector.load_sharded_sources(path)
        self.assertEqual(len(all_sources), 30)
        shard_count = 8
        shards = [
            vod_intake_collector.load_sharded_sources(path, shard_index=index, shard_count=shard_count)
            for index in range(shard_count)
        ]
        self.assertEqual(shards, [all_sources[index::shard_count] for index in range(shard_count)])
        source_ids = [source["id"] for shard in shards for source in shard]
        self.assertEqual(len(source_ids), len(set(source_ids)))
        self.assertCountEqual(source_ids, [source["id"] for source in all_sources])

    def test_merge_shards_preserves_status_enriches_metadata_and_deduplicates_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            existing = root / "queue.json"
            shards = root / "shards"
            shards.mkdir()
            first_shard = shards / "shard-0.json"
            second_shard = shards / "shard-1.json"
            manifest = root / "vods.manifest.json"
            video = {
                "platform": "youtube",
                "video_id": "EruDldVOOO4",
                "canonical_url": "https://youtu.be/EruDldVOOO4",
            }
            twitch = {"platform": "twitch", "video_id": "123", "canonical_url": "https://twitch.tv/videos/123"}
            existing.write_text(json.dumps({"items": [
                {**video, "status": "labeled", "title": None, "patch": None, "token": "secret"},
                {**twitch, "status": "downloading"},
                {"canonical_url": "https://twitch.tv/videos/321", "status": "skipped_duplicate"},
            ]}), encoding="utf-8")
            first_shard.write_text(json.dumps({"items": [
                {**video, "status": "queued", "patch": "18.2", "title": "TFT 19.2 full game"},
                {**twitch, "canonical_url": "", "status": "downloaded"},
            ]}), encoding="utf-8")
            second_shard.write_text(json.dumps({"items": [
                {**video, "video_id": "legacy-id", "status": "uploaded", "patch": "19.2",
                 "channel": "Kiyoon", "duration_sec": 1200, "published_at": "20261206"},
                {"canonical_url": "https://www.twitch.tv/videos/456", "status": "queued"},
                {"canonical_url": "https://www.twitch.tv/videos/321", "status": "queued"},
                {"canonical_url": "https://www.youtube.com/shorts/5SgAu_5Opeo", "status": "queued"},
            ]}), encoding="utf-8")
            manifest.write_text(json.dumps({"entries": [
                {"source": "https://twitch.tv/videos/456?t=12"},
            ]}), encoding="utf-8")
            result = vod_intake_collector.main([
                "--existing-queue", str(existing), "--merge-shards", str(first_shard),
                "--merge-shards", str(shards), "--existing-manifest", str(manifest),
                "--output", str(existing),
            ])
            self.assertEqual(result, 0)
            items = json.loads(existing.read_text(encoding="utf-8"))["items"]
            self.assertEqual([(item["video_id"], item["status"]) for item in items], [
                ("123", "downloaded"), ("321", "skipped_duplicate"), ("EruDldVOOO4", "labeled"),
            ])
            self.assertEqual(items[2], {
                "platform": "youtube",
                "video_id": "EruDldVOOO4",
                "canonical_url": "https://www.youtube.com/watch?v=EruDldVOOO4",
                "status": "labeled",
                "title": "TFT 19.2 full game",
                "channel": "Kiyoon",
                "duration_sec": 1200,
                "published_at": "20261206",
                "patch": "19.2",
                "set_id": None, "patch_id": None, "patch_status": None,
                "major_patch": None, "micro_patch": None, "hotfix_id": None,
                "environment": None, "ruleset_id": None, "candidate_patch_ids": None,
                "published_at_utc": None, "resolution_source": None,
                "lexicon_path": None, "lexicon_sha256": None,
            })
            self.assertTrue(all(set(item) == set(vod_intake_collector.ALLOWLISTED_ITEM_KEYS) for item in items))

    def test_continue_on_channel_error_and_playlist_limit(self) -> None:
        bad_url = "https://www.youtube.com/@broken/videos"
        good_url = "https://www.youtube.com/@working/videos"
        with tempfile.TemporaryDirectory() as temp:
            output = pathlib.Path(temp) / "shard.json"
            args = ["--channel-url", bad_url, "--channel-url", good_url,
                    "--max-per-channel", "12", "--output", str(output)]
            failed = mock.Mock(returncode=1, stderr="fetch failed")
            good = mock.Mock(returncode=0, stdout=json.dumps({"entries": [
                {"url": "EruDldVOOO4", "ie_key": "Youtube", "title": "TFT Set 19"},
            ]}))
            with mock.patch.object(vod_intake_collector.subprocess, "run", side_effect=[failed, good]) as run:
                self.assertEqual(vod_intake_collector.main([*args, "--continue-on-channel-error"]), 0)
                self.assertEqual(run.call_count, 2)
                for call in run.call_args_list:
                    command = call.args[0]
                    self.assertEqual(command[command.index("--playlist-end") + 1], "12")
            queue = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual([item["video_id"] for item in queue["items"]], ["EruDldVOOO4"])
            self.assertEqual(len(queue["channel_errors"]), 1)
            self.assertEqual(queue["channel_errors"][0]["source"], bad_url)
            self.assertIn("fetch failed", queue["channel_errors"][0]["error"])
            with mock.patch.object(vod_intake_collector.subprocess, "run", return_value=failed) as run:
                self.assertEqual(vod_intake_collector.main(args), 1)
                run.assert_called_once()

    def test_preserves_existing_queue_broadens_set_filter_and_retries_transient_fetch(self) -> None:
        self.assertTrue(vod_intake_collector.is_set19_eligible({"title": "[19.1] TFT Ranked Guide"}))
        self.assertTrue(vod_intake_collector.is_set19_eligible({"set": "Set 19", "title": "Climbing"}))
        self.assertFalse(vod_intake_collector.is_set19_eligible({"title": "TFT Set 9 Throwback"}))
        self.assertFalse(vod_intake_collector.is_set19_eligible({"title": "TFT Set 20 Preview"}))

        good = subprocess.CompletedProcess(
            args=[], returncode=0, stderr="",
            stdout=json.dumps({"entries": [{"url": "EruDldVOOO4", "ie_key": "Youtube", "title": "[19.1] TFT VOD"}]}),
        )
        with (
            mock.patch.object(
                vod_intake_collector.subprocess,
                "run",
                side_effect=[subprocess.TimeoutExpired("yt-dlp", 60), good],
            ) as run,
            mock.patch.object(vod_intake_collector.time, "sleep") as sleeper,
        ):
            entries = vod_intake_collector.fetch_channel_entries("https://www.youtube.com/@working/videos")
        self.assertEqual(len(entries), 1)
        self.assertEqual(run.call_count, 2)
        self.assertEqual(run.call_args.kwargs["timeout"], 60)
        sleeper.assert_called_once_with(1)

        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            existing_out = root / "queue.json"
            existing_out.write_text(json.dumps({
                "schema": "tft.vod.intake.queue.v1",
                "target_drive_folder_id": "1BHFN3MkupcMjVL0eozyrxn2ylX6c7hOF",
                "items": [{
                    "platform": "youtube",
                    "video_id": "0CseJ-zAMdw",
                    "canonical_url": "https://www.youtube.com/watch?v=0CseJ-zAMdw",
                    "title": "Existing VOD",
                    "channel": "Kiyoon",
                    "patch": "19.1",
                    "duration_sec": 700,
                    "published_at": "20261201",
                    "status": "uploaded",
                }],
            }), encoding="utf-8")
            new_json = root / "new.json"
            new_json.write_text(json.dumps({"entries": [
                {"url": "https://youtu.be/EruDldVOOO4", "title": "[19.1] TFT Game", "duration": 900},
            ]}), encoding="utf-8")
            self.assertEqual(
                vod_intake_collector.main(["--input-json", str(new_json), "--output", str(existing_out)]),
                0,
            )
            merged = json.loads(existing_out.read_text(encoding="utf-8"))["items"]
            self.assertEqual(
                [(item["video_id"], item["status"]) for item in merged],
                [("0CseJ-zAMdw", "uploaded"), ("EruDldVOOO4", "queued")],
            )


class VerifyVodSourcesTests(unittest.TestCase):
    videos_url = "https://www.youtube.com/@test-channel/videos"
    streams_url = "https://www.youtube.com/@test-channel/streams"
    channel = {"id": "test-channel", "url": videos_url, "kind": "channel"}

    @staticmethod
    def playlist(*video_ids: str) -> subprocess.CompletedProcess:
        entries = [{"id": video_id} for video_id in video_ids]
        return subprocess.CompletedProcess(
            args=[], returncode=0, stdout=json.dumps({"entries": entries}), stderr="",
        )

    def test_alive_when_configured_tab_has_entries(self) -> None:
        with mock.patch.object(
            verify_vod_sources.subprocess, "run", return_value=self.playlist("video1"),
        ) as run:
            result = verify_vod_sources.verify_channel(self.channel)

        self.assertEqual(result["status"], "ALIVE")
        self.assertEqual(result["entry_count"], 1)
        run.assert_called_once()
        self.assertEqual(run.call_args.args[0][-1], self.videos_url)

    def test_wrong_tab_suggests_streams_when_videos_is_empty_or_missing(self) -> None:
        missing_tab = subprocess.CompletedProcess(
            args=[], returncode=1, stderr="This channel does not have a videos tab",
        )
        for primary in (self.playlist(), missing_tab):
            with self.subTest(primary=primary):
                with mock.patch.object(
                    verify_vod_sources.subprocess, "run",
                    side_effect=[primary, self.playlist("stream1", "stream2")],
                ) as run:
                    result = verify_vod_sources.verify_channel(self.channel)

                self.assertEqual(result["status"], "WRONG_TAB")
                self.assertEqual(result["entry_count"], 2)
                self.assertEqual(result["suggested_url"], self.streams_url)
                self.assertEqual(
                    [call.args[0][-1] for call in run.call_args_list],
                    [self.videos_url, self.streams_url],
                )

    def test_transient_errors_remain_transient_on_either_tab(self) -> None:
        rate_limited = subprocess.CompletedProcess(
            args=[], returncode=1, stderr="HTTP Error 429: Too Many Requests",
        )
        timeout = subprocess.TimeoutExpired("yt-dlp", 45)
        for error in (rate_limited, timeout):
            for responses in ([error], [self.playlist(), error]):
                with self.subTest(error=error, alternate=len(responses) == 2):
                    with mock.patch.object(
                        verify_vod_sources.subprocess, "run", side_effect=responses,
                    ) as run:
                        result = verify_vod_sources.verify_channel(self.channel)

                    self.assertEqual(result["status"], "TRANSIENT_ERROR")
                    self.assertEqual(result["entry_count"], 0)
                    self.assertEqual(run.call_count, len(responses))

    def test_dead_confirmed_on_404_or_two_empty_tabs(self) -> None:
        not_found = subprocess.CompletedProcess(
            args=[], returncode=1, stderr="HTTP Error 404: Not Found",
        )
        for responses, expected_urls in (
            ([not_found], [self.videos_url]),
            ([self.playlist(), self.playlist()], [self.videos_url, self.streams_url]),
        ):
            with self.subTest(urls=expected_urls):
                with mock.patch.object(
                    verify_vod_sources.subprocess, "run", side_effect=responses,
                ) as run:
                    result = verify_vod_sources.verify_channel(self.channel)

                self.assertEqual(result["status"], "DEAD_CONFIRMED")
                self.assertEqual(result["entry_count"], 0)
                self.assertEqual([call.args[0][-1] for call in run.call_args_list], expected_urls)

    def test_fail_on_dead_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            sources_file = pathlib.Path(temp) / "sources.json"
            sources = [
                self.channel,
                {"id": "rate-limited", "url": "https://www.youtube.com/@rate-limited/videos", "kind": "channel"},
            ]
            problem_channel = {
                "id": "problem", "url": "https://www.youtube.com/@problem/videos", "kind": "channel",
            }
            rate_limited = subprocess.CompletedProcess(
                args=[], returncode=1, stderr="HTTP Error 429: Too Many Requests",
            )
            for status, extra_responses, expected_code in (
                ("ALIVE + TRANSIENT_ERROR", [], 0),
                ("WRONG_TAB", [self.playlist(), self.playlist("stream1")], 1),
                ("DEAD_CONFIRMED", [self.playlist(), self.playlist()], 1),
            ):
                with self.subTest(status=status):
                    sources_file.write_text(json.dumps({
                        "schema": "tft.vod.intake.sources.v1",
                        "sources": [*sources, problem_channel] if extra_responses else sources,
                    }), encoding="utf-8")
                    with mock.patch.object(
                        verify_vod_sources.subprocess, "run",
                        side_effect=[self.playlist("video1"), rate_limited, *extra_responses],
                    ) as run, mock.patch("builtins.print"):
                        result = verify_vod_sources.main(["--sources-file", str(sources_file), "--fail-on-dead"])

                    self.assertEqual(result, expected_code)
                    self.assertEqual(run.call_count, 2 + len(extra_responses))

    def test_non_youtube_empty_tab_and_bot_403_geo_remain_transient(self) -> None:
        twitch_channel = {"id": "twitch-live", "url": "https://www.twitch.tv/soju/videos", "kind": "channel"}
        with mock.patch.object(
            verify_vod_sources.subprocess, "run", return_value=self.playlist(),
        ) as run:
            result = verify_vod_sources.verify_channel(twitch_channel)
        self.assertEqual(result["status"], "TRANSIENT_ERROR")
        run.assert_called_once()

        not_found = subprocess.CompletedProcess(args=[], returncode=1, stderr="HTTP Error 404: Not Found")
        with mock.patch.object(
            verify_vod_sources.subprocess, "run", side_effect=[self.playlist(), not_found],
        ) as run:
            result = verify_vod_sources.verify_channel(self.channel)
        self.assertEqual(result["status"], "TRANSIENT_ERROR")
        self.assertEqual(run.call_count, 2)

        for detail in (
            "HTTP Error 403: Forbidden",
            "ERROR: Sign in to confirm you're not a bot",
            "This video is not available in your country",
        ):
            with self.subTest(detail=detail):
                blocked = subprocess.CompletedProcess(
                    args=[], returncode=0, stdout=json.dumps({"entries": []}), stderr=detail,
                )
                with mock.patch.object(
                    verify_vod_sources.subprocess, "run", return_value=blocked,
                ) as run:
                    result = verify_vod_sources.verify_channel(self.channel)
                self.assertEqual(result["status"], "TRANSIENT_ERROR")
                run.assert_called_once()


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

    def test_holdout_tagged_entry_preflights_and_forwards_v2_metadata(self) -> None:
        item = {
            "platform": "twitch", "video_id": "2940354550",
            "canonical_url": "https://www.twitch.tv/videos/2940354550", "patch": "19.1b",
            "set_id": "set19", "patch_id": "19.1b", "patch_status": "resolved",
            "ruleset_id": "set19:19.1b:live", "status": "queued",
        }
        self.queue_path.write_text(json.dumps({"schema": "tft.vod.intake.queue.v1", "items": [item]}))
        self.manifest_dir.mkdir()
        (self.manifest_dir / "holdout-sealed.manifest.json").write_text(json.dumps({
            "schema": "tft.evidence.manifest.v2", "split": "holdout-sealed",
            "evidence_kind": "real", "entries": [],
        }))
        with mock.patch.object(drive_manifest, "upload_to_drive", return_value="1UploadedDriveFileId99") as upload:
            result = gdrive_uploader_bridge.process_intake_queue(
                queue_path=self.queue_path, staging_dir=self.staging, split="holdout-sealed",
                manifest_dir=self.manifest_dir, config_path=self.cfg_path,
            )
        self.assertEqual(result["counts"]["uploaded"], 1)
        recorded = json.loads((self.manifest_dir / "holdout-sealed.manifest.json").read_text())["entries"][0]
        for key in ("set_id", "patch_id", "patch_status", "ruleset_id"):
            self.assertEqual(recorded[key], item[key])
        upload.assert_called_once()

    def test_holdout_invalid_tagged_entry_fails_before_upload(self) -> None:
        item = {
            "platform": "twitch", "video_id": "2940354550",
            "canonical_url": "https://www.twitch.tv/videos/2940354550", "patch": "19.1b",
            "set_id": "set19", "patch_id": "19.1b", "patch_status": "ambiguous",
            "ruleset_id": "set19:19.1b:live", "status": "queued",
        }
        self.queue_path.write_text(json.dumps({"schema": "tft.vod.intake.queue.v1", "items": [item]}))
        with mock.patch.object(drive_manifest, "upload_to_drive") as upload:
            with self.assertRaisesRegex(ValueError, "before Drive upload"):
                gdrive_uploader_bridge.process_intake_queue(
                    queue_path=self.queue_path, staging_dir=self.staging, split="holdout-sealed",
                    manifest_dir=self.manifest_dir, config_path=self.cfg_path,
                )
        upload.assert_not_called()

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
