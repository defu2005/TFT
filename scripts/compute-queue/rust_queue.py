"""Experimental Rust lease queue and audit using the pinned #33 and #39 blobs."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import tempfile
from types import ModuleType


QUEUE_SHA256 = "9148c09da8914034d9261c9baac4ce4d71000dae4dc5093576846168e22476ca"
AUDIT_QUEUE_SHA256 = "ad0d3728e283b61620bc42780a74021485577289b1cf037cc6ac05f6518f662b"
MANIFEST_SCHEMA = "tft.economy-rust-shard-manifest.v1"
SUMMARY_SCHEMA = "tft.economy-rust-shard-summary.v1"
RUNNER = "rust/economy-sim/economy-shard"
SOURCES = {
    "Cargo.lock", "Cargo.toml", "src/bin/economy-shard.rs", "src/lib.rs",
    "src/profile.rs", "src/rng.rs", "src/sim.rs",
}


def load_queue(path):
    source = path.read_bytes()
    if hashlib.sha256(source).hexdigest() not in {QUEUE_SHA256, AUDIT_QUEUE_SHA256}:
        raise ValueError("expected the queue.py blob from PR #33 at 68631b5c or PR #39 at 82d6b027")
    queue = ModuleType("compute_queue_v1")
    # Use the exact verified bytes and leave the original CLI untouched.
    exec(compile(source, str(path), "exec"), vars(queue))
    return queue


def compact(value):
    return json.dumps(value, separators=(",", ":"), allow_nan=False).encode("utf8")


def rust_queue_type(queue):
    require = queue.require

    def ordered(value, fields, name):
        require(type(value) is dict and value.keys() == set(fields), f"invalid {name} fields")
        return {key: value[key] for key in fields}

    def read_run(path):
        raw = path.read_bytes()
        run = ordered(json.loads(raw), ("manifest", "runner", "sourceSha256"), "Rust run")
        require(run["runner"] == RUNNER, "wrong Rust runner")
        manifest = ordered(run["manifest"], ("schema", "scenarios", "trials", "shardSize", "seed", "profile"),
                           "Rust manifest")
        require(manifest["schema"] == MANIFEST_SCHEMA, "wrong Rust manifest schema")
        for key, low, high in (("scenarios", 1, 10_000_000), ("trials", 1, 100_000),
                               ("shardSize", 1, 10_000), ("seed", 0, 0xffffffff)):
            value = manifest[key]
            require(type(value) is int and low <= value <= high, f"invalid Rust manifest {key}")
        profile = ordered(manifest["profile"], ("label", "reserve", "scenarioReserve"), "Rust profile")
        require(profile["label"] == "synthetic-default-profile", "wrong Rust profile")
        reserve, scenario_reserve = profile["reserve"], profile["scenarioReserve"]
        require(type(reserve) is int and type(scenario_reserve) is int and
                0 <= reserve <= scenario_reserve <= 60, "invalid Rust reserves")
        manifest["profile"] = profile
        run["manifest"] = manifest
        sources = ordered(run["sourceSha256"], sorted(SOURCES), "Rust source hashes")
        require(all(isinstance(digest, str) and re.fullmatch(r"[a-f0-9]{64}", digest)
                    for digest in sources.values()), "invalid Rust source digest")
        run["sourceSha256"] = sources
        data = compact(run)
        require(raw == data + b"\n", "Rust manifest must be exact --describe-run output")
        return run, queue.sha(data)

    class RustQueue(queue.Queue):
        def __init__(self, remote, workspace, batch, strict_partition=True):
            self.workspace = workspace
            url = queue.git("remote", "get-url", "--push", remote)
            self.url = str(Path(url).resolve()) if "://" not in url and ":" not in url else url
            queue.git("init", "-q", cwd=workspace)
            self.head = self.fetch()
            queue.git("checkout", "-q", "--detach", self.head, cwd=workspace)
            self.batch = batch
            self.root = workspace / "compute-queue" / batch
            self.run, self.fingerprint = read_run(self.root / "manifest.json")
            self.manifest = self.run["manifest"]
            self.paths = sorted((self.root / "jobs").glob("*.json"))
            self.jobs = {p.stem: queue.read(p) for p in self.paths}
            if not strict_partition:
                self.range_report = queue.describe_ranges(self.jobs, self.manifest)
                return
            upper = 0
            for key, job in sorted(self.jobs.items(), key=lambda item: item[1]["from"]):
                require(queue.ident(key) == job["id"] and "file_slot" not in job,
                        "Rust queue requires lease jobs")
                start, end = job["from"], job["to"]
                require(type(start) is int and type(end) is int and start == upper < end,
                        "job partition has a gap or overlap")
                upper = end
            size = self.manifest["shardSize"]
            require(upper == (self.manifest["scenarios"] + size - 1) // size,
                    "job partition is incomplete")

        def verify_summary(self, job, summary):
            summary = ordered(summary, ("schema", "fingerprint", "from", "to", "run", "groups"),
                              "Rust summary")
            require(summary["schema"] == SUMMARY_SCHEMA, "wrong Rust summary schema")
            require(summary["fingerprint"] == self.fingerprint, "wrong Rust fingerprint")
            require(queue.canonical(summary["run"]) == queue.canonical(self.run), "wrong Rust run provenance")
            require(type(summary["from"]) is int and type(summary["to"]) is int, "invalid Rust shard range")
            require(type(summary["groups"]) is dict and "all" in summary["groups"], "invalid Rust groups")

            # Adapt only the validation view. The original Rust summary is
            # checksummed, stored and revalidated by the inherited receipt code.
            metrics_view = {key: summary[key] for key in ("fingerprint", "from", "to", "groups")}
            metrics_view["schema"] = "tft.economy-shard-summary.v1"
            super().verify_summary(job, metrics_view)

        def classify_receipt_error(self, job, detail):
            rust_fault = {
                "invalid Rust summary fields": "schema",
                "wrong Rust summary schema": "schema",
                "wrong Rust fingerprint": "fingerprint",
                "wrong Rust run provenance": "provenance",
                "invalid Rust shard range": "range",
                "wrong summary run or shard range": "range",
            }.get(detail)
            return [rust_fault] if rust_fault else super().classify_receipt_error(job, detail)

        def audit_receipt(self, job):
            job_id = job.get("id")
            if not isinstance(job_id, str) or self.jobs.get(job_id) is not job or "file_slot" in job:
                return None, {"job": str(job_id), "codes": ["receipt"],
                              "detail": "invalid Rust lease job"}
            try:
                queue.ident(job_id)
            except ValueError:
                return None, {"job": job_id, "codes": ["receipt"], "detail": "invalid Rust lease job ID"}
            try:
                return super().audit_receipt(job)
            except AttributeError:
                return None, {"job": job_id, "codes": ["summary"], "detail": "invalid Rust summary structure"}

        def audit(self):
            report = super().audit()
            for key, job in sorted(self.jobs.items()):
                if job.get("status") != "submitted":
                    continue
                receipts = sorted(path.name for path in (self.root / "results" / key).glob("*.json"))
                if len(receipts) > 1:
                    report["bad_receipts"].append({"job": key, "codes": ["duplicate"],
                                                   "detail": "multiple receipt files", "files": receipts})
                    report["ok"] = False
            report["bad_receipts"].sort(key=lambda item: (item["job"], item["codes"]))
            return report

    return RustQueue


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queue-script", required=True, type=Path)
    parser.add_argument("--remote", default="origin")
    parser.add_argument("batch")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list")
    commands.add_parser("combine")
    commands.add_parser("audit")
    for command in ("inspect", "claim", "renew", "release", "submit"):
        operation = commands.add_parser(command)
        operation.add_argument("job")
        if command == "inspect":
            continue
        operation.add_argument("worker")
        if command != "claim":
            operation.add_argument("attempt")
        if command in {"claim", "renew"}:
            operation.add_argument("--seconds", type=int, default=1800)
        if command == "submit":
            operation.add_argument("summary", type=Path)
    args = parser.parse_args()
    try:
        queue = load_queue(args.queue_script)
        auditing = args.command == "audit"
        queue.require(not auditing or hasattr(queue.Queue, "audit"), "Rust audit requires the pinned PR #39 queue.py")
        for field in ("batch", "job", "worker", "attempt"):
            if hasattr(args, field):
                queue.ident(getattr(args, field))
        with tempfile.TemporaryDirectory(prefix="tft-rust-queue-") as tmp:
            result = rust_queue_type(queue)(args.remote, Path(tmp), args.batch, strict_partition=not auditing).act(args)
        print(json.dumps(result, indent=2))
    except (ValueError, KeyError, TypeError, AttributeError, OSError) as error:
        parser.exit(1, f"Rust compute queue: {error}\n")


if __name__ == "__main__":
    main()
