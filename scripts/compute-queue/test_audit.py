"""Synthetic coverage audit for the compute queue.

Fixtures are generated in a temporary git remote. They are not economy batches.
"""

import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().with_name("queue.py")
ARMS = ("hold", "roll", "level_then_roll")
METRICS = ("hit", "copies", "gold", "interest", "level", "refreshes")
PAIRS = ("roll_vs_hold", "level_vs_roll")


def load_queue():
    spec = importlib.util.spec_from_file_location("tft_compute_queue", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


QUEUE = load_queue()


def git(repo, *args):
    result = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True)
    if result.returncode:
        raise AssertionError(result.stderr.strip() or result.stdout.strip() or "git failed")
    return result.stdout.strip()


def empty_group(scenarios):
    return {
        "scenarios": scenarios,
        "arms": {arm: {metric: 0 for metric in METRICS} for arm in ARMS},
        "pairedHit": {pair: {"gain": 0, "loss": 0} for pair in PAIRS},
    }


def make_summary(fingerprint, start, end, scenarios):
    return {
        "schema": "tft.economy-shard-summary.v1",
        "fingerprint": fingerprint,
        "from": start,
        "to": end,
        "groups": {
            "all": empty_group(scenarios),
            "pool:open": empty_group(scenarios),
            "tier:1": empty_group(scenarios),
            "level:5": empty_group(scenarios),
            "need:1": empty_group(scenarios),
        },
    }


def digest(summary):
    body = json.dumps(summary, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf8")
    return hashlib.sha256(body).hexdigest()


class Batch:
    def __init__(self, specs, scenarios, shard):
        self.tmp = tempfile.TemporaryDirectory(prefix="tft-audit-")
        self.root = Path(self.tmp.name)
        self.src = self.root / "src"
        self.bare = self.root / "bare.git"
        self.client = self.root / "client"
        self.batch = "auditfix"
        self.scenarios = scenarios
        self.shard = shard
        self.base = self.src / "compute-queue" / self.batch
        self.src.mkdir()
        git(self.src, "init", "-q")
        git(self.src, "config", "user.email", "audit-test@example.com")
        git(self.src, "config", "user.name", "TFT Audit Test")
        self.write(specs)
        git(self.src, "add", "--", "compute-queue")
        git(self.src, "commit", "-qm", "synthetic audit fixture")
        git(self.src, "branch", "codex/compute-queue")
        git(self.root, "clone", "--bare", "-q", str(self.src), str(self.bare))
        git(self.root, "init", "-q", str(self.client))
        git(self.client, "remote", "add", "queue", str(self.bare))

    def close(self):
        self.tmp.cleanup()

    def head(self):
        return git(self.bare, "rev-parse", "refs/heads/codex/compute-queue")

    def run(self, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--remote", "queue", self.batch, *args],
            cwd=self.client, capture_output=True, text=True,
        )

    def write(self, specs):
        manifest = {
            "schema": "tft.economy-pilot.v1",
            "scenarios": self.scenarios,
            "trials": 1,
            "shardSize": self.shard,
            "seed": 1,
        }
        raw = json.dumps(manifest, separators=(",", ":")).encode("utf8") + b"\n"
        self.base.mkdir(parents=True)
        (self.base / "manifest.json").write_bytes(raw)
        self.fingerprint = hashlib.sha256(raw.rstrip(b"\n")).hexdigest()
        for spec in specs:
            self.add_job(spec)

    def add_job(self, spec):
        job_id = spec["id"]
        attempt = spec.get("attempt", "attempt-" + job_id)
        worker = spec.get("worker", "worker-a")
        status = spec.get("status", "submitted")
        start, end = spec["from"], spec["to"]
        scenarios = spec.get("scenarios")
        if scenarios is None and type(start) is int and type(end) is int and start < end:
            scenarios = min(end * self.shard, self.scenarios) - start * self.shard
        receipt_sha = None
        if status == "submitted" and spec.get("receipt", True):
            target = self.base / "results" / job_id / f"{attempt}.json"
            target.parent.mkdir(parents=True, exist_ok=True)
            if "raw" in spec:
                receipt_sha = spec.get("sha256", "0" * 64)
                target.write_bytes(spec["raw"])
            else:
                summary = make_summary(self.fingerprint, start, end, scenarios)
                if "schema_override" in spec:
                    summary["schema"] = spec["schema_override"]
                if "fingerprint_override" in spec:
                    summary["fingerprint"] = spec["fingerprint_override"]
                receipt_sha = "0" * 64 if spec.get("stale_hash") else digest(summary)
                receipt = {
                    "job": spec.get("receipt_job", job_id),
                    "worker": spec.get("receipt_worker", worker),
                    "attempt": spec.get("receipt_attempt", attempt),
                    "summary": summary,
                    "sha256": receipt_sha,
                }
                target.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf8")
        job = {
            "id": spec.get("stored_id", job_id),
            "from": start,
            "to": end,
            "status": status,
            "worker": None if status != "submitted" else worker,
            "attempt": None if status != "submitted" else attempt,
            "lease_until": None,
        }
        if receipt_sha is not None:
            job["receipt_sha256"] = receipt_sha
        path = self.base / "jobs" / f"{job_id}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(job, indent=2) + "\n", encoding="utf8")


class RangeIntegrityTest(unittest.TestCase):
    def test_legacy_messages_match_the_old_partition_walk(self):
        complete = {
            "job-a": {"id": "job-a", "from": 0, "to": 1},
            "job-b": {"id": "job-b", "from": 1, "to": 2},
        }
        manifest = {"scenarios": 4, "shardSize": 2}
        self.assertIsNone(QUEUE.legacy_partition_error(complete, manifest))
        self.assertEqual(
            QUEUE.legacy_partition_error(
                {"job-a": {"id": "job-a", "from": 0, "to": 1}, "job-b": {"id": "job-b", "from": 2, "to": 3}},
                {"scenarios": 6, "shardSize": 2},
            ),
            "job partition has a gap or overlap",
        )
        self.assertEqual(
            QUEUE.legacy_partition_error({"job-a": {"id": "job-a", "from": 0, "to": 1}}, manifest),
            "job partition is incomplete",
        )
        self.assertEqual(
            QUEUE.legacy_partition_error({"job-a": {"id": "job-a", "from": 0, "to": 3}}, manifest),
            "job partition is incomplete",
        )
        self.assertEqual(
            QUEUE.legacy_partition_error({"job-a": {"id": "other", "from": 0, "to": 2}}, manifest),
            "job partition has a gap or overlap",
        )

    def test_describe_ranges_lists_gap_overlap_and_outside(self):
        manifest = {"scenarios": 4, "shardSize": 2}
        gap = QUEUE.describe_ranges({"job-a": {"id": "job-a", "from": 0, "to": 1}}, manifest)
        self.assertEqual(gap["missing_ranges"], [{"from": 1, "to": 2}])
        self.assertEqual(gap["legacy_error"], "job partition is incomplete")
        overlap = QUEUE.describe_ranges({
            "job-a": {"id": "job-a", "from": 0, "to": 2},
            "job-b": {"id": "job-b", "from": 1, "to": 2},
        }, manifest)
        self.assertEqual(overlap["overlapping_ranges"], [{"from": 1, "to": 2, "jobs": ["job-a", "job-b"]}])
        self.assertEqual(overlap["missing_ranges"], [])
        outside = QUEUE.describe_ranges({
            "job-a": {"id": "job-a", "from": 0, "to": 1},
            "job-b": {"id": "job-b", "from": 1, "to": 3},
        }, manifest)
        self.assertEqual(outside["out_of_manifest"], [{"job": "job-b", "from": 1, "to": 3, "manifest_to": 2}])
        self.assertEqual(outside["missing_ranges"], [])
        invalid = QUEUE.describe_ranges({"job-a": {"id": "job-a", "from": 2, "to": 2}}, manifest)
        self.assertEqual(invalid["invalid_ranges"], [{"job": "job-a", "from": 2, "to": 2}])
        self.assertEqual(invalid["missing_ranges"], [{"from": 0, "to": 2}])


class AuditCliTest(unittest.TestCase):
    def setUp(self):
        self.batches = []

    def tearDown(self):
        for batch in self.batches:
            batch.close()

    def batch(self, specs, scenarios, shard):
        batch = Batch(specs, scenarios, shard)
        self.batches.append(batch)
        return batch

    def audit(self, batch):
        before = batch.head()
        first = batch.run("audit")
        second = batch.run("audit")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(first.stdout, second.stdout)
        self.assertEqual(batch.head(), before)
        report = json.loads(first.stdout)
        self.assertEqual(report["fingerprint"], batch.fingerprint)
        self.assertNotIn(str(batch.root), first.stdout)
        return report

    def test_sufficient_coverage_keeps_combine_output(self):
        batch = self.batch([
            {"id": "job-a", "from": 0, "to": 1},
            {"id": "job-b", "from": 1, "to": 2},
        ], scenarios=4, shard=2)
        report = self.audit(batch)
        self.assertTrue(report["ok"])
        self.assertEqual(report["samples_checked"], 4)
        self.assertEqual(report["missing_jobs"], [])
        self.assertEqual(report["missing_ranges"], [])
        self.assertEqual(report["overlapping_ranges"], [])
        self.assertEqual(report["out_of_manifest"], [])
        self.assertEqual(report["bad_receipts"], [])
        before = batch.head()
        combined = batch.run("combine")
        again = batch.run("combine")
        self.assertEqual(combined.returncode, 0, combined.stderr)
        self.assertEqual(again.stdout, combined.stdout)
        self.assertEqual(batch.head(), before)
        body = json.loads(combined.stdout)
        self.assertEqual(set(body), {"batch", "fingerprint", "jobs", "groups"})
        self.assertEqual(body["batch"], "auditfix")
        self.assertEqual(body["fingerprint"], batch.fingerprint)
        self.assertEqual(body["jobs"], 2)
        self.assertEqual(body["groups"]["all"]["scenarios"], 4)
        self.assertEqual(body["groups"]["all"]["trialsPerArm"], 4)
        self.assertEqual(body["groups"]["all"]["means"]["hold"], {metric: 0 for metric in METRICS})
        self.assertEqual(body["groups"]["all"]["pairedHitDifference"], {"roll_vs_hold": 0, "level_vs_roll": 0})

    def test_missing_job_and_missing_range(self):
        queued = self.batch([
            {"id": "job-a", "from": 0, "to": 1},
            {"id": "job-b", "from": 1, "to": 2, "status": "queued", "receipt": False},
        ], scenarios=4, shard=2)
        report = self.audit(queued)
        self.assertFalse(report["ok"])
        self.assertEqual(report["samples_checked"], 2)
        self.assertEqual(report["missing_ranges"], [])
        self.assertEqual(report["missing_jobs"], [{"id": "job-b", "from": 1, "to": 2, "status": "queued"}])
        combined = queued.run("combine")
        self.assertNotEqual(combined.returncode, 0)
        self.assertIn("job not submitted: job-b", combined.stderr)
        gap = self.batch([{"id": "job-a", "from": 0, "to": 1}], scenarios=4, shard=2)
        report = self.audit(gap)
        self.assertFalse(report["ok"])
        self.assertEqual(report["samples_checked"], 2)
        self.assertEqual(report["missing_jobs"], [])
        self.assertEqual(report["missing_ranges"], [{"from": 1, "to": 2}])
        listed = gap.run("list")
        self.assertNotEqual(listed.returncode, 0)
        self.assertIn("job partition is incomplete", listed.stderr)

    def test_overlap_and_range_outside_manifest(self):
        overlap = self.batch([
            {"id": "job-a", "from": 0, "to": 2},
            {"id": "job-b", "from": 1, "to": 2},
        ], scenarios=4, shard=2)
        report = self.audit(overlap)
        self.assertFalse(report["ok"])
        self.assertEqual(report["samples_checked"], 6)
        self.assertEqual(report["overlapping_ranges"], [{"from": 1, "to": 2, "jobs": ["job-a", "job-b"]}])
        self.assertEqual(report["out_of_manifest"], [])
        self.assertEqual(report["missing_ranges"], [])
        listed = overlap.run("list")
        self.assertNotEqual(listed.returncode, 0)
        self.assertIn("job partition has a gap or overlap", listed.stderr)
        outside = self.batch([
            {"id": "job-a", "from": 0, "to": 1},
            {"id": "job-b", "from": 1, "to": 3},
        ], scenarios=4, shard=2)
        report = self.audit(outside)
        self.assertFalse(report["ok"])
        self.assertEqual(report["samples_checked"], 4)
        self.assertEqual(report["overlapping_ranges"], [])
        self.assertEqual(report["missing_ranges"], [])
        self.assertEqual(
            report["out_of_manifest"],
            [{"job": "job-b", "from": 1, "to": 3, "manifest_to": 2}],
        )

    def test_corrupt_receipt_schema_and_fingerprint(self):
        batch = self.batch([
            {"id": "job-a-sum", "from": 0, "to": 1, "stale_hash": True},
            {"id": "job-b-schema", "from": 1, "to": 2, "schema_override": "tft.other"},
            {"id": "job-c-finger", "from": 2, "to": 3, "fingerprint_override": "0" * 64},
            {"id": "job-d-lease", "from": 3, "to": 4, "receipt_worker": "other-worker"},
            {"id": "job-e-json", "from": 4, "to": 5, "raw": b"{\n"},
            {"id": "job-f-ok", "from": 5, "to": 6},
        ], scenarios=12, shard=2)
        report = self.audit(batch)
        self.assertFalse(report["ok"])
        self.assertEqual(report["samples_checked"], 2)
        self.assertEqual(report["missing_jobs"], [])
        self.assertEqual(report["missing_ranges"], [])
        by_job = {item["job"]: item for item in report["bad_receipts"]}
        self.assertEqual(set(by_job), {"job-a-sum", "job-b-schema", "job-c-finger", "job-d-lease", "job-e-json"})
        self.assertEqual(by_job["job-a-sum"]["codes"], ["checksum"])
        self.assertEqual(by_job["job-a-sum"]["detail"], "summary checksum mismatch")
        self.assertEqual(by_job["job-b-schema"]["codes"], ["schema"])
        self.assertEqual(by_job["job-b-schema"]["detail"], "wrong summary run or shard range")
        self.assertEqual(by_job["job-c-finger"]["codes"], ["fingerprint"])
        self.assertEqual(by_job["job-d-lease"]["codes"], ["lease"])
        self.assertEqual(by_job["job-d-lease"]["detail"], "receipt job or lease mismatch")
        self.assertEqual(by_job["job-e-json"]["codes"], ["receipt"])
        self.assertNotIn("/", by_job["job-e-json"]["detail"])
        combined = batch.run("combine")
        self.assertNotEqual(combined.returncode, 0)
        self.assertIn("summary checksum mismatch", combined.stderr)


if __name__ == "__main__":
    unittest.main()
