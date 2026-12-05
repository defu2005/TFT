"""Tests for standardized tft-vod-vision 0.3.0 skill."""

from __future__ import annotations

import json
import pathlib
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
        self.assertEqual(ver["version"], "0.3.0")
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

    def test_pack_skill_bundle_deterministic_zip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_zip = pathlib.Path(tmp) / "bundle.zip"
            _, members = pack_skill_bundle.pack_skill_bundle(SKILL_ROOT, out_zip)
            self.assertIn("SKILL.md", members)
            self.assertIn("references/set19-lexicon.json", members)
            self.assertIn("scripts/canonicalize_vod_output.py", members)
            with zipfile.ZipFile(out_zip, "r") as zf:
                names = set(zf.namelist())
                self.assertIn("SKILL.md", names)
                self.assertFalse(any("__pycache__" in n or n.endswith(".pyc") for n in names))


if __name__ == "__main__":
    unittest.main()
