"""Leakage regressions for the public VOD ledger."""
import hashlib
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from vod_split import LEDGER, audit, read_manifest


def record(n, split="train", **fields):
    defaults = dict(record_id=f"record-{n}", source_id=f"source-{n}",
                    match_id=f"match-{n}", hotfix_id="19.1+2026-12-08",
                    exposed=False, artifact_sha256=f"{n:064x}", split=split)
    return {**defaults, **fields}


class SplitPolicyTests(unittest.TestCase):
    def test_existing_ledger_pins_one_exposed_match(self):
        rows = read_manifest(LEDGER)
        self.assertEqual(audit(rows), {"records": 4, "splits": {"quarantine": 4}, "errors": []})
        self.assertEqual({r["match_id"] for r in rows}, {"robin-pov-01"})
        self.assertTrue(all(r["exposed"] is True for r in rows))
        for row in rows:
            data = (LEDGER.parent / row["record_id"]).read_bytes()
            self.assertEqual(hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest(), row["artifact_sha256"])

    def test_alias_same_source_cannot_enter_holdout(self):
        errors = audit(read_manifest(LEDGER) + [
            record(1, "holdout", source_id="youtube:x_6RT4-gby0")])["errors"]
        self.assertTrue(any("holdout reuses exposed source" in e for e in errors))

    def test_previous_segment_alias_cannot_be_held_even_after_reupload(self):
        errors = audit(read_manifest(LEDGER) + [
            record(1, "holdout", match_id="youtube-x_6RT4-gby0-late60s")])["errors"]
        self.assertTrue(any("holdout reuses exposed match" in e for e in errors))

    def test_different_pov_same_match_cannot_cross_split(self):
        self.assertTrue(audit([record(1), record(2, "development", match_id="match-1")])["errors"])

    def test_same_match_conflicting_hotfix_fails_even_within_split(self):
        errors = audit([record(1), record(2, match_id="match-1", hotfix_id="19.1+launch")])["errors"]
        self.assertTrue(any("conflicting hotfix" in e for e in errors))

    def test_alias_that_shares_frame_digest_is_detected(self):
        duplicate = ["a" * 64]
        self.assertTrue(audit([record(1, frame_sha256=duplicate),
                               record(2, "holdout", frame_sha256=duplicate)])["errors"])

    def test_unknown_identity_patch_or_exposure_must_be_quarantined(self):
        for field in ("hotfix_id", "match_id", "source_id", "exposed"):
            with self.subTest(field=field):
                self.assertTrue(audit([record(1, "holdout", **{field: None})])["errors"])
                self.assertFalse(audit([record(1, "quarantine", **{field: None})])["errors"])

    def test_distinct_matches_same_hotfix_can_use_distinct_splits(self):
        self.assertFalse(audit([record(1), record(2, "holdout")])["errors"])

    def test_do_not_open_sealed_metadata_path(self):
        with self.assertRaisesRegex(ValueError, "sealed paths"):
            read_manifest(Path("holdout-sealed") / "no-read.json")


if __name__ == "__main__":
    unittest.main()
