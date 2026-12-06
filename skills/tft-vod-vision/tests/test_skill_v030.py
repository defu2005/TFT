"""Tests for the tft-vod-vision canonicalization and consistency gates."""

from __future__ import annotations

import json
import hashlib
import importlib
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

SKILL_ROOT = pathlib.Path(__file__).resolve().parents[1]
REPO_ROOT = SKILL_ROOT.parents[1]
SCRIPTS_DIR = SKILL_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import canonicalize_vod_output  # noqa: E402
import pack_skill_bundle  # noqa: E402


class SkillV030Tests(unittest.TestCase):
    def test_canonicalize_uses_registered_set_lexicon_and_rejects_bad_digest(self) -> None:
        evidence_scripts = str(REPO_ROOT / "scripts" / "evidence")
        if evidence_scripts not in sys.path:
            sys.path.insert(0, evidence_scripts)
        import patch_registry
        registry = patch_registry.load_patch_registry()
        selected = next(p for p in registry["patches"] if p["set_id"] == "set19" and p["environment"] == "live")
        canonical, report = canonicalize_vod_output.canonicalize_document(
            {}, ruleset_id=selected["ruleset_ref"]["ruleset_id"]
        )
        self.assertTrue(report["valid"])
        self.assertEqual(report["canonicalization_meta"]["ruleset_id"], selected["ruleset_ref"]["ruleset_id"])
        self.assertEqual(report["canonicalization_meta"]["patch_id"], selected["patch_id"])
        self.assertEqual(report["canonicalization_meta"]["lexicon_sha256"], selected["lexicon_sha256"])

        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            one = dict(selected)
            lexicon = root / one["lexicon_path"]
            ruleset = root / one["ruleset_ref"]["ruleset_path"]
            lexicon.parent.mkdir(parents=True)
            ruleset.parent.mkdir(parents=True)
            shutil.copyfile(patch_registry.REPO_ROOT / one["lexicon_path"], lexicon)
            shutil.copyfile(patch_registry.REPO_ROOT / one["ruleset_ref"]["ruleset_path"], ruleset)
            one["lexicon_sha256"] = "0" * 64
            bad_registry = {"schema": registry["schema"], "sets": {"set19": registry["sets"]["set19"]}, "patches": [one]}
            registry_path = root / "registry.json"
            registry_path.write_text(json.dumps(bad_registry), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "lexicon sha256 mismatch"):
                canonicalize_vod_output.canonicalize_document(
                    {}, patch_registry_path=registry_path,
                    ruleset_id=one["ruleset_ref"]["ruleset_id"],
                )

    def test_canonicalize_resolves_lexicon_from_relocated_registry_asset_root(self) -> None:
        evidence_scripts = str(REPO_ROOT / "scripts" / "evidence")
        if evidence_scripts not in sys.path:
            sys.path.insert(0, evidence_scripts)
        import patch_registry
        registry = patch_registry.load_patch_registry()
        selected = next(p for p in registry["patches"]
                        if p["set_id"] == "set19" and p["environment"] == "live")
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            asset = root / "assets" / "set19.json"
            asset.parent.mkdir()
            shutil.copyfile(patch_registry.REPO_ROOT / selected["lexicon_path"], asset)
            relocated = dict(selected, lexicon_path="assets/set19.json")
            custom_registry = dict(registry, patches=[relocated])
            registry_path = root / "registry.json"
            registry_path.write_text(json.dumps(custom_registry), encoding="utf-8")
            with mock.patch.object(patch_registry, "load_patch_registry", return_value=custom_registry):
                canonical, report = canonicalize_vod_output.canonicalize_document(
                    {}, patch_registry_path=registry_path,
                    ruleset_id=relocated["ruleset_ref"]["ruleset_id"],
                )
        self.assertTrue(report["valid"], report)
        self.assertEqual(report["canonicalization_meta"]["lexicon_sha256"], selected["lexicon_sha256"])

    def test_default_canonicalization_does_not_import_patch_registry(self) -> None:
        sys.modules.pop("patch_registry", None)
        evidence_scripts = str(REPO_ROOT / "scripts" / "evidence")
        if evidence_scripts in sys.path:
            sys.path.remove(evidence_scripts)
        importlib.reload(canonicalize_vod_output)
        canonical, report = canonicalize_vod_output.canonicalize_document({})
        self.assertTrue(report["valid"])
        self.assertIsInstance(canonical, dict)
        self.assertNotIn("patch_registry", sys.modules)
        self.assertNotIn(evidence_scripts, sys.path)

    def test_corrupted_registered_lexicon_fails_digest_before_json_read(self) -> None:
        evidence_scripts = str(REPO_ROOT / "scripts" / "evidence")
        if evidence_scripts not in sys.path:
            sys.path.insert(0, evidence_scripts)
        import patch_registry
        registry = patch_registry.load_patch_registry()
        selected = next(p for p in registry["patches"] if p["set_id"] == "set19" and p["environment"] == "live")
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            lex = root / selected["lexicon_path"]
            lex.parent.mkdir(parents=True)
            lex.write_text("not json", encoding="utf-8")
            entry = dict(selected, lexicon_path=lex.relative_to(root).as_posix())
            reg_path = root / "contracts" / "tft-patch-registry.json"
            reg_path.parent.mkdir(parents=True, exist_ok=True)
            bad_registry = dict(registry)
            bad_registry["patches"] = [entry]
            reg_path.write_text(json.dumps(bad_registry), encoding="utf-8")
            with mock.patch.object(patch_registry, "load_patch_registry", return_value=bad_registry):
                with self.assertRaisesRegex(ValueError, "Lexicon sha256 mismatch"):
                    canonicalize_vod_output.canonicalize_document({}, patch_registry_path=reg_path,
                        ruleset_id=selected["ruleset_ref"]["ruleset_id"])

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

    def test_canonicalize_normalizes_cross_session_shapes_without_rewriting_prose(self) -> None:
        raw = {
            "coverage": {"fields": ["gold", {"field": "shop", "status": "occluded", "count": 2}]},
            "timeline": [{"pts_ns": 1, "frame_index": 7, "view": "self", "visibility": "occluded",
                          "status": "occluded", "xp": [2, 10], "description": "occluded text stays"}],
            "events": [{"pts_ns": 1, "event_type": "augment_reveal"},
                       {"pts_ns": 2, "type": "augment_reroll"},
                       {"pts_ns": 3, "event_type": "augment_pick"}],
            "boundary_candidates": [],
        }
        canonical, report = canonicalize_vod_output.canonicalize_document(raw, require_complete=True)
        self.assertTrue(report["valid"], report)
        self.assertEqual(canonical["coverage"]["fields"], {
            "gold": {"status": "observed"}, "shop": {"status": "obscured", "count": 2},
        })
        row = canonical["timeline"][0]
        self.assertEqual((row["frame"], row["view_mode"], row["visibility"], row["status"], row["xp"]),
                         (7, "self", "obscured", "obscured", "2/10"))
        self.assertEqual(row["description"], "occluded text stays")
        self.assertEqual([event["kind"] for event in canonical["events"]],
                         ["augment_reveal", "augment_reroll", "augment_pick"])
        self.assertEqual(raw["timeline"][0]["status"], "occluded")

    def test_canonicalize_coverage_fields_dict_list_and_empty_list(self) -> None:
        for coverage, expected in (
            ({"fields": ["gold", {"name": "shop", "value": ["Elise"]}]},
             {"gold": {"status": "observed"}, "shop": {"value": ["Elise"]}}),
            ({"fields": []}, {}),
        ):
            canonical, report = canonicalize_vod_output.canonicalize_document({"coverage": coverage})
            self.assertTrue(report["valid"], report)
            self.assertEqual(canonical["coverage"]["fields"], expected)

    def test_canonicalize_coverage_fields_malformed_and_conflicting_duplicates_fail_closed(self) -> None:
        for fields in ([42], ["gold", " "], [{"status": "observed"}],
                       [{"field": "gold", "status": "observed"}, {"field": "gold", "status": "obscured"}],
                       "gold", None, 4):
            with self.subTest(fields=fields):
                canonical, report = canonicalize_vod_output.canonicalize_document({"coverage": {"fields": fields}})
                self.assertFalse(report["valid"], report)
                self.assertTrue(report["invariant_errors"])
                self.assertIsInstance(canonical["coverage"], dict)

    def test_consistency_blocks_correlated_and_single_pass_sanity_failures(self) -> None:
        good = {
            "coverage": {}, "boundary_candidates": [], "events": [],
            "timeline": [{"pts_ns": 0, "stage": "3-1", "gold": 12, "level": 4},
                         {"pts_ns": 1_000_000_000, "stage": "2-1", "gold": 12, "level": 4}],
        }
        code, correlated = self._check_runs(good, good)
        self.assertEqual(code, 1)
        self.assertEqual(correlated["verdict"], "NEEDS_RECHECK")
        self.assertIsNone(correlated["agreement_rate"])
        self.assertIn("stage_regression", {item["code"] for item in correlated["errors"][0]["sanity_check"]["errors"]})

        healthy = {**good, "timeline": [{**good["timeline"][0], "stage": "2-1"},
                                         {**good["timeline"][1], "stage": "2-2"}]}
        code, single = self._check_runs(healthy, good)
        self.assertEqual(code, 1)
        self.assertEqual(single["verdict"], "NEEDS_RECHECK")
        self.assertTrue(any("sanity_check" in item for item in single["errors"]))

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
                "timeline": [{"pts_ns": 0, "gold": 10, "level": 4, "stage": "2-1"}],
                "events": [{"pts_ns": pts, "kind": "buy"} for pts in timestamps],
            }

        code, report = self._check_runs(run(100_000_000), run(0), run(200_000_000))
        self.assertEqual(code, 1)
        self.assertEqual([pair["conflict_count"] for pair in report["pairs"]], [0, 0, 2])
        self.assertEqual([conflict["pair"] for conflict in report["conflicts"]], [[1, 2], [1, 2]])
        self.assertEqual(report["agreement_rate"], 11 / 13)

        code, report = self._check_runs(run(100, 200), run(150))
        self.assertEqual(code, 1)
        self.assertEqual(len(report["conflicts"]), 1)
        self.assertEqual(report["agreement_rate"], 4 / 5)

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
        sections = {
            "coverage": {}, "boundary_candidates": [],
            "timeline": [{"pts_ns": 100, "gold": 10, "level": 4, "stage": "2-1"}],
        }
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

    def test_lexicon_shorthand_aliases_resolve_cleanly(self) -> None:
        raw = {
            "coverage": {},
            "boundary_candidates": [],
            "timeline": [
                {
                    "pts_ns": 1000,
                    "gold": 25,
                    "level": 6,
                    "shop": [
                        "kaisa",
                        "ksante",
                        "mundo",
                        "nunu",
                        "baron",
                    ],
                    "board": [
                        {"champion": "akali kda"},
                        {"champion": "true damage akali"},
                        {"champion": "mf"},
                        {"champion": "tf"},
                        {"champion": "lee"},
                        {"champion": "renata"},
                    ],
                }
            ],
            "events": [
                {"pts_ns": 1000, "kind": "buy", "champion": "K'Sante"},
                {"pts_ns": 1100, "kind": "buy", "champion": "Akali (K/DA)"},
            ],
        }
        canonical, report = canonicalize_vod_output.canonicalize_document(raw, require_complete=True)
        self.assertTrue(report["valid"], report)
        self.assertEqual(report["unknown_champions"], [])
        self.assertEqual(report["ambiguous_champions"], [])
        self.assertEqual(
            canonical["timeline"][0]["shop"],
            ["kai'sa", "k'sante", "dr-mundo", "nunu-willump", "baron-nashor"],
        )
        self.assertEqual(
            [u["champion"] for u in canonical["timeline"][0]["board"]],
            ["akali-kda", "akali-true-damage", "miss-fortune", "twisted-fate", "lee-sin", "renata-glasc"],
        )
        self.assertEqual([e["champion"] for e in canonical["events"]], ["k'sante", "akali-kda"])

    def test_bare_akali_fails_closed_as_ambiguous(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = pathlib.Path(tmp) / "raw.json"
            out = pathlib.Path(tmp) / "canonical.json"
            src.write_text(
                json.dumps(
                    {
                        "coverage": {},
                        "boundary_candidates": [],
                        "timeline": [],
                        "events": [{"pts_ns": 1000, "kind": "buy", "champion": "Akali"}],
                    }
                ),
                encoding="utf-8",
            )
            result = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "canonicalize_vod_output.py"),
                    str(src),
                    "--out",
                    str(out),
                    "--require-complete",
                    "--strict",
                ],
                capture_output=True,
                text=True,
            )
        self.assertEqual(result.returncode, 1, result.stderr)
        audit = json.loads(result.stdout)
        self.assertFalse(audit["valid"])
        self.assertEqual(audit["ambiguous_champions"], ["Akali"])
        self.assertEqual(audit["unknown_champions"], ["Akali"])

    def test_lexicon_has_no_unintended_alias_collisions(self) -> None:
        lex = json.loads((SKILL_ROOT / "references" / "set19-lexicon.json").read_text(encoding="utf-8"))
        self.assertEqual(len(lex["champions"]), 94)
        self.assertIn("akali", lex.get("ambiguous_aliases", {}))
        self.assertEqual(lex["economy_rules"]["shop_slots"], 5)
        self.assertEqual(lex["economy_rules"]["tier_prices"], [1, 2, 3, 4, 5, 7])
        self.assertIn("locked", lex["enums"]["shop_slot_state"])
        self.assertIn("win", lex["enums"]["streak_kind"])
        ambig = canonicalize_vod_output._ambiguous_keys(lex)
        seen: dict[str, str] = {}
        for champ in lex["champions"]:
            cid = champ["id"]
            for raw in [cid, champ.get("name"), champ.get("riotId"), *champ.get("aliases", [])]:
                if not raw:
                    continue
                low = str(raw).strip().casefold()
                compact = "".join(ch for ch in low if ch.isalnum())
                for key in (low, compact):
                    if not key or key in ambig:
                        continue
                    if key in seen:
                        self.assertEqual(seen[key], cid, f"Alias collision on {key!r}: {seen[key]} vs {cid}")
                    seen[key] = cid

    def test_pack_skill_bundle_uses_version_json_by_default(self) -> None:
        if str(SCRIPTS_DIR) not in sys.path:
            sys.path.insert(0, str(SCRIPTS_DIR))
        import pack_skill_bundle  # type: ignore

        with tempfile.TemporaryDirectory() as tmp:
            fake_root = pathlib.Path(tmp) / "skill"
            fake_root.mkdir()
            (fake_root / "SKILL.md").write_text("# skill\n", encoding="utf-8")
            (fake_root / "version.json").write_text('{"version": "0.3.9"}', encoding="utf-8")
            out_path, names = pack_skill_bundle.pack_skill_bundle(fake_root)
            self.assertEqual(out_path.name, "tft-vod-vision-0.3.9.zip")
            self.assertEqual(sorted(names), ["SKILL.md", "version.json"])

            (fake_root / "version.json").write_text('{"version": ""}', encoding="utf-8")
            with self.assertRaises(ValueError):
                pack_skill_bundle.read_bundle_version(fake_root)

    def test_event_kind_conflict_with_event_type_is_rejected(self) -> None:
        raw = {
            "coverage": {},
            "boundary_candidates": [],
            "timeline": [],
            "events": [{"pts_ns": 1000, "event_kind": "buy", "event_type": "sell"}],
        }
        _, report = canonicalize_vod_output.canonicalize_document(raw, require_complete=True)
        self.assertFalse(report["valid"])
        self.assertTrue(any("conflicting" in err for err in report["invariant_errors"]))


if __name__ == "__main__":
    unittest.main()
