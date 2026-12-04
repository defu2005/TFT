"""End-to-end fixture for Rust leases, with all Git writes confined to temp paths."""

import argparse
from copy import deepcopy
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest


ORACLE = "68631b5c1ad58e13abd9997e9094714ec6394b4f"
AUDIT_ORACLE = "82d6b027bdafb0b65fb33f696069dcfa6604a84c"
HISTORY = "c80d2fd18f2c2e29b865b39162267b3a9d4bca6c"
REF = "refs/heads/codex/compute-queue"
BATCH = "rust-queue-synthetic"
SCRIPT = Path(__file__).resolve().with_name("rust_queue.py")
PROFILE = {"label": "synthetic-default-profile", "reserve": 20, "scenarioReserve": 43}
MANIFEST = {"schema": "tft.economy-rust-shard-manifest.v1", "scenarios": 17,
            "trials": 5, "shardSize": 7, "seed": 20261204, "profile": PROFILE}
HISTORICAL = {
    "economy-chatgpt-20261201": (8, 200_000, 12_800_000),
    "economy-floor-20-20261201": (4, 500_000, 32_000_000),
    "economy-floor-30-20261201": (4, 500_000, 32_000_000),
    "economy-floor-40-20261201": (4, 500_000, 32_000_000),
    "economy-scale-20261201": (8, 1_000_000, 64_000_000),
}


def run(cwd, *args, error=None):
    result = subprocess.run(args, cwd=cwd, capture_output=True, text=True)
    if error is not None and result.returncode == 1 and error in result.stderr:
        return result.stderr
    if error is not None or result.returncode:
        raise AssertionError(f"{args}: exit {result.returncode}\n{result.stdout}\n{result.stderr}")
    return result.stdout


def git(cwd, *args):
    return run(cwd, "git", *args).strip()


def json_file(file, document):
    file.write_text(json.dumps(document) + "\n", encoding="utf8")


class QueueFixture(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="tft-queue-rust-test-")
        self.addCleanup(temporary.cleanup)
        self.tmp = Path(temporary.name)
        self.src = self.tmp / "src"
        self.bare = self.tmp / "remote.git"
        git(self.tmp, "init", "-q", str(self.src))
        git(self.src, "config", "user.name", "Synthetic Queue Test")
        git(self.src, "config", "user.email", "test@example.invalid")
        git(self.src, "switch", "-qc", "codex/compute-queue")
        self.input = self.tmp / "input.json"
        json_file(self.input, MANIFEST)
        self.root = self.src / "compute-queue" / BATCH
        (self.root / "jobs").mkdir(parents=True)
        self.manifest = self.root / "manifest.json"
        self.manifest.write_bytes(self.rust("--describe-run", self.input).encode("utf8"))

    def rust(self, *args):
        return run(self.tmp, str(BINARY), *map(str, args))

    def jobs(self, ranges):
        for job, (start, end) in enumerate(ranges):
            name = f"shard-{job}"
            json_file(self.root / "jobs" / f"{name}.json",
                      {"id": name, "from": start, "to": end, "status": "queued"})

    def historical_batches(self):
        archive = subprocess.check_output(
            ["git", "-C", str(ORACLE_DIR), "archive", HISTORY, "--",
             *(f"compute-queue/{batch}" for batch in HISTORICAL)])
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            tar.extractall(self.src, filter="data")

    def publish(self):
        git(self.src, "add", "--", "compute-queue")
        git(self.src, "commit", "-qm", "temporary queue fixture")
        git(self.tmp, "clone", "-q", "--bare", str(self.src), str(self.bare))
        self.client = self.new_client("client")

    def new_client(self, name):
        client = self.tmp / name
        git(self.tmp, "init", "-q", str(client))
        git(client, "remote", "add", "queue", str(self.bare))
        return client

    def head(self):
        return git(self.bare, "rev-parse", REF)

    def queue(self, *args, client=None, batch=BATCH, rust=True, error=None, script=None):
        entry = [str(SCRIPT), "--queue-script"] if rust else []
        result = run(client or self.client, sys.executable, *entry, str(script or QUEUE),
                     "--remote", "queue", batch, *map(str, args), error=error)
        return json.loads(result) if error is None else result

    def competing_claims(self, first, second):
        def claim(client):
            return subprocess.Popen([
                sys.executable, str(SCRIPT), "--queue-script", str(QUEUE), "--remote", "queue",
                BATCH, "claim", "shard-0", "worker",
            ], cwd=client, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

        before = self.head()
        # Launch both before collecting results. The queue stack has its own
        # queue.py beside this script, which shadows ThreadPoolExecutor's queue.
        with claim(first) as first_process, claim(second) as second_process:
            results = []
            for process in (first_process, second_process):
                stdout, stderr = process.communicate()
                results.append(subprocess.CompletedProcess(process.args, process.returncode, stdout, stderr))
        winner, loser = sorted(results, key=lambda result: result.returncode)
        self.assertEqual([winner.returncode, loser.returncode], [0, 1], results)
        self.assertRegex(loser.stderr, r"job unavailable|queue changed")
        self.assertEqual(git(self.bare, "rev-parse", f"{REF}^"), before)
        return json.loads(winner.stdout)["job"]

    def rejected(self, *args, error, **kwargs):
        before = self.head()
        self.queue(*args, error=error, **kwargs)
        self.assertEqual(self.head(), before)

    def node_summary(self):
        root = self.tmp / "node"
        runner = ORACLE_DIR / "scripts/economy-pilot/run.js"
        run(ORACLE_DIR, "node", str(runner), "init", str(root),
            "--scenarios", "17", "--trials", "5", "--shard-size", "7", "--seed", "20261204",
            "--reserve", "20", "--scenario-reserve", "43")
        run(ORACLE_DIR, "node", str(runner), "run", str(root))
        return json.loads(run(ORACLE_DIR, "node", str(runner), "summarize", str(root)))


class RustQueueTest(QueueFixture):
    def test_claim_resume_submit_and_combine(self):
        self.jobs([(0, 1), (1, 3)])
        self.publish()
        self.rejected("combine", error="job not submitted")
        self.rejected("list", rust=False, error="shardSize")
        self.assertEqual([job["claimable"] for job in self.queue("list")["jobs"]], [True, True])

        first = self.competing_claims(self.client, self.new_client("competing"))
        attempt = first["attempt"]
        path = self.tmp / "summary-0.json"
        self.rust(self.input, 0, 1, path)
        original = path.read_bytes()
        summary = json.loads(original)
        fingerprint = hashlib.sha256(self.manifest.read_bytes().removesuffix(b"\n")).hexdigest()
        self.assertEqual(summary["fingerprint"], fingerprint)
        self.assertEqual(summary["run"], json.loads(self.manifest.read_bytes()))

        # A new process/client resumes using the existing attempt and summary.
        resumed = self.new_client("resumed")
        self.assertEqual(self.queue("inspect", "shard-0", client=resumed), first)
        self.rejected("claim", "shard-0", "worker", error="job unavailable", client=resumed)
        self.rejected("submit", "shard-0", "worker", "invalid-attempt", path,
                      error="current live lease", client=resumed)
        renewed = self.queue("renew", "shard-0", "worker", attempt, "--seconds", "3600",
                             client=resumed)["job"]
        self.assertEqual(renewed["attempt"], attempt)
        self.assertGreater(renewed["lease_until"], first["lease_until"])

        bad = self.tmp / "invalid-summary.json"
        json_file(bad, {**summary, "fingerprint": "0" * 64})
        self.rejected("submit", "shard-0", "worker", attempt, bad, error="wrong Rust fingerprint")
        summary["run"]["sourceSha256"]["src/sim.rs"] = "0" * 64
        json_file(bad, summary)
        self.rejected("submit", "shard-0", "worker", attempt, bad, error="wrong Rust run provenance")
        summary = json.loads(original)
        summary["groups"]["all"]["arms"]["hold"]["hit"] = 36
        json_file(bad, summary)
        self.rejected("submit", "shard-0", "worker", attempt, bad, error="invalid metric totals")
        expected = self.node_summary()
        json_file(bad, expected)
        self.rejected("submit", "shard-0", "worker", attempt, bad, error="invalid Rust summary fields")
        json_file(bad, {**json.loads(original), "schema": expected["schema"]})
        self.rejected("submit", "shard-0", "worker", attempt, bad, error="wrong Rust summary schema")
        self.assertEqual(path.read_bytes(), original)
        accepted = self.queue("submit", "shard-0", "worker", attempt, path, client=resumed)["job"]
        self.assertEqual(accepted["status"], "submitted")
        self.rejected("submit", "shard-0", "worker", attempt, path, error="current live lease", client=resumed)
        self.rejected("claim", "shard-0", "other-worker", error="job unavailable")

        second = self.queue("claim", "shard-1", "other-worker")["job"]
        self.rejected("submit", "shard-1", "other-worker", second["attempt"], path,
                      error="wrong summary run or shard range")
        tail = self.tmp / "summary-1.json"
        self.rust(self.input, 1, 3, tail)
        self.queue("submit", "shard-1", "other-worker", second["attempt"], tail)

        combined = self.queue("combine", client=resumed)
        self.assertEqual(combined["fingerprint"], fingerprint)
        self.assertNotEqual(expected["fingerprint"], fingerprint)
        self.assertEqual(combined["jobs"], 2)
        self.assertEqual(combined["groups"]["all"]["trialsPerArm"], 85)
        self.assertEqual({key: {field: group[field] for field in ("scenarios", "arms", "pairedHit")}
                          for key, group in combined["groups"].items()}, expected["groups"])
        receipt_paths = git(self.bare, "ls-tree", "-r", "--name-only", REF,
                            f"compute-queue/{BATCH}/results").splitlines()
        self.assertEqual(len(receipt_paths), 2)
        receipt = json.loads(git(self.bare, "show", f"{REF}:{receipt_paths[0]}"))
        self.assertEqual(receipt["summary"], json.loads(original))
        self.assertEqual(receipt["sha256"], accepted["receipt_sha256"])

        # Recompute the stored checksum too, so combine must enforce the run fingerprint.
        git(self.src, "pull", "-q", "--ff-only", str(self.bare), REF)
        receipt["summary"]["fingerprint"] = "0" * 64
        digest = hashlib.sha256(json.dumps(receipt["summary"], sort_keys=True,
                                           separators=(",", ":")).encode()).hexdigest()
        receipt["sha256"] = digest
        accepted["receipt_sha256"] = digest
        json_file(self.src / receipt_paths[0], receipt)
        json_file(self.root / "jobs/shard-0.json", accepted)
        git(self.src, "add", "--", "compute-queue")
        git(self.src, "commit", "-qm", "tamper with temporary receipt")
        git(self.src, "push", "-q", str(self.bare), f"HEAD:{REF}")
        self.rejected("combine", error="wrong Rust fingerprint")

    def test_legacy_batches_still_combine_alongside_rust(self):
        self.jobs([(0, 3)])
        self.historical_batches()
        self.publish()
        before = self.head()
        original = {}
        for batch, totals in HISTORICAL.items():
            combined = self.queue("combine", batch=batch, rust=False)
            group = combined["groups"]["all"]
            self.assertEqual((combined["jobs"], group["scenarios"], group["trialsPerArm"]), totals)
            old_manifest = (self.src / "compute-queue" / batch / "manifest.json").read_bytes()
            self.assertEqual(combined["fingerprint"], hashlib.sha256(old_manifest.rstrip(b"\n")).hexdigest())
            original[batch] = combined
        self.assertEqual(self.head(), before)

        # Both formats share the temporary remote. Only the Rust batch moves.
        job = self.queue("claim", "shard-0", "worker")["job"]
        summary = self.tmp / "summary.json"
        self.rust(self.input, 0, 3, summary)
        self.queue("submit", "shard-0", "worker", job["attempt"], summary)
        self.assertEqual(self.queue("combine")["groups"]["all"]["scenarios"], 17)
        after = self.head()
        self.assertNotEqual(before, after)
        for batch, combined in original.items():
            self.assertEqual(self.queue("combine", batch=batch, rust=False), combined)
        self.assertEqual(self.head(), after)
        self.assertEqual(git(self.bare, "diff", "--name-only", before, after).splitlines(),
                         [f"compute-queue/{BATCH}/jobs/shard-0.json",
                          f"compute-queue/{BATCH}/results/shard-0/{job['attempt']}.json"])

    def test_duplicate_partition_is_rejected_before_claim(self):
        self.jobs([(0, 3), (0, 3)])
        self.publish()
        self.rejected("claim", "shard-0", "worker", error="job partition has a gap or overlap")

    def test_queue_manifest_must_be_exact_rust_output(self):
        self.jobs([(0, 3)])
        self.manifest.write_bytes(self.manifest.read_bytes() + b"\n")
        self.publish()
        self.rejected("claim", "shard-0", "worker", error="exact --describe-run output")


class RustAuditTest(QueueFixture):
    def audit(self, **kwargs):
        before = self.head()
        report = self.queue("audit", script=AUDIT_QUEUE, **kwargs)
        self.assertEqual(self.head(), before)
        return report

    def submit(self, job, start, end, script=None):
        script = script or AUDIT_QUEUE
        lease = self.queue("claim", job, "worker", script=script)["job"]
        summary = self.tmp / f"{job}.json"
        self.rust(self.input, start, end, summary)
        return self.queue("submit", job, "worker", lease["attempt"], summary, script=script)["job"]

    def sync(self):
        git(self.src, "pull", "-q", "--ff-only", str(self.bare), REF)

    def publish_edit(self):
        git(self.src, "add", "--", f"compute-queue/{BATCH}")
        git(self.src, "commit", "-qm", "edit synthetic audit fixture")
        git(self.src, "push", "-q", str(self.bare), f"HEAD:{REF}")

    def test_audit_accepts_existing_and_new_rust_receipts(self):
        self.jobs([(0, 1), (1, 3)])
        self.publish()
        self.rejected("audit", error="requires the pinned PR #39")
        self.rejected("audit", rust=False, script=AUDIT_QUEUE, error="shardSize")
        submitted = self.submit("shard-0", 0, 1, script=QUEUE)
        self.submit("shard-1", 1, 3)
        report = self.audit()
        self.assertTrue(report["ok"])
        self.assertEqual(report["samples_checked"], 17)
        self.assertEqual(report["bad_receipts"], [])
        self.assertEqual(report["fingerprint"],
                         hashlib.sha256(self.manifest.read_bytes().removesuffix(b"\n")).hexdigest())
        self.assertEqual(self.audit(), report)
        combined = self.queue("combine", script=AUDIT_QUEUE)
        self.assertEqual(combined, self.queue("combine"))
        self.assertEqual(combined["groups"]["all"]["trialsPerArm"], 85)

        self.sync()
        receipt_dir = self.root / "results/shard-0"
        receipt = receipt_dir / f"{submitted['attempt']}.json"
        (receipt_dir / "duplicate.json").write_bytes(receipt.read_bytes())
        self.publish_edit()
        duplicate = self.audit()
        self.assertFalse(duplicate["ok"])
        self.assertEqual(duplicate["samples_checked"], 17)
        self.assertEqual(duplicate["bad_receipts"], [{
            "job": "shard-0", "codes": ["duplicate"], "detail": "multiple receipt files",
            "files": sorted([receipt.name, "duplicate.json"]),
        }])

    def test_audit_reports_missing_jobs_ranges_and_overlaps(self):
        self.jobs([(0, 1), (1, 3)])
        self.publish()
        submitted = self.submit("shard-0", 0, 1)
        first = self.audit()
        self.assertFalse(first["ok"])
        self.assertEqual(first["samples_checked"], 7)
        self.assertEqual([job["id"] for job in first["missing_jobs"]], ["shard-1"])

        self.sync()
        receipt_dir = self.root / "results/shard-0"
        receipt = receipt_dir / f"{submitted['attempt']}.json"
        (self.root / "jobs/shard-1.json").unlink()
        json_file(self.root / "jobs/shard-2.json", {"id": "shard-2", "from": 0, "to": 1, "status": "queued"})
        self.publish_edit()
        report = self.audit()
        self.assertFalse(report["ok"])
        self.assertEqual(report["missing_ranges"], [{"from": 1, "to": 3}])
        self.assertEqual(report["overlapping_ranges"], [{"from": 0, "to": 1, "jobs": ["shard-0", "shard-2"]}])
        self.assertEqual(report["bad_receipts"], [])
        self.assertEqual(report["samples_checked"], 7)
        self.rejected("combine", script=AUDIT_QUEUE, error="job partition has a gap or overlap")

        receipt.unlink()
        self.publish_edit()
        missing = self.audit()
        self.assertFalse(missing["ok"])
        self.assertEqual(missing["samples_checked"], 0)
        self.assertEqual(missing["bad_receipts"],
                         [{"job": "shard-0", "codes": ["receipt"], "detail": "missing receipt"}])

    def test_audit_reports_corrupt_receipt_bindings(self):
        self.jobs([(0, 3)])
        self.publish()
        job = self.submit("shard-0", 0, 3)
        self.sync()
        job_path = self.root / "jobs/shard-0.json"
        receipt_path = self.root / f"results/shard-0/{job['attempt']}.json"
        original = json.loads(receipt_path.read_bytes())
        bad_groups = deepcopy(original["summary"]["groups"])
        bad_groups["all"]["arms"] = list(bad_groups["all"]["arms"])
        for code, field, value in [
            ("checksum", "fingerprint", "0" * 64),
            ("fingerprint", "fingerprint", "0" * 64),
            ("provenance", "run", {**original["summary"]["run"], "runner": "different-runner"}),
            ("schema", "schema", "tft.economy-rust-shard-summary.v2"),
            ("range", "from", 1),
            ("summary", "groups", bad_groups),
        ]:
            with self.subTest(code=code):
                receipt = deepcopy(original)
                receipt["summary"][field] = value
                # For the binding checks, an internally consistent checksum
                # must still fail against the batch and its expected runner.
                if code != "checksum":
                    data = json.dumps(receipt["summary"], sort_keys=True, separators=(",", ":")).encode()
                    receipt["sha256"] = hashlib.sha256(data).hexdigest()
                json_file(receipt_path, receipt)
                json_file(job_path, {**job, "receipt_sha256": receipt["sha256"]})
                self.publish_edit()
                report = self.audit()
                self.assertFalse(report["ok"])
                self.assertEqual(report["samples_checked"], 0)
                self.assertEqual([problem["codes"] for problem in report["bad_receipts"]], [[code]])

    def test_node_audit_and_combine_keep_five_historical_batches(self):
        self.jobs([(0, 3)])
        self.historical_batches()
        self.publish()
        initial = {}
        for batch, totals in HISTORICAL.items():
            with self.subTest(batch=batch):
                report = self.audit(batch=batch, rust=False)
                self.assertTrue(report["ok"])
                self.assertEqual(report["samples_checked"], totals[1])
                old = self.queue("combine", batch=batch, rust=False)
                self.assertEqual(self.queue("combine", script=AUDIT_QUEUE, batch=batch, rust=False), old)
                self.assertEqual(report["fingerprint"], old["fingerprint"])
                initial[batch] = (report, old)
        before = self.head()
        self.submit("shard-0", 0, 3)
        self.assertTrue(self.audit()["ok"])
        for batch, (report, combined) in initial.items():
            self.assertEqual(self.audit(batch=batch, rust=False), report)
            self.assertEqual(self.queue("combine", script=AUDIT_QUEUE, batch=batch, rust=False), combined)
        self.assertEqual(git(self.bare, "diff", "--name-only", before, self.head(), "--",
                             *(f"compute-queue/{batch}" for batch in HISTORICAL)), "")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("oracle", type=Path)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--audit-oracle", type=Path)
    inputs, unittest_args = parser.parse_known_args()
    ORACLE_DIR, BINARY = inputs.oracle.resolve(), inputs.binary.resolve()
    QUEUE = ORACLE_DIR / "scripts/compute-queue/queue.py"
    if git(ORACLE_DIR, "rev-parse", "HEAD") != ORACLE:
        sys.exit(f"expected queue oracle at {ORACLE}")
    git(ORACLE_DIR, "diff", "--exit-code", "HEAD", "--", "scripts/economy-pilot",
        "scripts/compute-queue", "src/data/profile.js", "src/data/rules.js", "src/engine/odds.js")
    suites = ["RustQueueTest"]
    if inputs.audit_oracle:
        audit_dir = inputs.audit_oracle.resolve()
        if git(audit_dir, "rev-parse", "HEAD") != AUDIT_ORACLE:
            sys.exit(f"expected audit oracle at {AUDIT_ORACLE}")
        git(audit_dir, "diff", "--exit-code", "HEAD", "--", "scripts/compute-queue/queue.py")
        AUDIT_QUEUE = audit_dir / "scripts/compute-queue/queue.py"
        suites.append("RustAuditTest")
    unittest.main(argv=[sys.argv[0], *unittest_args], defaultTest=suites)
