from __future__ import annotations

import copy
import hashlib
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch as mock_patch
from pathlib import Path

from patch_registry import (
    load_patch_registry, normalize_manifest_v1_compat, resolve_patch_metadata, validate_registry,
)
from backfill_manifest_patches import backfill_manifest
import backfill_manifest_patches

ROOT = Path(__file__).resolve().parents[2]
REGISTRY_PATH = ROOT / "contracts" / "tft-patch-registry.json"


class PatchRegistryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = load_patch_registry(REGISTRY_PATH)

    def test_real_registry_validates_and_has_requested_sets_and_patch_kinds(self):
        self.assertEqual(validate_registry(self.registry, ROOT), [])
        self.assertTrue({f"set{i}" for i in range(10, 20)}.issubset(self.registry["sets"]))
        ids = {p["patch_id"] for p in self.registry["patches"]}
        self.assertTrue({"19.1-pbe", "19.1", "19.1b", "19.1b-hf1", "19.1c", "19.2-pbe"}.issubset(ids))

    def test_set19_sourced_intervals_and_unsourced_future_placeholders(self):
        by_id = {p["patch_id"]: p for p in self.registry["patches"] if p["set_id"] == "set19"}
        self.assertEqual(
            (by_id["19.1-pbe"]["effective_from_utc"], by_id["19.1-pbe"]["effective_to_utc"],
             by_id["19.1-pbe"]["environment"], by_id["19.1-pbe"]["interval_status"]),
            ("2026-11-17T18:00:00Z", "2026-12-02T00:00:00Z", "pbe", "sourced"),
        )
        self.assertEqual(
            (by_id["19.1"]["effective_from_utc"], by_id["19.1"]["effective_to_utc"],
             by_id["19.1"]["environment"], by_id["19.1"]["interval_status"]),
            ("2026-12-02T00:00:00Z", "2026-12-03T00:00:00Z", "live", "sourced"),
        )
        self.assertEqual(
            (by_id["19.1b"]["effective_from_utc"], by_id["19.1b"]["effective_to_utc"],
             by_id["19.1b"]["environment"], by_id["19.1b"]["interval_status"]),
            ("2026-12-03T00:00:00Z", None, "live", "sourced"),
        )
        for patch_id in ("19.1b-hf1", "19.1c", "19.2-pbe"):
            with self.subTest(patch_id=patch_id):
                placeholder = by_id[patch_id]
                self.assertEqual(placeholder["interval_status"], "unsourced")
                self.assertIsNone(placeholder["source"])
                self.assertIsNone(placeholder["retrieved_at_utc"])
        self.assertEqual(validate_registry(self.registry, ROOT), [])
        modified = copy.deepcopy(self.registry)
        next(p for p in modified["patches"] if p["patch_id"] == "19.1c").update(
            effective_from_utc="2026-12-04T00:00:00Z", effective_to_utc="2026-12-05T00:00:00Z")
        self.assertEqual(validate_registry(modified, ROOT), [])

    def test_set19_timestamp_resolution_follows_sourced_intervals(self):
        cases = [
            ("2026-11-18T12:00:00Z", "19.1-pbe", True),
            ("2026-12-02T12:00:00Z", "19.1", False),
            ("2026-12-03T12:00:00Z", "19.1b", False),
        ]
        for timestamp, expected, allow_pbe in cases:
            with self.subTest(timestamp=timestamp):
                result = resolve_patch_metadata({"set_id": "set19", "published_at_utc": timestamp},
                                                self.registry, allow_pbe=allow_pbe)
                self.assertEqual((result.patch_status, result.patch_id), ("resolved", expected))
        future_hotfix = resolve_patch_metadata(
            {"title": "TFT Patch 19.1", "published_at_utc": "2026-12-04T12:00:00Z"}, self.registry)
        self.assertEqual(future_hotfix.patch_id, "19.1b")

    def test_validation_detects_duplicate_ids_overlap_and_digest_errors(self):
        invalid = copy.deepcopy(self.registry)
        invalid["patches"].append(copy.deepcopy(invalid["patches"][0]))
        self.assertTrue(any("duplicate" in e.lower() for e in validate_registry(invalid, ROOT)))
        invalid = copy.deepcopy(self.registry)
        p = next(p for p in invalid["patches"] if p["patch_id"] == "19.1b")
        p["effective_from_utc"] = "2026-11-24T00:00:00Z"
        self.assertTrue(any("overlap" in e.lower() for e in validate_registry(invalid, ROOT)))
        invalid = copy.deepcopy(self.registry)
        invalid["patches"][0]["ruleset_ref"]["ruleset_sha256"] = "0" * 64
        self.assertTrue(any("sha256" in e.lower() for e in validate_registry(invalid, ROOT)))
        invalid = copy.deepcopy(self.registry)
        invalid["patches"][0]["effective_to_utc"] = invalid["patches"][0]["effective_from_utc"]
        self.assertTrue(any("precede" in e.lower() for e in validate_registry(invalid, ROOT)))
        invalid = copy.deepcopy(self.registry)
        open_patch = next(p for p in invalid["patches"] if p["effective_to_utc"] is None and p["environment"] == "live")
        duplicate_head = copy.deepcopy(open_patch)
        duplicate_head["patch_id"] = duplicate_head["major_patch"] + "z"
        duplicate_head["micro_patch"] = "z"
        duplicate_head["ruleset_ref"]["ruleset_id"] = f"{duplicate_head['set_id']}:{duplicate_head['patch_id']}:live"
        duplicate_head["effective_from_utc"] = "2026-12-10T00:00:00Z"
        invalid["patches"].append(duplicate_head)
        self.assertTrue(any("open heads" in e.lower() for e in validate_registry(invalid, ROOT)))
        invalid = copy.deepcopy(self.registry)
        invalid["patches"][0]["lexicon_path"] = "contracts/lexicons/no-such-file.json"
        self.assertTrue(any("missing or unsafe lexicon_path" in e.lower() for e in validate_registry(invalid, ROOT)))

    def test_explicit_micro_hotfix_and_pbe_resolution(self):
        cases = [
            ({"title": "TFT patch 19.1b", "published_at_utc": "2026-12-03T12:00:00Z"}, "19.1b"),
            ({"title": "TFT 19.1b hf1", "published_at_utc": "2026-12-04T12:00:00Z"}, "19.1b-hf1"),
            ({"patch": "19.2-pbe", "title": "[PBE] Set 19 patch 19.2", "published_at_utc": "2026-12-03T12:00:00Z"}, "19.2-pbe"),
        ]
        for raw, patch in cases:
            with self.subTest(patch=patch):
                result = resolve_patch_metadata(raw, self.registry, allow_pbe=True)
                self.assertEqual(result.patch_status, "resolved")
                self.assertEqual(result.patch_id, patch)

    def test_wildcard_not_resolved_and_recorded_at_is_ignored(self):
        result = resolve_patch_metadata({"patch": "19.x", "recorded_at": "2026-11-28T12:00:00Z"}, self.registry)
        self.assertEqual(result.patch_status, "ambiguous")
        self.assertIsNone(result.patch_id)
        self.assertNotEqual(result.published_at_utc, "2026-11-28T12:00:00Z")
        self.assertNotIn("19.x", result.candidate_patch_ids)

    def test_major_only_timestamp_and_missing_or_date_window(self):
        exact = resolve_patch_metadata({"title": "TFT Patch 19.1", "published_at_utc": "2026-12-03T12:00:00Z"}, self.registry)
        self.assertEqual(exact.patch_id, "19.1b")
        missing = resolve_patch_metadata({"title": "TFT Patch 19.1"}, self.registry)
        self.assertEqual(missing.patch_status, "ambiguous")
        dated = resolve_patch_metadata({"title": "TFT Patch 19.1", "upload_date": "20261203"}, self.registry)
        self.assertEqual(dated.patch_status, "ambiguous")

    def test_timestamp_boundary_delayed_upload_conflicts_and_side_modes(self):
        boundary = resolve_patch_metadata({"set": "19", "published_at_utc": "2026-12-02T23:59:00Z"}, self.registry)
        self.assertEqual(boundary.patch_status, "ambiguous")
        delayed = resolve_patch_metadata({"title": "TFT patch 19.1b", "published_at_utc": "2026-12-10T12:00:00Z"}, self.registry)
        self.assertEqual((delayed.patch_status, delayed.patch_id), ("resolved", "19.1b"))
        conflict = resolve_patch_metadata({"set": "16", "title": "TFT set 19 patch 19.1b"}, self.registry)
        self.assertEqual(conflict.patch_status, "conflict")
        side = resolve_patch_metadata({"set": "19", "title": "TFT Double Up Set 19 19.1"}, self.registry)
        self.assertEqual(side.patch_status, "rejected_mode")

    def test_prerelease_micro_and_hotfix_before_effective_date_conflict(self):
        prerelease_registry = copy.deepcopy(self.registry)
        for patch in prerelease_registry["patches"]:
            if patch["set_id"] == "set16":
                patch.update(interval_status="sourced", source="test:fixture", retrieved_at_utc="2026-12-06T00:00:00Z")
        template = next(p for p in prerelease_registry["patches"] if p["set_id"] == "set16")
        additions = []
        for patch_id, micro, hotfix in (("16.6b", "b", None), ("16.6-hf1", None, "hf1")):
            patch = copy.deepcopy(template)
            patch.update(patch_id=patch_id, major_patch="16.6", micro_patch=micro, hotfix_id=hotfix,
                         effective_from_utc="2026-12-01T00:00:00Z", effective_to_utc=None)
            additions.append(patch)
        prerelease_registry["patches"].extend(additions)
        for patch_id, token in (("16.6b", "16.6b"), ("16.6-hf1", "16.6-hf1")):
            patch = next(p for p in prerelease_registry["patches"] if p["patch_id"] == patch_id)
            effective = datetime.fromisoformat(patch["effective_from_utc"].replace("Z", "+00:00"))
            published = (effective - timedelta(days=2)).isoformat().replace("+00:00", "Z")
            with self.subTest(patch_id=patch_id):
                result = resolve_patch_metadata({"set_id": patch["set_id"], "patch": token, "published_at_utc": published}, prerelease_registry)
                self.assertEqual(result.patch_status, "conflict")

    def test_version_parser_rejects_three_part_version_and_padded_pbe_signals(self):
        three_part = resolve_patch_metadata({"title": "TFT Patch 16.6.1"}, self.registry)
        self.assertEqual(three_part.patch_status, "unresolved")
        padded_pbe = resolve_patch_metadata({"patch": " 19.2-PBE ", "environment": " PBE "}, self.registry, allow_pbe=False)
        self.assertEqual(padded_pbe.patch_status, "conflict")

    def test_v1_13_entry_compat_preserves_provenance_assignments(self):
        manifest = json.loads((ROOT / "manifests/evidence/calibration.manifest.json").read_text(encoding="utf-8"))
        normalized = normalize_manifest_v1_compat(manifest, self.registry)
        self.assertEqual(len(normalized["entries"]), 13)
        self.assertEqual(sum(e["patch"] == "19.x" for e in manifest["entries"]), 12)
        self.assertTrue(all(e["patch_status"] == "ambiguous" and e["patch_id"] is None and e["candidate_patch_ids"] for e in normalized["entries"] if e.get("legacy_patch_hint")))
        legacy_exact=normalized["entries"][2]
        self.assertEqual(legacy_exact["patch_status"],"resolved")
        self.assertEqual(legacy_exact["candidate_patch_ids"],[])
        self.assertTrue(all(e.get("published_at_utc") in (None, e.get("published_at_utc")) and e.get("published_at_utc") != e.get("recorded_at") for e in normalized["entries"]))
        self.assertEqual(normalized["vod_assignments"], manifest["vod_assignments"])
        self.assertTrue(any(a.get("crops_pending") for a in normalized["vod_assignments"]))
        self.assertEqual(normalized["entries"][2]["patch_id"],"19.1b")

    def test_backfill_is_idempotent_and_preserves_protected_fields(self):
        manifest = json.loads((ROOT / "manifests/evidence/calibration.manifest.json").read_text(encoding="utf-8"))
        cache = {e["video_id"]: {"title": "TFT Set 19 ranked", "published_at_utc": "2026-12-03T12:00:00Z"} for e in manifest["entries"]}
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "manifest.json"
            path.write_text(json.dumps(manifest), encoding="utf-8")
            cache_path = Path(td) / "cache.json"
            cache_path.write_text(json.dumps(cache), encoding="utf-8")
            # No metadata preserves legacy uncertainty and candidate patches.
            backfill_manifest(path, REGISTRY_PATH)
            unassisted = json.loads(path.read_text(encoding="utf-8"))
            self.assertTrue(all(e["patch_status"] == "ambiguous" for e in unassisted["entries"] if e.get("legacy_patch_hint")))
            self.assertEqual(unassisted["entries"][2]["patch_id"], "19.1b")
            path.write_text(json.dumps(manifest), encoding="utf-8")
            first = backfill_manifest(path, REGISTRY_PATH, metadata_cache=cache_path)
            after_first = path.read_bytes()
            second = backfill_manifest(path, REGISTRY_PATH, metadata_cache=cache_path)
            self.assertEqual(path.read_bytes(), after_first)
            self.assertEqual(first, second)
            updated = json.loads(path.read_text(encoding="utf-8"))
            original = manifest["entries"]
            for before, after in zip(original, updated["entries"]):
                for key in ("sha256", "drive_file_id", "recorded_at"):
                    self.assertEqual(after.get(key), before.get(key))
            self.assertEqual(updated["vod_assignments"], manifest["vod_assignments"])
            self.assertEqual(updated["schema"], "tft.evidence.manifest.v2")
            self.assertTrue(all(e["patch_status"] in ("resolved", "ambiguous") for e in updated["entries"]))

    def test_allow_pbe_false_rejects_explicit_and_timestamp_inferred_pbe(self):
        for raw in (
            {"title": "TFT Patch 19.2", "published_at_utc": "2026-12-03T12:00:00Z"},
            {"published_at_utc": "2026-11-28T12:00:00Z"},
            {"patch": "19.2-pbe"},
            {"environment": "pbe", "patch": "19.2"},
        ):
            with self.subTest(raw=raw):
                result = resolve_patch_metadata(raw, self.registry, allow_pbe=False)
                self.assertNotEqual(result.environment, "pbe")
                self.assertIn(result.patch_status, ("conflict", "unresolved", "ambiguous"))

    def test_bad_calendar_dates_do_not_crash(self):
        for value in ("20259999", "2025-13-01"):
            with self.subTest(value=value):
                result = resolve_patch_metadata({"set": "19", "upload_date": value}, self.registry)
                self.assertIn(result.patch_status, ("unresolved", "ambiguous"))

    def test_release_day_date_window_can_resolve_b_patch(self):
        result = resolve_patch_metadata({"title": "TFT Patch 19.1b", "upload_date": "20261203"}, self.registry)
        self.assertEqual((result.patch_status, result.patch_id), ("resolved", "19.1b"))

    def test_patch_parser_ignores_percent_stats_whitespace_micro_and_set_number(self):
        for title in ("TFT Patch 19.1 A tier", "TFT Set 19 54.2% wr"):
            result = resolve_patch_metadata({"title": title}, self.registry)
            self.assertNotEqual(result.patch_status, "conflict")
        no_set = resolve_patch_metadata({"title": "TFT S1 patch 19.1b"}, self.registry)
        self.assertEqual(no_set.set_id, "set19")

    def test_unnumbered_hotfix_and_malformed_explicit_patch_are_not_silently_base(self):
        hotfix = resolve_patch_metadata({"title": "TFT Patch 19.1 hotfix"}, self.registry)
        self.assertIn(hotfix.patch_status, ("ambiguous", "unresolved"))
        for token in ("19.1-hotfix1", "19.x-pbe"):
            with self.subTest(token=token):
                result = resolve_patch_metadata({"patch": token}, self.registry, allow_pbe=True)
                self.assertIn(result.patch_status, ("unresolved", "conflict"))

    def test_explicit_environment_conflicts_with_pbe_signals(self):
        for raw in ({"environment": "live", "title": "TFT Patch 19.2 PBE"},
                    {"environment": "live", "patch": "19.2-pbe"}):
            with self.subTest(raw=raw):
                self.assertEqual(resolve_patch_metadata(raw, self.registry, allow_pbe=True).patch_status, "conflict")

    def test_token_restricts_live_pbe_overlap_and_set_id_is_honored(self):
        token = resolve_patch_metadata({"patch": "19.1-pbe", "published_at_utc": "2026-11-18T12:00:00Z"}, self.registry, allow_pbe=True)
        self.assertEqual(token.patch_id, "19.1-pbe")
        live_token = resolve_patch_metadata({"title": "TFT Patch 19.1", "published_at_utc": "2026-12-03T12:00:00Z"}, self.registry, allow_pbe=True)
        self.assertEqual(live_token.patch_id, "19.1b")
        selected = resolve_patch_metadata({"set_id": "set19", "published_at_utc": "2026-12-03T12:00:00Z"}, self.registry)
        self.assertEqual(selected.set_id, "set19")

    def test_unsourced_historical_intervals_never_resolve_by_timestamp(self):
        result = resolve_patch_metadata({"upload_date": "2024-01-20"}, self.registry)
        self.assertEqual((result.patch_status, result.patch_id), ("unresolved", None))
        self.assertNotEqual(result.ruleset_id, "set11:11.1:live")

    def test_unsourced_date_does_not_hide_explicit_patch_or_confirm_title_token(self):
        explicit = resolve_patch_metadata({"patch": "14.1", "upload_date": "2026-11-28"}, self.registry)
        self.assertEqual((explicit.patch_status, explicit.patch_id, explicit.set_id), ("resolved", "14.1", "set14"))
        title_only = resolve_patch_metadata({"title": "TFT Patch 14.1", "upload_date": "2026-11-28"}, self.registry)
        self.assertEqual(title_only.patch_status, "ambiguous")

    def test_timestamp_only_resolution_populates_set_id(self):
        result = resolve_patch_metadata({"published_at_utc": "2026-12-03T12:00:00Z"}, self.registry)
        self.assertEqual(result.patch_status, "resolved")
        self.assertEqual(result.set_id, "set19")

    def test_same_patch_token_with_overlapping_live_and_pbe_windows_is_ambiguous(self):
        overlap=copy.deepcopy(self.registry)
        pbe=copy.deepcopy(next(p for p in overlap["patches"] if p["patch_id"]=="20.1-pbe"))
        pbe.update(set_id="set19",patch_id="19.1-pbe",major_patch="19.1",effective_from_utc="2026-12-03T00:00:00Z",effective_to_utc="2026-12-04T00:00:00Z",interval_status="sourced",source="test:fixture",retrieved_at_utc="2026-12-06T00:00:00Z")
        overlap["patches"].append(pbe)
        result=resolve_patch_metadata({"title":"TFT Patch 19.1","published_at_utc":"2026-12-03T12:00:00Z"},overlap,allow_pbe=True)
        self.assertEqual(result.patch_status,"ambiguous")
        self.assertIn("19.1-pbe",result.candidate_patch_ids)

    def test_v1_exact_match_and_wildcards_support_sets_10_through_20(self):
        manifest = {"schema": "tft.evidence.manifest.v1", "entries": [
            {"patch": "19.1"}, *[{"patch": f"{i}.x"} for i in range(10, 21)],
        ]}
        normalized = normalize_manifest_v1_compat(manifest, self.registry)
        self.assertEqual(normalized["entries"][0]["patch_id"], "19.1")
        for i,entry in enumerate(normalized["entries"][1:],start=10):
            self.assertEqual(entry["set_id"],f"set{i}")
            self.assertEqual(entry["patch_status"],"ambiguous")
            expected_live = [p["patch_id"] for p in self.registry["patches"] if p["set_id"] == f"set{i}" and p["environment"] == "live"]
            self.assertEqual(entry["candidate_patch_ids"], expected_live)

    def test_v1_wildcard_candidates_exclude_pbe_patches(self):
        normalized = normalize_manifest_v1_compat({"schema": "tft.evidence.manifest.v1", "entries": [{"patch": "19.x"}]}, self.registry)
        entry = normalized["entries"][0]
        self.assertTrue(entry["candidate_patch_ids"])
        self.assertTrue(all(p["environment"] == "live" for p in self.registry["patches"] if p["patch_id"] in entry["candidate_patch_ids"]))
        self.assertNotIn("19.2-pbe", entry["candidate_patch_ids"])

    def test_validate_registry_rejects_missing_bad_lexicon_hash_and_components(self):
        for mutate in (
            lambda p: p.pop("lexicon_sha256"),
            lambda p: p.update(lexicon_sha256=""),
            lambda p: p.update(major_patch="19.1b"),
            lambda p: p.update(micro_patch="bb"),
            lambda p: p.update(hotfix_id="hotfix"),
        ):
            invalid = copy.deepcopy(self.registry)
            mutate(invalid["patches"][-2])
            self.assertTrue(validate_registry(invalid, ROOT))

    def test_validate_registry_handles_bad_structure_and_bad_intervals_without_crashing(self):
        for mutate in (
            lambda r: r.update(sets=[]),
            lambda r: r.update(patches=None),
            lambda r: r.pop("sets"),
            lambda r: r.pop("patches"),
            lambda r: r["patches"][0].update(effective_from_utc="nonsense"),
        ):
            invalid = copy.deepcopy(self.registry)
            mutate(invalid)
            self.assertIsInstance(validate_registry(invalid, ROOT), list)
            self.assertTrue(validate_registry(invalid, ROOT))

    def test_backfill_cache_fallback_null_entries_and_none_merge_and_timestamp(self):
        doc = {"schema": "tft.evidence.manifest.v2", "entries": [
            {"video_id": "missing", "canonical_url": "url-key", "set_id": "set19"},
            {"video_id": "float", "set_id": "set19"},
        ]}
        cache = {"videos": {"url-key": {"title": "TFT Patch 19.1b", "upload_date": "20261203"},
                             "float": {"title": "TFT Patch 19.1b", "timestamp": 1796299200.5}}}
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "manifest.json"
            path.write_text(json.dumps(doc), encoding="utf-8")
            cache_path = Path(td) / "cache.json"
            cache_path.write_text(json.dumps(cache), encoding="utf-8")
            backfill_manifest(path, REGISTRY_PATH, metadata_cache=cache_path)
            updated = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(updated["entries"][0]["patch_id"], "19.1b")
            self.assertEqual(updated["entries"][1]["patch_id"], "19.1b")
            self.assertIsInstance(updated["entries"][1]["published_at_utc"], str)

    def test_backfill_null_entries_and_cache_shape_are_safe(self):
        for doc, cache in (({"schema": "tft.evidence.manifest.v2", "entries": None}, {"videos": []}),
                           ({"schema": "tft.evidence.manifest.v2", "entries": []}, {"videos": []})):
            with tempfile.TemporaryDirectory() as td:
                path = Path(td) / "manifest.json"
                path.write_text(json.dumps(doc), encoding="utf-8")
                cache_path = Path(td) / "cache.json"
                cache_path.write_text(json.dumps(cache), encoding="utf-8")
                self.assertEqual(backfill_manifest(path, REGISTRY_PATH, metadata_cache=cache_path)["entries"], 0)

    def test_backfill_cache_lookup_falls_back_through_video_url_and_source(self):
        doc = {"schema": "tft.evidence.manifest.v2", "entries": [
            {"video_id": "no-match", "canonical_url": "url-key"},
            {"video_id": "also-no-match", "source": "source-key"},
        ]}
        cache = {"url-key": {"title": "TFT Patch 19.1b", "upload_date": "20261203"},
                 "source-key": {"title": "TFT Patch 19.1b", "upload_date": "20261203"}}
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "manifest.json"
            path.write_text(json.dumps(doc), encoding="utf-8")
            cache_path = Path(td) / "cache.json"
            cache_path.write_text(json.dumps(cache), encoding="utf-8")
            backfill_manifest(path, REGISTRY_PATH, metadata_cache=cache_path)
            self.assertTrue(all(e["patch_id"] == "19.1b" for e in json.loads(path.read_text(encoding="utf-8"))["entries"]))

    def test_invalid_published_value_uses_safe_timestamp_once_and_ignores_none_cache_fields(self):
        doc = {"schema": "tft.evidence.manifest.v2", "entries": [
            {"video_id": "v", "title": "TFT Patch 19.1b", "published_at_utc": "not-a-date"},
            {"video_id": "bad", "title": "TFT Patch 19.1c"},
        ]}
        cache = {"videos": {"v": {"title": None, "timestamp": 1796299200.5},
                             "bad": {"timestamp": "not-numeric"}}}
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "manifest.json"
            path.write_text(json.dumps(doc), encoding="utf-8")
            cache_path = Path(td) / "cache.json"
            cache_path.write_text(json.dumps(cache), encoding="utf-8")
            backfill_manifest(path, REGISTRY_PATH, metadata_cache=cache_path)
            first=path.read_bytes()
            entries=json.loads(first)["entries"]
            self.assertEqual(entries[0]["patch_id"], "19.1b")
            self.assertEqual(entries[1]["patch_id"], "19.1c")
            backfill_manifest(path, REGISTRY_PATH, metadata_cache=cache_path)
            self.assertEqual(path.read_bytes(), first)

    def test_manifest_write_fsyncs_temp_then_replaces_atomically(self):
        doc = {"schema": "tft.evidence.manifest.v2", "entries": []}
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "manifest.json"
            path.write_text(json.dumps(doc), encoding="utf-8")
            with mock_patch("backfill_manifest_patches.os.fsync", wraps=os.fsync) as fsync_mock, \
                 mock_patch("backfill_manifest_patches.os.replace", wraps=os.replace) as replace_mock:
                backfill_manifest(path, REGISTRY_PATH)
            fsync_mock.assert_called_once()
            replace_mock.assert_called_once()
            self.assertEqual(Path(replace_mock.call_args.args[0]).parent, path.parent)
            self.assertEqual(Path(replace_mock.call_args.args[1]), path)

    def test_backfill_published_timestamp_is_normalized_and_text_only_removed_idempotently(self):
        doc = {"schema": "tft.evidence.manifest.v2", "entries": [
            {"video_id": "date", "set_id": "set19"},
            {"video_id": "text", "title": "TFT Patch 19.1b", "set_id": "set19"},
        ]}
        cache = {"date": {"title": "TFT Patch 19.1b", "upload_date": "20261203"},
                 "text": {"title": "TFT Patch 19.1b"}}
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "manifest.json"
            path.write_text(json.dumps(doc), encoding="utf-8")
            cache_path = Path(td) / "cache.json"
            cache_path.write_text(json.dumps(cache), encoding="utf-8")
            backfill_manifest(path, REGISTRY_PATH, metadata_cache=cache_path)
            first = path.read_bytes()
            data = json.loads(first)
            self.assertEqual(data["entries"][0]["published_at_utc"], "2026-12-03")
            self.assertNotIn("published_at_utc", data["entries"][1])
            backfill_manifest(path, REGISTRY_PATH, metadata_cache=cache_path)
            self.assertEqual(path.read_bytes(), first)

    def test_v1_wildcard_stays_ambiguous_without_patch_identifying_metadata(self):
        manifest = {"schema": "tft.evidence.manifest.v1", "entries": [
            {"patch": "19.x", "recorded_at": "2026-11-28T12:00:00Z", "video_id": "a"},
            {"patch": "19.x", "video_id": "b"},
        ]}
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "manifest.json"
            path.write_text(json.dumps(manifest), encoding="utf-8")
            cache_path = Path(td) / "cache.json"
            cache_path.write_text(json.dumps({"a": {"title": "TFT Set 19"}, "b": {"title": "TFT Set 19"}}), encoding="utf-8")
            backfill_manifest(path, REGISTRY_PATH, metadata_cache=cache_path)
            for entry in json.loads(path.read_text(encoding="utf-8"))["entries"]:
                self.assertEqual(entry["patch_status"], "ambiguous")
                self.assertTrue(entry["candidate_patch_ids"])

    def test_backfill_resolves_v1_wildcard_from_cached_title_and_upload_date(self):
        manifest = {"schema": "tft.evidence.manifest.v1", "entries": [
            {"patch": "19.x", "video_id": "cached-video"},
        ]}
        cache = {"videos": {"cached-video": {"title": "TFT Patch 19.1b", "upload_date": "20261203"}}}
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "manifest.json"
            path.write_text(json.dumps(manifest), encoding="utf-8")
            cache_path = Path(td) / "cache.json"
            cache_path.write_text(json.dumps(cache), encoding="utf-8")
            backfill_manifest(path, REGISTRY_PATH, metadata_cache=cache_path)
            entry = json.loads(path.read_text(encoding="utf-8"))["entries"][0]
        self.assertEqual(entry["patch_status"], "resolved")
        self.assertEqual(entry["patch_id"], "19.1b")
        self.assertEqual(entry["patch"], "19.1b")
        self.assertEqual(entry["environment"], "live")
        self.assertEqual(entry["ruleset_id"], "set19:19.1b:live")
        self.assertEqual(entry["published_at_utc"], "2026-12-03")

    def test_backfill_preserves_explicit_environment_over_cache(self):
        manifest = {"schema": "tft.evidence.manifest.v2", "entries": [
            {"video_id": "explicit-live", "set_id": "set19", "environment": "live",
             "patch": "19.1b", "title": "TFT Patch 19.1b", "upload_date": "2026-12-03"},
            {"video_id": "cached-pbe", "set_id": "set19", "patch": "19.2-pbe",
             "title": "TFT Set 19 PBE Patch 19.2"},
        ]}
        cache = {"explicit-live": {"environment": "pbe", "title": "TFT Patch 19.1b"},
                 "cached-pbe": {"environment": "pbe", "title": "TFT Set 19 PBE Patch 19.2"}}
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "manifest.json"
            cache_path = Path(td) / "cache.json"
            path.write_text(json.dumps(manifest), encoding="utf-8")
            cache_path.write_text(json.dumps(cache), encoding="utf-8")
            backfill_manifest(path, REGISTRY_PATH, metadata_cache=cache_path)
            entries = json.loads(path.read_text(encoding="utf-8"))["entries"]
            entry, cached_entry = entries
        self.assertEqual(entry["patch_status"], "resolved")
        self.assertEqual(entry["environment"], "live")
        self.assertEqual(entry["ruleset_id"], "set19:19.1b:live")
        self.assertEqual(cached_entry["environment"], "pbe")

    def test_boundary_day_backfill_is_ambiguous_on_repeated_runs(self):
        doc = {"schema": "tft.evidence.manifest.v2", "entries": [
            {"video_id": "boundary", "upload_date": "2026-12-02", "environment": "live", "set_id": "set19"},
        ]}
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "manifest.json"
            path.write_text(json.dumps(doc), encoding="utf-8")
            for _ in range(2):
                backfill_manifest(path, REGISTRY_PATH)
                entry = json.loads(path.read_text(encoding="utf-8"))["entries"][0]
                self.assertEqual(entry["patch_status"], "ambiguous")
                self.assertEqual(entry["published_at_utc"], "2026-12-02")

    def test_non_resolved_backfill_preserves_date_and_clears_stale_metadata(self):
        doc = {"schema": "tft.evidence.manifest.v2", "entries": [
            {"video_id": "conflict", "title": "TFT Patch 19.2 PBE", "set_id": "set19",
             "environment": "live", "published_at_utc": "2026-12-03T12:00:00Z",
             "major_patch": "19.2", "micro_patch": None, "hotfix_id": None,
             "ruleset_ref": {"ruleset_id": "stale"}, "lexicon_path": "stale.json"},
            {"video_id": "set-conflict", "title": "TFT Set 16", "set_id": "set19"},
        ]}
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "manifest.json"
            path.write_text(json.dumps(doc), encoding="utf-8")
            for _ in range(2):
                backfill_manifest(path, REGISTRY_PATH)
                entries = json.loads(path.read_text(encoding="utf-8"))["entries"]
                env_conflict, set_conflict = entries
                self.assertEqual(env_conflict["patch_status"], "conflict")
                self.assertEqual(env_conflict["environment"], "live")
                self.assertEqual(env_conflict["published_at_utc"], "2026-12-03T12:00:00Z")
                self.assertEqual(set_conflict["patch_status"], "conflict")
                self.assertEqual(set_conflict["set_id"], "set19")
            for field in ("major_patch", "micro_patch", "hotfix_id", "ruleset_ref", "lexicon_path"):
                self.assertNotIn(field, env_conflict)

    def test_non_dry_run_backfill_uses_shared_evidence_lock(self):
        from contextlib import nullcontext
        doc = {"schema": "tft.evidence.manifest.v2", "entries": []}
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "manifest.json"
            path.write_text(json.dumps(doc), encoding="utf-8")
            with mock_patch("backfill_manifest_patches.file_lock", return_value=nullcontext()) as lock:
                backfill_manifest(path, REGISTRY_PATH)
                lock.assert_called_once_with(path.parent / ".vod-evidence.lock")
            with mock_patch("backfill_manifest_patches.file_lock") as lock:
                backfill_manifest(path, REGISTRY_PATH, dry_run=True)
                lock.assert_not_called()

    def test_boundary_grace_is_clamped_and_hotfix_can_resolve_by_text(self):
        hotfix = resolve_patch_metadata({"patch": "19.1b-hf1"}, self.registry)
        self.assertEqual((hotfix.patch_status, hotfix.patch_id), ("resolved", "19.1b-hf1"))
        negative = resolve_patch_metadata({"set_id": "set19", "published_at_utc": "2026-11-25T18:00:00Z"}, self.registry, boundary_grace_sec=-100)
        self.assertNotEqual(negative.patch_status, "ambiguous")

    def test_custom_registry_resolves_relative_assets_from_registry_location(self):
        registry = copy.deepcopy(self.registry)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "assets").mkdir()
            for p in registry["patches"]:
                source_lex = ROOT / p["lexicon_path"]
                source_rules = ROOT / p["ruleset_ref"]["ruleset_path"]
                lex_name = source_lex.name
                rule_name = source_rules.name
                (root / "assets" / lex_name).write_bytes(source_lex.read_bytes())
                (root / "assets" / rule_name).write_bytes(source_rules.read_bytes())
                p["lexicon_path"] = f"assets/{lex_name}"
                p["ruleset_ref"]["ruleset_path"] = f"assets/{rule_name}"
            registry_path = root / "registry.json"
            registry_path.write_text(json.dumps(registry), encoding="utf-8")
            from patch_registry import load_patch_registry
            self.assertEqual(load_patch_registry(registry_path)["schema"], "tft.patch_registry.v1")


if __name__ == "__main__":
    unittest.main()

