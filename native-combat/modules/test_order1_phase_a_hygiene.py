"""Static contract & hygiene checks for isolated Order-1 (a06..a10) Phase A modules."""

from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import sys
import unittest

MODULES_ROOT = Path(__file__).resolve().parent
NATIVE_ROOT = MODULES_ROOT.parent
REPO_ROOT = NATIVE_ROOT.parent
ORDER1_MODULES = ("a06", "a07", "a08", "a09", "a10")

FORBIDDEN_PATTERNS = {
    "float_or_double": re.compile(r"\b(?:float|double)\b"),
    "cmath_header": re.compile(r"<\s*(?:cmath|math\.h)\s*>"),
    "non_det_rng": re.compile(r"\b(?:std::rand|srand|random_device|mt19937|mt19937_64)\b"),
    "chrono_clock": re.compile(r"\bchrono\b"),
    "unordered_container": re.compile(r"\bunordered_(?:map|set|multimap|multiset)\b"),
}


class Order1PhaseAHygieneTests(unittest.TestCase):
    def test_root_cmake_and_contracts_remain_frozen(self) -> None:
        receipt_path = REPO_ROOT / "manifests" / "evidence" / "gate-g1-receipt.v1.json"
        self.assertTrue(receipt_path.is_file(), f"Missing Gate G1 PASS receipt: {receipt_path}")
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        self.assertEqual(receipt.get("decision"), "PASS")
        self.assertEqual(receipt.get("evidence_kind"), "real")
        self.assertEqual(receipt.get("split"), "holdout-sealed")
        self.assertIs(receipt.get("order1_a06_a10_unwired"), False)
        self.assertGreaterEqual(receipt.get("sample_count", 0), 50)
        self.assertEqual(receipt.get("unknown_coercion"), 0)

        cmake_text = (NATIVE_ROOT / "CMakeLists.txt").read_text(encoding="utf-8")
        self.assertIn('option(TFT_ENABLE_ORDER1 "Wire Order-1 modules (A06-A10)" OFF)', cmake_text)
        self.assertIn("if(TFT_ENABLE_ORDER1)", cmake_text)
        self.assertIn("set(TFT_ORDER1_MODULES a06 a07 a08 a09 a10)", cmake_text)
        self.assertIn("target_link_libraries(combat PRIVATE native_core ${TFT_REGISTERED_MODULE_LIBS})", cmake_text)
        # Preserve acyclic DAG: native_core must never depend on Order-1 libraries.
        self.assertNotIn("target_link_libraries(native_core", cmake_text)

        proc = subprocess.run(
            [sys.executable, str(NATIVE_ROOT / "integration" / "contract_hash.py"), "--verify"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_isolated_modules_exist_and_follow_invariants(self) -> None:
        for mod in ORDER1_MODULES:
            mod_dir = MODULES_ROOT / mod
            cmake = mod_dir / "CMakeLists.txt"
            self.assertTrue(cmake.is_file(), f"Missing {cmake}")
            cmake_body = cmake.read_text(encoding="utf-8")
            self.assertIn(f"tft_mod_{mod}", cmake_body)
            self.assertIn("cxx_std_20", cmake_body)

            cpp_files = sorted(
                list((mod_dir / "include").glob("*.hpp"))
                + list((mod_dir / "src").glob("*.cpp"))
                + list((mod_dir / "tests").glob("*.cpp"))
            )
            self.assertGreaterEqual(len(cpp_files), 3, f"Expected include/src/tests in {mod}")

            joined = "\n".join(p.read_text(encoding="utf-8") for p in cpp_files)
            self.assertIn(f"namespace tft::combat::{mod}", joined)
            for label, pat in FORBIDDEN_PATTERNS.items():
                self.assertIsNone(pat.search(joined), f"{mod} triggered forbidden pattern {label}")

            # Ensure no direct cross-module private header includes across a06..a10.
            for other in ORDER1_MODULES:
                if other != mod:
                    self.assertNotRegex(joined, rf'#include\s*["<].*\b{other}[_/]')


if __name__ == "__main__":
    unittest.main()
