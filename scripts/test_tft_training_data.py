from copy import deepcopy
from hashlib import sha256
from collections import Counter
import json
from pathlib import Path
import tempfile
import unittest

from tft_training_data import DEFAULT_INPUTS, build_dataset, export_dataset, run_replay

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "src/data/fixtures/vod-input-v1.example.json"


class TrainingDataTests(unittest.TestCase):
    def test_locked_vod_groups_and_labels(self):
        records, manifest = build_dataset(DEFAULT_INPUTS)
        self.assertEqual([len(records[name]) for name in ("train", "validation", "test")], [5, 3, 8])
        self.assertTrue(all(row["label"]["status"] == "inferred" for row in records["validation"]))
        self.assertEqual({row["label"]["action"] for row in records["train"]}, {"buy", "buy_xp", "reroll"})
        self.assertEqual({row["provenance"]["vod_id"] for row in records["train"]}, {"twitch/2946880569"})
        self.assertEqual(len({row["provenance"]["match_id"] for row in records["train"]}), 2)
        self.assertEqual(manifest["splits"]["test"]["vod_ids"], ["twitch/2947013412", "twitch/2947165302"])
        self.assertEqual(Counter(row["label"]["action"] for row in records["test"]),
                         {"buy": 1, "buy_xp": 6, "reroll": 1})
        self.assertTrue(all(row["label"]["status"] == "observed" for row in records["test"]))
        reroll = next(row for row in records["test"] if row["label"]["action"] == "reroll")
        provenance = reroll["provenance"]
        self.assertEqual(provenance["before_at"], {"frame": 492, "pts": 72211410})
        self.assertEqual(provenance["patch"]["status"], "observed")
        self.assertEqual(provenance["patch"]["value"], "19.1")
        cases = {"twitch/2947013412": "setsuko-xp", "twitch/2947165302": "k3soju-shop"}
        for row in records["test"]:
            source = row["provenance"]
            path = EXAMPLE.parent / f"set19-holdout-{cases[source['vod_id']]}" / "patch-build.json"
            proof = json.loads(path.read_text())
            expected = {entry["id"]: entry["sha256"] for entry in proof["evidence"]}
            refs = {entry["id"]: entry["sha256"] for entry in source["evidence"] if entry["id"] in expected}
            self.assertEqual(refs, expected)
            self.assertEqual(set(source["patch"]["evidence_ids"]), set(expected))
            self.assertEqual(source["set"]["status"], "observed")
            self.assertEqual(source["patch"]["status"], "observed")
        self.assertEqual(provenance["feature_evidence"]["self.shop.0.value.identity"],
                         ["frame-0492", "set19-catalog"])
        self.assertEqual(provenance["feature_evidence"]["self.bench"], ["frame-0492"])
        bench = reroll["features"]["self"]["bench"]["value"]
        self.assertEqual(bench["enumeration"], "complete")
        self.assertEqual([unit["position"]["value"]["slot"] for unit in bench["units"]], [0])
        self.assertGreater(manifest["skipped"]["missing_before_snapshot"], 0)
        self.assertTrue(all(row["provenance"]["data_kind"] == "synthetic" for row in records["synthetic"]))

    def test_feature_evidence_cannot_look_past_decision(self):
        source = json.loads(EXAMPLE.read_text())
        base = source["snapshots"][0]
        base["self"]["gold"]["evidence_ids"].append("frame-61")
        base["self"]["shop"][0]["value"]["price"]["evidence_ids"] = ["frame-61"]
        result = deepcopy(base)
        result["id"] = "after"
        result["at"] = source["events"][0]["timing"]["at"]
        result["self"]["gold"]["value"] = 30
        source["snapshots"].append(result)
        source["events"][0]["after_snapshot_id"] = "after"
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "input.json"
            path.write_text(json.dumps(source))
            records, _ = build_dataset([path])
        row = records["synthetic"][0]
        self.assertEqual(row["features"]["self"]["gold"], {"status": "untested", "value": None})
        self.assertEqual(row["features"]["self"]["shop"][0]["value"]["price"], {"status": "untested", "value": None})
        self.assertEqual(row["features"]["self"]["shop"][2], {"status": "observed", "value": {"kind": "empty"}})
        self.assertEqual(row["features"]["self"]["shop"][4], {"status": "obscured", "value": None})
        self.assertEqual(row["label"]["after"]["self"]["gold"]["value"], 30)
        self.assertEqual(row["label"]["details"]["gold_after"]["value"], 30)
        self.assertNotIn("self.gold", row["provenance"]["feature_evidence"])

    def test_same_match_across_vods_stays_in_one_split(self):
        source = json.loads(EXAMPLE.read_text())
        source["data_kind"] = "vod"
        other = deepcopy(source)
        other["source"]["vod_id"] = "second-vod"
        other["source"]["media_sha256"] = "b" * 64
        with tempfile.TemporaryDirectory() as temporary:
            first, second = [Path(temporary) / filename for filename in ("first", "second")]
            first.write_text(json.dumps(source))
            second.write_text(json.dumps(other))
            records, _ = build_dataset([first, second])
        populated = [items for items in records.values() if items]
        self.assertEqual(len(populated), 1)
        self.assertEqual(len(populated[0]), 2)
        self.assertEqual(len({row["provenance"]["group_id"] for row in populated[0]}), 1)

    def test_replay_is_reproducible_and_checks_input_integrity(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            dataset, second_dataset = root / "data", root / "data-2"
            export_dataset(dataset, DEFAULT_INPUTS)
            export_dataset(second_dataset, reversed(DEFAULT_INPUTS))
            self.assertEqual((dataset / "manifest.json").read_bytes(), (second_dataset / "manifest.json").read_bytes())
            first, second = root / "first", root / "second"
            run_replay(dataset, first, seed=19)
            run_replay(second_dataset, second, seed=19)
            for name in ("job.json", "replay.jsonl"):
                self.assertEqual((first / name).read_bytes(), (second / name).read_bytes())
            job = json.loads((first / "job.json").read_text())
            self.assertEqual(job["status"], "completed")
            self.assertGreaterEqual(job["summary"]["real_clips"], 3)
            self.assertTrue(all(job["summary"]["synthetic_checks"][key] > 0 for key in (
                "roll", "xp", "bench_full", "late_observation"
            )))
            synthetic = {row["event_id"]: row for row in map(json.loads, (first / "replay.jsonl").read_text().splitlines()) if row["data_kind"] == "synthetic"}
            self.assertEqual(synthetic["synthetic-reroll"]["gold_transaction"], {
                "price": 0, "before": 30, "after": 30, "expected_after": 30, "status": "matched",
            })
            self.assertEqual(synthetic["synthetic-buy_xp"]["xp_delta_same_level"], 4)
            (dataset / "test.jsonl").write_text("")
            with self.assertRaisesRegex(ValueError, "checksum"):
                run_replay(dataset, root / "tampered", seed=19)
            failed = json.loads((root / "tampered" / "job.json").read_text())
            self.assertEqual(failed["status"], "failed")

    def test_replay_rejects_a_known_feature_with_no_causal_witness(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            dataset = root / "data"
            export_dataset(dataset, [EXAMPLE])
            manifest_path = dataset / "manifest.json"
            rows_path = dataset / "synthetic.jsonl"
            manifest = json.loads(manifest_path.read_bytes())
            row = json.loads(rows_path.read_bytes())
            del row["provenance"]["feature_evidence"]["self.gold"]
            rows_bytes = (json.dumps(row) + "\n").encode()
            rows_path.write_bytes(rows_bytes)
            manifest["splits"]["synthetic"]["sha256"] = sha256(rows_bytes).hexdigest()
            manifest_path.write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError, "missing frame evidence for self.gold"):
                run_replay(dataset, root / "out")

    def test_unsound_pre_action_order_never_emits_model_features(self):
        source = json.loads(EXAMPLE.read_text())
        source["snapshots"][0]["at"] = source["events"][0]["timing"]["at"]
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "input.json"
            path.write_text(json.dumps(source))
            records, manifest = build_dataset([path])
        self.assertEqual(records["synthetic"], [])
        self.assertEqual(manifest["skipped"], {"noncausal_before_snapshot": 1})


if __name__ == "__main__":
    unittest.main()
