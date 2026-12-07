"""Standard-library regression tests for the swarm factory tools."""
from __future__ import annotations

import gzip
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
import unittest.mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import shard_planner as planner
import cloud_dispatcher as dispatcher
import gatekeeper
import web_gateway_client as gateway


def receipt(batch: str, job: str, kind: str, payload: dict) -> dict:
    return {"schema": "tft.swarm.receipt.v1", "batch_id": batch, "job_id": job,
            "evidence_kind": kind, "payload": payload}


class PlannerTests(unittest.TestCase):
    def test_default_large_plans_are_collision_free(self):
        cases = [("sim-economy", 1000, 1000), ("vision-augment", 500, 500), ("vod-label-pack", 100, 200)]
        with tempfile.TemporaryDirectory() as temp:
            for mode, shards, expected in cases:
                with self.subTest(mode=mode):
                    result = planner.plan(mode, f"batch-{mode}", shards)
                    jobs = result["manifest"]["jobs"]
                    self.assertEqual(expected, len(jobs))
                    self.assertEqual(expected, len({j["job_id"] for j in jobs}))
                    self.assertEqual(expected, len({j["shard_id"] for j in jobs}))
                    self.assertEqual(expected, len({j["output_relpath"] for j in jobs}))
                    self.assertTrue(all(j["output_relpath"].startswith(f"swarm-inbox/batch-{mode}/") for j in jobs))
                    if mode == "vod-label-pack":
                        self.assertEqual({1, 2}, {j["pass_index"] for j in jobs})
                        self.assertTrue(all(j["pack"]["placeholder"] is True for j in jobs))
                        self.assertEqual("synthetic", result["manifest"]["evidence_kind"])
                        planner.write_plan(result, Path(temp) / mode)
                        self.assertTrue((Path(temp) / mode / "chatgpt_web_prompts.jsonl").exists())
                    else:
                        self.assertTrue(all(j["evidence_kind"] == "synthetic" for j in jobs))
                        self.assertIn("Shard inputs:", result["prompts"][0]["prompt"])

    def test_holdout_rejected_in_batch_source_metadata_and_output_path(self):
        with self.assertRaises(ValueError): planner.plan("sim-economy", "holdout-sealed")
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp) / "manifest.json"
            p.write_text(json.dumps({"packs": [{"pack_id": "ok", "evidence": "holdout-sealed"}]}))
            with self.assertRaises(ValueError): planner.plan("vod-label-pack", "safe", 1, p)
            with self.assertRaises(ValueError): planner.write_plan(planner.plan("sim-economy", "safe", 1), Path(temp) / "holdout-sealed-out")

    def test_case_insensitive_collision_rejected_and_source_vod_is_real(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp) / "packs.json"
            p.write_text(json.dumps({"packs": [{"pack_id": "MatchA"}, {"pack_id": "matcha"}]}))
            with self.assertRaises(ValueError):
                planner.plan("vod-label-pack", "b1", 2, p)
            p2 = Path(temp) / "packs_ok.json"
            p2.write_text(json.dumps({"packs": [{"pack_id": "MatchA", "vod_id": "v1"}]}))
            real_plan = planner.plan("vod-label-pack", "b1", 1, p2)
            self.assertEqual("real", real_plan["manifest"]["evidence_kind"])
            self.assertIn("pack_id='MatchA'", real_plan["prompts"][0]["prompt"])


class GatekeeperTests(unittest.TestCase):
    def _write_manifest(self, path: Path, mode: str, kind: str, jobs: list[dict], batch="b1"):
        path.write_text(json.dumps({"schema": "tft.swarm.batch.v1", "batch_id": batch,
                                    "mode": mode, "evidence_kind": kind, "jobs": jobs}))

    def test_evidence_mismatch_and_unknown_to_zero_are_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); inbox = root / "inbox"; inbox.mkdir()
            jobs = [{"job_id": "s0", "shard_index": 0}]
            manifest = root / "manifest.json"; self._write_manifest(manifest, "sim-economy", "synthetic", jobs)
            (inbox / "wrong.json").write_text(json.dumps(receipt("b1", "s0", "real", {"gold": 2})))
            result = gatekeeper.gate(manifest, inbox, root / "out")
            self.assertEqual(0, result["accepted_count"])
            self.assertIn("evidence_kind mismatch", result["rejected_reasons"][0]["reason"])
            (inbox / "wrong.json").write_text(json.dumps(receipt("b1", "s0", "synthetic", {"hudDetected": False, "gold": 0})))
            result = gatekeeper.gate(manifest, inbox, root / "out")
            self.assertEqual(0, result["accepted_count"])
            self.assertIn("non-null while HUD is not detected", result["rejected_reasons"][0]["reason"])

    def test_holdout_sealed_anywhere_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); manifest = root / "manifest.json"
            self._write_manifest(manifest, "sim-economy", "synthetic", [])
            inbox = root / "inbox"; inbox.mkdir()
            (inbox / "x.json").write_text(json.dumps(receipt("b1", "x", "synthetic", {"split": "holdout-sealed"})))
            with self.assertRaises(ValueError): gatekeeper.gate(manifest, inbox, root / "out")
            with self.assertRaises(ValueError): gatekeeper.gate(manifest, inbox, root / "holdout-sealed")

    def test_blind_pass_consensus_tiebreak_bundle_hash_and_bounded_summary(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); inbox = root / "inbox"; inbox.mkdir()
            jobs = [{"job_id": "pack_0001_p1", "shard_index": 0, "pass_index": 1},
                    {"job_id": "pack_0001_p2", "shard_index": 0, "pass_index": 2}]
            manifest = root / "manifest.json"; self._write_manifest(manifest, "vod-label-pack", "real", jobs)
            for job, labels in ((jobs[0], [
                    {"frame_id": "f1", "hud_visible": True, "gold": 3, "level": 4},
                    {"frame_id": "f2", "hud_visible": True, "gold": 5, "level": 4}]),
                    (jobs[1], [
                    {"frame_id": "f1", "hud_visible": True, "gold": 3, "level": 4},
                    {"frame_id": "f2", "hud_visible": True, "gold": 6, "level": 4}])):
                (inbox / f"{job['job_id']}.json").write_text(json.dumps(receipt("b1", job["job_id"], "real", {"frames": labels})))
            out = root / "out"; result = gatekeeper.gate(manifest, inbox, out)
            self.assertEqual(1, result["accepted_count"])
            self.assertEqual(1, result["disagreed_frame_count"])
            queue = json.loads((out / "tiebreak_queue.json").read_text())
            self.assertEqual("f2", queue[0]["frame_id"])
            bundle = (out / "accepted_bundle.jsonl.gz").read_bytes()
            self.assertEqual(result["bundle_sha256"], hashlib.sha256(bundle).hexdigest())
            self.assertEqual(1, len(gzip.decompress(bundle).splitlines()))
            summary = (out / "summary_receipt.json").read_bytes()
            self.assertLessEqual(len(summary), 32 * 1024)


class DispatcherTests(unittest.TestCase):
    def setUp(self):
        self.jobs = [{"job_id": f"j{i}", "output_relpath": f"swarm-inbox/b/j{i}.json"} for i in range(10)]
        self.manifest = {"schema": "tft.swarm.batch.v1", "batch_id": "b", "mode": "sim-economy",
                         "evidence_kind": "synthetic", "jobs": self.jobs,
                         "prompts": [{"job_id": j["job_id"], "prompt": "do job"} for j in self.jobs]}
        self.state = {"seats": {s: {"env_id": f"env-{s}"} for s in dispatcher.SEATS}}
        self.root = Path("C:/seat-root")

    def test_seven_seat_spread_and_codex_home(self):
        calls = []
        def runner(args, env=None):
            calls.append((args, env)); return SimpleNamespace(returncode=0, stdout=json.dumps({"task_id": f"t{len(calls)}"}), stderr="")
        with tempfile.TemporaryDirectory() as temp:
            ledger = dispatcher.dispatch(self.manifest, {"jobs": {}}, Path(temp) / "ledger.json", self.state,
                                         self.root, None, wave_size=10, runner=runner)
        seats = [ledger["jobs"][f"j{i}"]["seat"] for i in range(7)]
        self.assertEqual(list(dispatcher.SEATS), seats)
        self.assertEqual("gpt-6-luna", ledger["jobs"]["j0"]["model"])
        self.assertEqual(str(self.root / "B1"), calls[0][1]["CODEX_HOME"])

    def test_quota_cooldown_rotation_idempotency_inbox_and_dry_run(self):
        calls = []
        def quota_runner(args, env=None):
            calls.append(args)
            if len(calls) == 1: return (1, "", "429 quota exceeded")
            return (0, '{"task_id":"ok"}', "")
        with tempfile.TemporaryDirectory() as temp:
            ledger_path = Path(temp) / "ledger.json"
            ledger = dispatcher.dispatch(self.manifest, {"jobs": {}}, ledger_path, self.state, self.root,
                                         None, wave_size=10, runner=quota_runner, now_fn=lambda: 10.0)
            self.assertEqual("quota-cooldown", ledger["jobs"]["j0"]["status"])
            self.assertEqual("B2", ledger["jobs"]["j1"]["seat"])
            before = len(calls)
            already = {**self.manifest, "jobs": [self.jobs[1]]}
            ledger["jobs"]["j1"]["status"] = "dispatched"
            inbox = Path(temp) / "inbox"; inbox.mkdir(); (inbox / "j2.json").write_text(json.dumps({"batch_id": "b"}))
            ledger = dispatcher.dispatch(already, ledger, ledger_path, self.state, self.root, inbox,
                                         runner=quota_runner)
            self.assertEqual(before, len(calls))
            inbox_only = {**self.manifest, "jobs": [self.jobs[2]]}
            empty = dispatcher.dispatch(inbox_only, {"jobs": {}}, ledger_path, self.state, self.root,
                                        inbox, runner=quota_runner)
            self.assertNotIn("j2", empty["jobs"])
            self.assertEqual(before, len(calls))
            dry_manifest = {**self.manifest, "jobs": [self.jobs[-1]], "prompts": []}
            dry = dispatcher.dispatch(dry_manifest, {"jobs": {}}, ledger_path, self.state, self.root,
                                       None, dry_run=True, runner=lambda *_a, **_k: self.fail("dry run invoked runner"))
            self.assertEqual("dry-run", dry["jobs"]["j9"]["status"])

    def test_probe_envs_and_astra_pro_rejection(self):
        calls = []
        def runner(args, env=None):
            calls.append((args, env)); return (0, "[]", "")
        summary = dispatcher.probe_envs(self.state, self.root, runner)
        self.assertEqual(7, len(summary["seats"]))
        self.assertTrue(all(s["status"] == "CONFIGURED" for s in summary["seats"]))
        self.assertTrue(all(s["env_verified"] is False for s in summary["seats"]))
        self.assertEqual(7, len(calls))
        for model in ("gpt-astra", "gpt-6-pro"):
            with self.subTest(model=model), self.assertRaises(ValueError):
                dispatcher.validate_model(model)

    def test_collect_parses_unified_diff_to_inbox(self):
        job = self.jobs[0]
        manifest = {**self.manifest, "jobs": [job]}
        ledger = {"jobs": {job["job_id"]: {"status": "dispatched", "task_id": "task1", "seat": "B1", "codex_home": str(self.root / "B1")}}}
        receipt_obj = receipt("b", job["job_id"], "synthetic", {"gold": None})
        diff = "diff --git a/x b/" + job["output_relpath"] + "\n--- a/x\n+++ b/" + job["output_relpath"] + "\n@@ -0,0 +1 @@\n+" + json.dumps(receipt_obj)
        envs = []
        def runner(args, env=None):
            envs.append(env)
            return (0, "running" if args[2] == "status" else diff, "")
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); ledger_path = root / "ledger.json"; inbox = root / "inbox"
            dispatcher.collect(manifest, ledger, ledger_path, inbox, runner)
            self.assertEqual("collected", ledger["jobs"][job["job_id"]]["status"])
            self.assertEqual(str(self.root / "B1"), envs[0]["CODEX_HOME"])
            self.assertEqual(receipt_obj, json.loads((inbox / "b" / f"{job['job_id']}.json").read_text()))

    def test_dispatch_rejects_unsafe_output_paths(self):
        bad = {**self.manifest, "jobs": [{"job_id": "../escape", "output_relpath": "../escape.json"}]}
        with tempfile.TemporaryDirectory() as temp, self.assertRaises(ValueError):
            dispatcher.dispatch(bad, {"jobs": {}}, Path(temp) / "ledger.json", self.state,
                                self.root, None, dry_run=True)

    def test_code_zero_task_id_with_429_not_misclassified_and_dry_run_non_mutating(self):
        jobs = [self.jobs[0], self.jobs[1], self.jobs[2]]
        manifest = {**self.manifest, "jobs": jobs}
        with tempfile.TemporaryDirectory() as temp:
            ledger_path = Path(temp) / "ledger.json"
            dry = dispatcher.dispatch(manifest, {"jobs": {}}, ledger_path, self.state, self.root, None, dry_run=True)
            self.assertFalse(ledger_path.exists())
            self.assertEqual(["B1", "B2", "B3"], [dry["jobs"][j["job_id"]]["seat"] for j in jobs])
            live = dispatcher.dispatch(
                manifest,
                {"jobs": {}},
                ledger_path,
                self.state,
                self.root,
                None,
                runner=lambda _a, env=None: (0, '{"task_id":"task_42901"}', ""),
            )
            self.assertEqual("dispatched", live["jobs"]["j0"]["status"])
            self.assertEqual("task_42901", live["jobs"]["j0"]["task_id"])

    def test_collect_rejects_path_traversal_and_non_object_receipt(self):
        bad_manifest = {**self.manifest, "batch_id": "../evil", "jobs": []}
        with tempfile.TemporaryDirectory() as temp, self.assertRaises(ValueError):
            dispatcher.collect(bad_manifest, {"jobs": {}}, Path(temp) / "ledger.json", Path(temp) / "inbox", lambda *_a: (0, "", ""))
        job = self.jobs[0]
        manifest = {**self.manifest, "jobs": [job]}
        ledger = {"jobs": {job["job_id"]: {"status": "dispatched", "task_id": "t1"}}}
        diff = "diff --git a/x b/" + job["output_relpath"] + "\n--- a/x\n+++ b/" + job["output_relpath"] + "\n@@ -0,0 +1 @@\n+null"
        with tempfile.TemporaryDirectory() as temp:
            res = dispatcher.collect(manifest, ledger, Path(temp) / "ledger.json", Path(temp) / "inbox", lambda args, env=None: (0, "ok" if args[2] == "status" else diff, ""))
            self.assertIn("object", res["jobs"][job["job_id"]]["collect_error"])
            self.assertEqual("dispatched", res["jobs"][job["job_id"]]["status"])

    def test_gatekeeper_rejects_nan_unknown_hud_zero_and_type_confusion(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); inbox = root / "inbox"; inbox.mkdir()
            jobs = [{"job_id": "p_p1", "shard_index": 0, "pass_index": 1}, {"job_id": "p_p2", "shard_index": 0, "pass_index": 2}]
            manifest = root / "manifest.json"
            manifest.write_text(json.dumps({"schema": "tft.swarm.batch.v1", "batch_id": "b1", "mode": "vod-label-pack", "evidence_kind": "real", "jobs": jobs}))
            (inbox / "nan.json").write_text('{"schema":"tft.swarm.receipt.v1","batch_id":"b1","job_id":"p_p1","evidence_kind":"real","payload":{"frames":[{"frame_id":"f1","hud_visible":true,"gold":NaN,"level":3}]}}')
            out = gatekeeper.gate(manifest, inbox, root / "out")
            self.assertEqual(0, out["accepted_count"])
            self.assertIn("non-finite", out["rejected_reasons"][0]["reason"])
            (inbox / "nan.json").unlink()
            (inbox / "p_p1.json").write_text(json.dumps(receipt("b1", "p_p1", "real", {"frames": [{"frame_id": "f1", "hud_visible": False, "gold": None, "level": None}]})))
            (inbox / "p_p2.json").write_text(json.dumps(receipt("b1", "p_p2", "real", {"frames": [{"frame_id": "f1", "hud_visible": False, "gold": 0, "level": None}]})))
            out2 = gatekeeper.gate(manifest, inbox, root / "out")
            self.assertEqual(0, out2["accepted_count"])
            self.assertIn("non-null", out2["rejected_reasons"][0]["reason"])

    def test_coderabbit_hardening_overflow_mode_duplicate_pass_and_dispatcher_states(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); inbox = root / "inbox"; inbox.mkdir()
            sim_manifest = root / "sim_bad.json"
            sim_manifest.write_text(json.dumps({"schema": "tft.swarm.batch.v1", "batch_id": "b1",
                                                "mode": "sim-economy", "evidence_kind": "real", "jobs": []}))
            with self.assertRaises(ValueError):
                gatekeeper.gate(sim_manifest, inbox, root / "out")

            vod_jobs = [
                {"job_id": "m1_p1_a", "pack_id": "m1", "shard_index": 0, "pass_index": 1},
                {"job_id": "m1_p1_b", "pack_id": "m1", "shard_index": 0, "pass_index": 1},
                {"job_id": "m1_p2", "pack_id": "m1", "shard_index": 0, "pass_index": 2},
            ]
            vod_manifest = root / "vod.json"
            vod_manifest.write_text(json.dumps({"schema": "tft.swarm.batch.v1", "batch_id": "bv",
                                                "mode": "vod-label-pack", "evidence_kind": "real", "jobs": vod_jobs}))
            for jid in ("m1_p1_a", "m1_p2"):
                (inbox / f"{jid}.json").write_text(json.dumps(receipt("bv", jid, "real", {
                    "frames": [{"frame_id": "f1", "hud_visible": True, "gold": 5, "level": 4}]
                })))
            vod_out = gatekeeper.gate(vod_manifest, inbox, root / "out_vod")
            self.assertEqual(0, vod_out["accepted_count"])

            over_manifest = root / "over.json"
            over_manifest.write_text(json.dumps({"schema": "tft.swarm.batch.v1", "batch_id": "bo",
                                                 "mode": "sim-economy", "evidence_kind": "synthetic",
                                                 "jobs": [{"job_id": "s0", "shard_index": 0}]}))
            (inbox / "bo").mkdir(exist_ok=True)
            (inbox / "bo" / "s0.json").write_text('{"schema":"tft.swarm.receipt.v1","batch_id":"bo","job_id":"s0","evidence_kind":"synthetic","payload":{"score":1e999}}')
            over_out = gatekeeper.gate(over_manifest, inbox, root / "out_over")
            self.assertEqual(0, over_out["accepted_count"])
            self.assertIn("non-finite float", over_out["rejected_reasons"][0]["reason"])

            # Dispatcher: batch mismatch rejected, terminal failure -> failed, rejected inbox -> eligible, cross-batch flat inbox -> not skipped
            ledger_path = root / "ledger.json"
            with self.assertRaises(ValueError):
                dispatcher.dispatch(self.manifest, {"batch_id": "other", "jobs": {}}, ledger_path, self.state, self.root, None)
            flat_other = inbox / "j0.json"
            flat_other.write_text(json.dumps({"batch_id": "other-batch"}))
            seen = []
            res = dispatcher.dispatch(
                {**self.manifest, "jobs": [self.jobs[0]]},
                {"batch_id": "b", "jobs": {"j0": {"status": "rejected"}}},
                ledger_path, self.state, self.root, inbox,
                runner=lambda a, env=None: (seen.append(a), (0, '{"task_id":"tok1"}', ""))[1],
            )
            self.assertEqual(1, len(seen))
            self.assertEqual("dispatched", res["jobs"]["j0"]["status"])

            fail_collect = dispatcher.collect(
                {**self.manifest, "jobs": [self.jobs[0]]},
                {"batch_id": "b", "jobs": {"j0": {"status": "dispatched", "task_id": "tok1", "seat": "B1"}}},
                ledger_path, inbox,
                runner=lambda _a, env=None: (0, '{"status":"failed"}', ""),
            )
            self.assertEqual("failed", fail_collect["jobs"]["j0"]["status"])

    def test_conpty_transport_bounds_and_web_gateway_client(self):
        state = {"seats": {**{f"B{i}": {"env_id": f"env-B{i}"} for i in range(1, 6)}, "P1": {"env_id": "auto"}, "P2": {}}}
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); ledger_path = root / "ledger.json"
            with self.assertRaises(ValueError):
                dispatcher.dispatch(self.manifest, {"jobs": {}}, ledger_path, state, self.root, None,
                                    transport="conpty-cloud", launch_timeout_s=61.0)
            with self.assertRaises(ValueError):
                dispatcher.dispatch(self.manifest, {"jobs": {}}, ledger_path, state, self.root, None,
                                    transport="conpty-cloud", concurrency=51)
            launched = []
            def fake_conpty(seat, seat_home, env_id, prompt, token, **_kw):
                launched.append((seat, env_id, token))
                sid = f"6b16-{seat}-{len(launched)}"
                return {"seat": seat, "session_id": sid, "url": f"https://chatgpt.com/local/{sid}", "exit_code": 0, "error": None}
            out = dispatcher.dispatch(
                {**self.manifest, "jobs": self.jobs[:7]},
                {"jobs": {}},
                ledger_path,
                state,
                self.root,
                None,
                wave_size=7,
                transport="conpty-cloud",
                concurrency=7,
                conpty_launcher=fake_conpty,
            )
            self.assertEqual(7, len(launched))
            self.assertEqual("dispatched", out["jobs"]["j5"]["status"])
            self.assertTrue(out["jobs"]["j5"]["url"].startswith("https://chatgpt.com/local/"))
            self.assertIsNone(next(e for s, e, _ in launched if s == "P1"))
            self.assertIsNone(next(e for s, e, _ in launched if s == "P2"))

        with self.assertRaises(ValueError):
            gateway.complete("hello", api_key="")
        with self.assertRaises(ValueError):
            gateway.complete("inspect holdout-sealed", api_key="test-gateway-key")
        seen_req = {}
        def fake_open(req, timeout_s):
            seen_req["auth"] = req.get_header("Authorization")
            seen_req["body"] = json.loads(req.data.decode("utf-8"))
            seen_req["timeout"] = timeout_s
            return 200, json.dumps({
                "ok": True,
                "conversation_id": "conv-123",
                "choices": [{"message": {"content": "ALL_OK"}}],
                "applied": {"thinking_verified": True, "tools": {"verified": True, "applied": ["github", "google_drive"]}},
                "requested": {"thinking_mode": "extended", "tools": ["github", "google_drive"]},
            })
        res = gateway.complete(
            "Check repo",
            api_key="test-gateway-key",
            thinking_mode="extended",
            tools=["github", "google_drive"],
            opener=fake_open,
        )
        self.assertEqual("Bearer test-gateway-key", seen_req["auth"])
        self.assertEqual(["github", "google_drive"], seen_req["body"]["tools"])
        self.assertEqual("https://chatgpt.com/c/conv-123", res["url"])
        self.assertTrue(res["verified"])

    def test_pr153_followups_falsy_pack_overflow_status_title_retry_rejected_and_http_guard(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); inbox = root / "inbox"; inbox.mkdir()
            p0 = root / "pack0.json"
            p0.write_text(json.dumps({"packs": [{"pack_id": 0, "id": "ignored"}]}))
            plan0 = planner.plan("vod-label-pack", "b0", 1, p0)
            self.assertEqual("0", plan0["manifest"]["jobs"][0]["pack_id"])
            self.assertIn("pack_id='0'", plan0["prompts"][0]["prompt"])

            p_over = root / "pack_over.json"
            p_over.write_text('{"packs":[{"pack_id":"ok","score":1e999}]}')
            with self.assertRaises(ValueError):
                planner.plan("vod-label-pack", "b_ov", 1, p_over)

            # #23: status text with 'failed' in title must not falsify failure
            self.assertIsNone(dispatcher._status_failed("Title: Fix failed test on nightly\nStatus: completed"))
            self.assertIsNotNone(dispatcher._status_failed("Status: failed"))

            # #25: retry_rejected preserved when all seats cooling
            cooling_state = {"seats": {s: {"env_id": f"e-{s}", "cooldown_until": 9999999999.0} for s in dispatcher.SEATS}}
            (inbox / "b").mkdir(exist_ok=True)
            (inbox / "b" / "j0.json").write_text(json.dumps({"batch_id": "b"}))
            ledger_path = root / "ledger.json"
            pending = dispatcher.dispatch(
                {**self.manifest, "jobs": [self.jobs[0]]},
                {"batch_id": "b", "jobs": {"j0": {"status": "rejected"}}},
                ledger_path, cooling_state, self.root, inbox,
                now_fn=lambda: 100.0,
            )
            self.assertEqual("pending", pending["jobs"]["j0"]["status"])
            self.assertTrue(pending["jobs"]["j0"]["retry_rejected"])
            resumed = dispatcher.dispatch(
                {**self.manifest, "jobs": [self.jobs[0]]},
                pending,
                ledger_path, self.state, self.root, inbox,
                runner=lambda _a, env=None: (0, '{"task_id":"t_retry"}', ""),
            )
            self.assertEqual("dispatched", resumed["jobs"]["j0"]["status"])

            # #27: conpty-cloud rejects branch/model overrides
            with self.assertRaises(ValueError):
                dispatcher.dispatch(self.manifest, {"jobs": {}}, ledger_path, self.state, self.root, None,
                                    transport="conpty-cloud", branch="release")
            with self.assertRaises(ValueError):
                dispatcher.dispatch(self.manifest, {"jobs": {}}, ledger_path, self.state, self.root, None,
                                    transport="conpty-cloud", model="gpt-6-sol")

        # #37: reject cleartext non-loopback HTTP when credentials present
        with self.assertRaises(ValueError):
            gateway.complete("hi", base_url="http://example.com:3030", api_key="test-gateway-key", opener=lambda *_a: (200, "{}"))
        res_tls = gateway.complete(
            "hi",
            base_url="https://example.com:3030",
            api_key="test-gateway-key",
            opener=lambda _r, _t: (200, json.dumps({"ok": True, "choices": [{"message": {"content": "OK"}}], "applied": {"thinking_verified": True}})),
        )
        self.assertTrue(res_tls["verified"])

        # #20: TimeoutExpired handled cleanly without raising
        with unittest.mock.patch("subprocess.run", side_effect=dispatcher.subprocess.TimeoutExpired(["codex"], 60)):
            proc = dispatcher._default_runner(["echo", "hi"])
            self.assertEqual(124, proc.returncode)
            self.assertIn("timed out", proc.stderr)


if __name__ == "__main__":
    unittest.main()
