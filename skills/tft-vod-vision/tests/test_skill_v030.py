"""Tests for the tft-vod-vision canonicalization and consistency gates."""

from __future__ import annotations

import json
import pathlib
import subprocess
import sys
import tempfile
import unittest
import zipfile

SKILL_ROOT = pathlib.Path(__file__).resolve().parents[1]
REPO_ROOT = SKILL_ROOT.parents[1]
SCRIPTS_DIR = SKILL_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import canonicalize_vod_output  # noqa: E402
import pack_skill_bundle  # noqa: E402


class SkillV030Tests(unittest.TestCase):
    def test_version_and_lexicon_sync(self) -> None:
        ver = json.loads((SKILL_ROOT / "version.json").read_text(encoding="utf-8"))
        self.assertEqual(ver["version"], "0.3.1")
        self.assertEqual(ver["upgraded_from"], "0.3.0")
        lex = json.loads((SKILL_ROOT / "references" / "set19-lexicon.json").read_text(encoding="utf-8"))
        hud = json.loads((REPO_ROOT / "src" / "data" / "set19-hud.json").read_text(encoding="utf-8"))
        self.assertEqual(len(lex["champions"]), len(hud["champions"]))
        self.assertIn("observed", lex["enums"]["status"])

    def test_canonicalize_aliases_sorting_and_unknown_invariants(self) -> None:
        raw = {
            "events": [
                {"pts_ns": 2000, "frame": 20, "kind": "buy", "champion": "DA_Elise19"},
                {"pts_ns": 1000, "frame": 10, "kind": "shop_refresh", "shop": ["Elise", "BadChampX"]},
            ],
            "timeline": [
                {"pts_ns": 1000, "frame": 10, "status": "obscured", "gold": 0},
            ],
        }
        canonical, report = canonicalize_vod_output.canonicalize_document(raw)
        self.assertEqual(canonical["events"][0]["pts_ns"], 1000)
        self.assertEqual(canonical["events"][0]["shop"][0], "elise")
        self.assertEqual(canonical["events"][1]["champion"], "elise")
        self.assertEqual(report["unknown_champions"], ["BadChampX"])
        self.assertEqual(len(report["invariant_errors"]), 1)
        self.assertFalse(report["valid"])

    def test_canonicalize_rejects_invalid_enums(self) -> None:
        raw = {
            "status": "invented",
            "timeline": [{"hud": {"view_mode": "sideways"}}],
            "events": [
                {"kind": "reroll"}, {"event_kind": None}, {"type": "invented"},
                {"type": "buy"}, {"kind": "buy", "type": "unrelated"},
            ],
        }
        _, report = canonicalize_vod_output.canonicalize_document(raw)
        self.assertEqual(report["invalid_enums"], [
            {"path": "status", "field": "status", "value": "invented"},
            {"path": "timeline[0].hud.view_mode", "field": "view_mode", "value": "sideways"},
            {"path": "events[0].kind", "field": "kind", "value": "reroll"},
            {"path": "events[1].event_kind", "field": "event_kind", "value": None},
            {"path": "events[2].type", "field": "type", "value": "invented"},
        ])
        self.assertFalse(report["valid"])

    def test_canonicalize_checks_nested_zero_and_status_overrides(self) -> None:
        raw = {"timeline": [{
            "status": "obscured",
            "hud": {"gold": 0.0, "level": 0, "level_status": "observed"},
            "state": {"economy": {"status": "inferred", "level": 0, "price": 0.0}},
            "player": {"status": "observed", "gold": 0},
        }]}
        _, report = canonicalize_vod_output.canonicalize_document(raw)
        self.assertEqual(report["invariant_errors"], [
            "timeline[0].hud: field 'gold' is 0 when status='obscured' (unknown != 0)",
            "timeline[0].state.economy: field 'level' is 0 when status='inferred' (unknown != 0)",
            "timeline[0].state.economy: field 'price' is 0 when status='inferred' (unknown != 0)",
        ])
        self.assertFalse(report["valid"])

    def test_canonicalize_cli_require_complete(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = pathlib.Path(tmp) / "raw.json"
            src.write_text('{"events": []}', encoding="utf-8")
            command = [
                sys.executable, str(SCRIPTS_DIR / "canonicalize_vod_output.py"), str(src),
                "--out", str(src.with_name("canonical.json")), "--strict",
            ]
            legacy = subprocess.run(command, capture_output=True, text=True)
            complete = subprocess.run([*command, "--require-complete"], capture_output=True, text=True)
        self.assertEqual(legacy.returncode, 0, legacy.stderr)
        self.assertEqual(complete.returncode, 1, complete.stderr)
        self.assertEqual(json.loads(complete.stdout)["missing_keys"], ["coverage", "timeline", "boundary_candidates"])

    def test_canonicalize_cli_require_complete_rejects_null_coverage(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = pathlib.Path(tmp) / "raw.json"
            src.write_text('{"coverage": null, "timeline": [], "events": [], "boundary_candidates": []}',
                           encoding="utf-8")
            result = subprocess.run([
                sys.executable, str(SCRIPTS_DIR / "canonicalize_vod_output.py"), str(src),
                "--out", str(src.with_name("canonical.json")), "--strict", "--require-complete",
            ], capture_output=True, text=True)
        self.assertEqual(result.returncode, 1, result.stderr)
        audit = json.loads(result.stdout)
        self.assertEqual(audit["missing_keys"], [])
        self.assertEqual(audit["invariant_errors"], ["coverage: expected dict"])
        self.assertFalse(audit["valid"])

    def _check_runs(self, *runs: dict, tolerance_ms: int = 100) -> tuple[int, dict]:
        with tempfile.TemporaryDirectory() as tmp:
            paths = []
            for index, run in enumerate(runs):
                path = pathlib.Path(tmp) / f"run_{index}.json"
                path.write_text(json.dumps(run), encoding="utf-8")
                paths.append(str(path))
            result = subprocess.run([
                sys.executable, str(SCRIPTS_DIR / "check_consistency.py"), *paths,
                "--strict", "--pts-tolerance-ms", str(tolerance_ms),
            ], capture_output=True, text=True)
        self.assertTrue(result.stdout, result.stderr)
        return result.returncode, json.loads(result.stdout)

    def test_consistency_rejects_empty_runs(self) -> None:
        complete_empty = {"coverage": {}, "timeline": [], "events": [], "boundary_candidates": []}
        for empty_run in ({}, complete_empty):
            with self.subTest(run=empty_run):
                code, report = self._check_runs(empty_run, empty_run)
                self.assertEqual(code, 1)
                self.assertEqual(report["verdict"], "NEEDS_RECHECK")
                self.assertEqual(report["errors"][0]["reason"], "empty_run_cannot_promote")
                self.assertIsNone(report["agreement_rate"])

    def test_consistency_promotes_within_pts_tolerance(self) -> None:
        a = {
            "coverage": {},
            "boundary_candidates": [],
            "events": [{"pts_ns": 1_000_000_000, "kind": "buy"}],
            "timeline": [{"pts_ns": 1_000_000_000, "gold": 12, "level": 4, "stage": "2-1", "shop": ["Elise"]}],
        }
        b = {
            "coverage": {},
            "boundary_candidates": [],
            "events": [{"pts_ns": 1_100_000_000, "event_kind": "buy"}],
            "timeline": [{
                "pts_ns": 1_100_000_000,
                "state": {"economy": {"gold": 12, "level": 4}, "stage": "2-1", "shop": ["DA_Elise19"]},
            }],
        }
        code, report = self._check_runs(a, b)
        self.assertEqual(code, 0)
        self.assertEqual(report["verdict"], "PROMOTE_CANONICAL")
        self.assertEqual(report["agreement_rate"], 1.0)
        self.assertEqual(report["conflicts"], [])

    def test_consistency_reports_gold_and_event_conflicts(self) -> None:
        a = {
            "coverage": {},
            "boundary_candidates": [],
            "events": [{"pts_ns": 100, "kind": "buy"}],
            "timeline": [{"pts_ns": 100, "hud": {"gold": 12, "level": 4}}],
        }
        b = {
            "coverage": {},
            "boundary_candidates": [],
            "events": [{"pts_ns": 100, "kind": "sell"}],
            "timeline": [{"pts_ns": 100, "economy": {"gold": 10, "level": 4}}],
        }
        code, report = self._check_runs(a, b)
        self.assertEqual(code, 1)
        self.assertEqual(report["verdict"], "NEEDS_RECHECK")
        self.assertEqual(report["agreement_rate"], 0.25)
        self.assertCountEqual(report["conflicts"], [
            {"pts_ns": 100, "field": "event_kind", "run_a_val": "buy", "run_b_val": None, "pair": [0, 1]},
            {"pts_ns": 100, "field": "event_kind", "run_a_val": None, "run_b_val": "sell", "pair": [0, 1]},
            {"pts_ns": 100, "field": "gold", "run_a_val": 12, "run_b_val": 10, "pair": [0, 1]},
        ])

    def test_consistency_checks_every_pair_and_matches_events_once(self) -> None:
        def run(*timestamps: int) -> dict:
            return {
                "coverage": {},
                "boundary_candidates": [],
                "timeline": [],
                "events": [{"pts_ns": pts, "kind": "buy"} for pts in timestamps],
            }

        code, report = self._check_runs(run(100_000_000), run(0), run(200_000_000))
        self.assertEqual(code, 1)
        self.assertEqual([pair["conflict_count"] for pair in report["pairs"]], [0, 0, 2])
        self.assertEqual([conflict["pair"] for conflict in report["conflicts"]], [[1, 2], [1, 2]])
        self.assertEqual(report["agreement_rate"], 0.5)

        code, report = self._check_runs(run(100, 200), run(150))
        self.assertEqual(code, 1)
        self.assertEqual(len(report["conflicts"]), 1)
        self.assertEqual(report["agreement_rate"], 0.5)

    def test_consistency_requires_complete_runs(self) -> None:
        incomplete = {"events": [{"pts_ns": 100, "kind": "buy"}]}
        code, report = self._check_runs(incomplete, incomplete)
        self.assertEqual(code, 1)
        self.assertEqual(report["verdict"], "NEEDS_RECHECK")
        self.assertEqual(
            report["errors"][0]["canonicalization"]["missing_keys"],
            ["coverage", "timeline", "boundary_candidates"],
        )

    def test_consistency_stops_on_invalid_canonicalization(self) -> None:
        sections = {"coverage": {}, "boundary_candidates": [], "timeline": []}
        good = {**sections, "events": [{"pts_ns": 100, "kind": "buy"}]}
        bad = {**sections, "events": [{"pts_ns": 100, "kind": "bad"}]}
        code, report = self._check_runs(good, bad)
        self.assertEqual(code, 1)
        self.assertEqual(report["verdict"], "NEEDS_RECHECK")
        self.assertIsNone(report["agreement_rate"])
        self.assertEqual(report["conflicts"], [])
        self.assertFalse(report["errors"][0]["canonicalization"]["valid"])

    def test_pack_skill_bundle_deterministic_zip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_zip = pathlib.Path(tmp) / "bundle.zip"
            _, members = pack_skill_bundle.pack_skill_bundle(SKILL_ROOT, out_zip)
            self.assertIn("SKILL.md", members)
            self.assertIn("references/set19-lexicon.json", members)
            self.assertIn("scripts/canonicalize_vod_output.py", members)
            self.assertIn("scripts/check_consistency.py", members)
            with zipfile.ZipFile(out_zip, "r") as zf:
                names = set(zf.namelist())
                self.assertIn("SKILL.md", names)
                self.assertFalse(any("__pycache__" in n or n.endswith(".pyc") for n in names))


if __name__ == "__main__":
    unittest.main()
