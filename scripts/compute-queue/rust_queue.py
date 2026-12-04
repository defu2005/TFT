"""Experimental Rust lease queue using the pinned #33 queue mechanics."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import tempfile
from types import ModuleType


QUEUE_SHA256 = "9148c09da8914034d9261c9baac4ce4d71000dae4dc5093576846168e22476ca"
MANIFEST_SCHEMA = "tft.economy-rust-shard-manifest.v1"
SUMMARY_SCHEMA = "tft.economy-rust-shard-summary.v1"
RUNNER = "rust/economy-sim/economy-shard"
SOURCES = {
    "Cargo.lock", "Cargo.toml", "src/bin/economy-shard.rs", "src/lib.rs",
    "src/profile.rs", "src/rng.rs", "src/sim.rs",
}


def load_queue(path):
    source = path.read_bytes()
    if hashlib.sha256(source).hexdigest() != QUEUE_SHA256:
        raise ValueError("expected the queue.py blob from PR #33 at 68631b5c")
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
        def __init__(self, remote, workspace, batch):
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

    return RustQueue


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queue-script", required=True, type=Path)
    parser.add_argument("--remote", default="origin")
    parser.add_argument("batch")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list")
    commands.add_parser("combine")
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
        for field in ("batch", "job", "worker", "attempt"):
            if hasattr(args, field):
                queue.ident(getattr(args, field))
        with tempfile.TemporaryDirectory(prefix="tft-rust-queue-") as tmp:
            result = rust_queue_type(queue)(args.remote, Path(tmp), args.batch).act(args)
        print(json.dumps(result, indent=2))
    except (ValueError, KeyError, TypeError, AttributeError, OSError) as error:
        parser.exit(1, f"Rust compute queue: {error}\n")


if __name__ == "__main__":
    main()
