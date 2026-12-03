import csv
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from compare import compare
from video_frames import extract

BIN = Path(os.environ.get("TFT_COMBAT_BIN", ROOT / "build/combat")).resolve()
FIX = ROOT / "fixtures"
DUEL = FIX / "synthetic-duel.tsv"
EVIDENCE = FIX / "synthetic-duel.evidence.json"

class EngineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.work = Path(self.tmp.name)
        with DUEL.open() as f:
            self.units = list(csv.DictReader(f, delimiter="\t"))

    def scenario(self):
        p = self.work / "scenario.tsv"
        with p.open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(self.units[0]), delimiter="\t")
            writer.writeheader(); writer.writerows(self.units)
        return p

    def run_engine(self, p=None, seed=1, max_ms=30000):
        r = subprocess.run([str(BIN), str(p or self.scenario()), str(seed), str(max_ms)], text=True, capture_output=True, check=True)
        return list(csv.DictReader(io.StringIO(r.stdout), delimiter="\t")), json.loads(r.stderr), r.stdout

    def hits(self, rows, actor=1, kind="attack_hit"):
        return [x for x in rows if x["kind"] == kind and int(x["actor"]) == actor]

    def test_armor_shield_overkill(self):
        rows, summary, _ = self.run_engine(DUEL)
        a, b = self.hits(rows)
        self.assertEqual([a[k] for k in ("damage_mhp", "shield_mhp", "hp_before_mhp", "hp_after_mhp")], ["50000", "20000", "70000", "40000"])
        self.assertEqual(b["hp_after_mhp"], "0")
        self.assertEqual(summary["team0"], 1)
        self.assertEqual(summary["last_end_ms"], 1200)

    def test_negative_armor(self):
        self.units[1].update(armor="-100", shield_m="0", hp_m="200000")
        self.assertEqual(self.hits(self.run_engine()[0])[0]["damage_mhp"], "150000")

    def test_certain_crit(self):
        self.units[0]["crit_bp"] = "10000"
        a = self.hits(self.run_engine()[0])[0]
        self.assertEqual((a["critical"], a["raw_mhp"]), ("1", "140000"))

    def test_mana_cast_magic(self):
        self.units[0].update(mana_cap_m="20000", mana_attack_m="20000", spell_m="90000", spell_delay_ms="100")
        self.units[1].update(hp_m="1000000", mr="50")
        rows, _, _ = self.run_engine()
        a = self.hits(rows, kind="spell_hit")[0]
        self.assertEqual((a["ms"], a["damage_mhp"]), ("1100", "60000"))

    def test_move_adjacent(self):
        self.units[1].update(col="3", row="3")
        rows, _, _ = self.run_engine()
        self.assertTrue(any(r["kind"] == "move" for r in rows))
        self.assertTrue(self.hits(rows))

    def test_seed_reproducible(self):
        a = self.run_engine(FIX / "synthetic-7v7.tsv", seed=42)
        b = self.run_engine(FIX / "synthetic-7v7.tsv", seed=42)
        self.assertEqual(a[2], b[2]); self.assertEqual(a[1]["digest"], b[1]["digest"])

    def test_timeout(self):
        _, summary, _ = self.run_engine(DUEL, max_ms=100)
        self.assertEqual((summary["draws"], summary["last_end_ms"]), (1, 100))

    def test_duplicate_cell_rejected(self):
        self.units[1].update(col="0", row="0")
        r = subprocess.run([str(BIN), str(self.scenario())], capture_output=True)
        self.assertNotEqual(r.returncode, 0)

    def evidence(self):
        trace = self.work / "trace.tsv"
        trace.write_text(self.run_engine(DUEL)[2])
        return trace, json.loads(EVIDENCE.read_text())

    def check(self, trace, doc):
        p = self.work / "label.json"; p.write_text(json.dumps(doc))
        return compare(trace, p, DUEL, allow_synthetic=True)

    def test_evidence_exact(self):
        trace, doc = self.evidence(); r = self.check(trace, doc)
        self.assertEqual((r["status"], r["numeric_fields_compared"]), ("match_within_declared_scope", 10))

    def test_evidence_wrong_damage_fails(self):
        trace, doc = self.evidence(); doc["events"][0]["fields"]["damage_mhp"] = 50001
        self.assertEqual(self.check(trace, doc)["status"], "fail")

    def test_evidence_extra_hit_fails(self):
        trace, doc = self.evidence(); doc["events"].pop()
        self.assertEqual(self.check(trace, doc)["status"], "fail")

    def test_synthetic_requires_opt_in(self):
        trace, _ = self.evidence()
        with self.assertRaises(ValueError):
            compare(trace, EVIDENCE, DUEL)

    def test_scenario_hash_mismatch(self):
        trace, doc = self.evidence(); doc["scenario_sha256"] = "0" * 64
        with self.assertRaises(ValueError):
            self.check(trace, doc)

    def test_real_gate_requires_video(self):
        trace, doc = self.evidence(); doc["source"] = dict(kind="video", set="test", patch="test", url="test", rights="test", annotator="test", sha256="0"*64)
        with self.assertRaises(ValueError):
            self.check(trace, doc)

    def test_video_pts_pipeline_synthetic(self):
        video = self.work / "test.mkv"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=64x48:rate=5:duration=1", "-c:v", "ffv1", str(video)], check=True)
        out = self.work / "frames"
        self.assertEqual(extract(video, out), 5)
        doc = json.loads((out / "manifest.json").read_text())
        self.assertEqual(doc["video_sha256"], hashlib.sha256(video.read_bytes()).hexdigest())
        self.assertEqual([float(x["relative_ms"]) for x in doc["frames"]], [0, 200, 400, 600, 800])

class CoreContractTests(unittest.TestCase):
    def run_contract(self, name):
        binary = BIN.with_name("contract_tests" + BIN.suffix)
        self.assertTrue(binary.is_file(), "native library/contract test executable absent")
        result = subprocess.run([str(binary), name, str(FIX)], text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_v01_duel(self):
        self.run_contract("test_v01_duel")

    def test_v01_seed(self):
        self.run_contract("test_v01_seed")

    def test_contract_invalid_version(self):
        self.run_contract("test_contract_invalid_version")

    def test_damage_balance(self):
        self.run_contract("test_damage_balance")

    def test_combat_input(self):
        self.run_contract("test_combat_input")

    def test_outcome(self):
        self.run_contract("test_outcome")

    def test_observation(self):
        self.run_contract("test_observation")

    def test_trace_event(self):
        self.run_contract("test_trace_event")

    def test_lobby(self):
        self.run_contract("test_lobby")

    def test_registry(self):
        self.run_contract("test_registry")

    def test_invalid_limit(self):
        self.run_contract("test_invalid_limit")

if __name__ == "__main__":
    unittest.main()
