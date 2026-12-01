"""Claim CPU jobs on a Git branch and publish compact, mergeable summaries."""

import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import uuid


REF = "refs/heads/codex/compute-queue"
ARMS = ("hold", "roll", "level_then_roll")
METRICS = ("hit", "copies", "gold", "interest", "level", "refreshes")
PAIRS = ("roll_vs_hold", "level_vs_roll")
GROUPS = {"all", *(f"pool:{s}" for s in ("open", "contested", "depleted")),
          *(f"tier:{n}" for n in range(1, 5)), *(f"level:{n}" for n in range(5, 9)),
          *(f"need:{n}" for n in range(1, 4))}


def require(valid, message):
    if not valid:
        raise ValueError(message)


def ident(value):
    require(re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", value), f"invalid ID: {value}")
    return value


def read(path):
    return json.loads(path.read_bytes())


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf8")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def now():
    return dt.datetime.now(dt.timezone.utc)


def active(job):
    return job["status"] == "leased" and dt.datetime.fromisoformat(job["lease_until"]) > now()


def git(*args, cwd=None):
    result = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if result.returncode:
        raise ValueError(result.stderr.strip() or result.stdout.strip() or "git failed")
    return result.stdout.strip()


class Queue:
    def __init__(self, remote, workspace, batch):
        self.workspace = workspace
        url = git("remote", "get-url", "--push", remote)
        if "://" not in url and ":" not in url:
            url = str(Path(url).resolve())
        self.url = url
        git("init", "-q", cwd=workspace)
        self.head = self.fetch()
        git("checkout", "-q", "--detach", self.head, cwd=workspace)
        self.root = workspace / "compute-queue" / batch
        manifest = self.root / "manifest.json"
        self.fingerprint = sha(manifest.read_bytes().rstrip(b"\n"))
        self.manifest = read(manifest)
        self.batch = batch
        self.paths = sorted((self.root / "jobs").glob("*.json"))
        self.jobs = {p.stem: read(p) for p in self.paths}
        upper = 0
        for key, job in sorted(self.jobs.items(), key=lambda item: item[1]["from"]):
            require(job["id"] == key and job["from"] == upper < job["to"], "job partition has a gap or overlap")
            upper = job["to"]
        size = self.manifest["shardSize"]
        require(upper == (self.manifest["scenarios"] + size - 1) // size, "job partition is incomplete")

    def fetch(self):
        git("fetch", "-q", "--no-tags", "--", self.url, REF, cwd=self.workspace)
        return git("rev-parse", "FETCH_HEAD", cwd=self.workspace)

    def write(self, path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
        git("add", "--", str(path.relative_to(self.workspace)), cwd=self.workspace)

    def push(self, message):
        git("-c", "user.name=TFT Compute Queue", "-c", "user.email=tft-compute@users.noreply.github.com",
            "commit", "-qm", message, cwd=self.workspace)
        commit = git("rev-parse", "HEAD", cwd=self.workspace)
        try:
            git("push", "--porcelain", "--", self.url, f"{commit}:{REF}", cwd=self.workspace)
        except ValueError as error:
            try:
                latest = self.fetch()
            except ValueError:
                raise ValueError(f"push uncertain; inspect remote before retrying {commit}") from None
            ancestor = subprocess.run(["git", "merge-base", "--is-ancestor", commit, latest], cwd=self.workspace)
            if ancestor.returncode:
                if latest != self.head:
                    raise ValueError("queue changed; inspect the current job and retry if available") from None
                raise error
        return commit

    def verify_summary(self, job, summary):
        require(set(summary) == {"schema", "fingerprint", "from", "to", "groups"} and
                summary["schema"] == "tft.economy-shard-summary.v1" and
                summary["fingerprint"] == self.fingerprint and
                (summary["from"], summary["to"]) == (job["from"], job["to"]), "wrong summary run or shard range")
        size = self.manifest["shardSize"]
        scenarios = min(job["to"] * size, self.manifest["scenarios"]) - job["from"] * size
        groups = summary["groups"]
        require(set(groups) <= GROUPS and groups["all"]["scenarios"] == scenarios, "wrong summary scenario count")
        for key, group in groups.items():
            n = group["scenarios"]
            require(set(group) == {"scenarios", "arms", "pairedHit"} and type(n) is int and 0 < n <= scenarios,
                    f"invalid group: {key}")
            trials = n * self.manifest["trials"]
            require(set(group["arms"]) == set(ARMS) and set(group["pairedHit"]) == set(PAIRS), "invalid arm or comparison")
            for metrics in group["arms"].values():
                require(set(metrics) == set(METRICS) and
                        all(type(v) is int and 0 <= v <= trials * 100 for v in metrics.values()) and
                        metrics["hit"] <= trials, "invalid metric totals")
            for pair in group["pairedHit"].values():
                require(set(pair) == {"gain", "loss"} and all(type(v) is int and v >= 0 for v in pair.values()) and
                        pair["gain"] + pair["loss"] <= trials, "invalid paired totals")
            for comparison, first, second in [("roll_vs_hold", "roll", "hold"), ("level_vs_roll", "level_then_roll", "roll")]:
                pair = group["pairedHit"][comparison]
                require(pair["gain"] - pair["loss"] == group["arms"][first]["hit"] - group["arms"][second]["hit"],
                        f"inconsistent hit totals: {key}")
        for dimension in ("pool", "tier", "level", "need"):
            segment = [v for k, v in groups.items() if k.startswith(dimension + ":")]
            overall = groups["all"]
            require(sum(v["scenarios"] for v in segment) == scenarios and
                    all(sum(v["arms"][arm][m] for v in segment) == overall["arms"][arm][m]
                        for arm in ARMS for m in METRICS) and
                    all(sum(v["pairedHit"][pair][k] for v in segment) == overall["pairedHit"][pair][k]
                        for pair in PAIRS for k in ("gain", "loss")), f"inconsistent {dimension} breakdown")

    def combine(self):
        combined = {}
        for job in self.jobs.values():
            require(job["status"] == "submitted", f"job not submitted: {job['id']}")
            receipt = read(self.root / "results" / job["id"] / f"{ident(job['attempt'])}.json")
            require((receipt["job"], receipt["worker"], receipt["attempt"]) ==
                    (job["id"], job["worker"], job["attempt"]), "receipt job or lease mismatch")
            summary = receipt["summary"]
            require(receipt["sha256"] == job["receipt_sha256"] == sha(canonical(summary)), "summary checksum mismatch")
            self.verify_summary(job, summary)
            for key, group in summary["groups"].items():
                target = combined.setdefault(key, {
                    "scenarios": 0, "arms": {arm: dict.fromkeys(METRICS, 0) for arm in ARMS},
                    "pairedHit": {p: {"gain": 0, "loss": 0} for p in PAIRS},
                })
                target["scenarios"] += group["scenarios"]
                for dimension in ("arms", "pairedHit"):
                    for name, values in group[dimension].items():
                        for metric, total in values.items():
                            target[dimension][name][metric] += total
        for group in combined.values():
            trials = group["scenarios"] * self.manifest["trials"]
            group["trialsPerArm"] = trials
            group["means"] = {arm: {metric: total / trials for metric, total in group["arms"][arm].items()} for arm in ARMS}
            group["pairedHitDifference"] = {name: (pair["gain"] - pair["loss"]) / trials
                                             for name, pair in group["pairedHit"].items()}
        return {"batch": self.batch, "fingerprint": self.fingerprint, "jobs": len(self.jobs), "groups": combined}

    def file_paths(self, job):
        name = ident(job["id"])
        file = f"{ident(job['file_slot'])}.json"
        return self.root / "file-claims" / name / file, self.root / "file-submissions" / name / file

    def describe(self, job):
        result = {**job, "claimable": job["status"] == "queued" or job["status"] == "leased" and not active(job)}
        if "file_slot" not in job:
            return result
        claim, summary = self.file_paths(job)
        result.update(mode="github-file", claim_path=str(claim.relative_to(self.workspace)),
                      summary_path=str(summary.relative_to(self.workspace)))
        if job["status"] == "queued" and claim.exists():
            result.update(claimable=False, worker=read(claim).get("worker"),
                          status="awaiting_review" if summary.exists() else "file_claimed")
        return result

    def accept_summary(self, job, path):
        require(path.stat().st_size <= 64 * 1024, "summary exceeds 64 KiB")
        summary = read(path)
        self.verify_summary(job, summary)
        if "file_slot" not in job:
            require(active(job), "lease expired during validation")
        digest = sha(canonical(summary))
        receipt = self.root / "results" / job["id"] / f"{job['attempt']}.json"
        require(not receipt.exists(), "receipt already exists")
        self.write(receipt, {"job": job["id"], "worker": job["worker"], "attempt": job["attempt"],
                             "summary": summary, "sha256": digest})
        job.update(status="submitted", lease_until=None, receipt_sha256=digest)

    def file_action(self, args, job):
        require(job["status"] == "queued", "job is no longer open")
        claim, summary = self.file_paths(job)
        if args.command == "reset-file":
            require(job["file_slot"] == args.slot, "file slot has changed")
            job["file_slot"] = uuid.uuid4().hex
            return
        require(args.command == "accept-file", "use the GitHub file claim and summary paths for this job")
        pending = read(claim)
        require(set(pending) == {"worker"}, "claim must contain exactly a worker ID")
        job.update(worker=ident(pending["worker"]), attempt=job["file_slot"])
        self.accept_summary(job, summary)

    def act(self, args):
        if args.command == "list":
            return {"batch": self.batch, "head": self.head, "jobs": [
                self.describe(job) for job in self.jobs.values()]}
        if args.command == "combine":
            return self.combine()
        job = self.jobs[args.job]
        if args.command == "inspect":
            return self.describe(job) if "file_slot" in job else job
        if "file_slot" in job:
            self.file_action(args, job)
        else:
            self.lease_action(args, job)
        self.write(self.root / "jobs" / f"{args.job}.json", job)
        commit = self.push(f"Compute {args.command} {self.batch}/{args.job}")
        return {"commit": commit, "job": job}

    def lease_action(self, args, job):
        require(args.command in {"claim", "renew", "release", "submit"}, "this job requires a lease")
        if args.command == "claim":
            require(job["status"] in {"queued", "leased"} and not active(job), "job unavailable")
            job.update(status="leased", worker=args.worker, attempt=uuid.uuid4().hex)
        else:
            require(active(job) and job["worker"] == args.worker and job["attempt"] == args.attempt,
                    "worker and attempt must hold the current live lease")
        if args.command in {"claim", "renew"}:
            require(30 <= args.seconds <= 86400, "lease must be 30–86400 seconds")
            job["lease_until"] = (now() + dt.timedelta(seconds=args.seconds)).isoformat()
        elif args.command == "release":
            job.update(status="queued", worker=None, attempt=None, lease_until=None)
        elif args.command == "submit":
            self.accept_summary(job, args.summary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--remote", default="origin")
    parser.add_argument("batch", type=ident)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    sub.add_parser("combine")
    sub.add_parser("accept-file").add_argument("job", type=ident)
    reset = sub.add_parser("reset-file")
    reset.add_argument("job", type=ident)
    reset.add_argument("slot", type=ident)
    for command in ("inspect", "claim", "renew", "release", "submit"):
        p = sub.add_parser(command)
        p.add_argument("job", type=ident)
        if command == "inspect":
            continue
        p.add_argument("worker", type=ident)
        if command != "claim":
            p.add_argument("attempt", type=ident)
        if command in {"claim", "renew"}:
            p.add_argument("--seconds", type=int, default=1800)
        if command == "submit":
            p.add_argument("summary", type=Path)
    args = parser.parse_args()
    try:
        with tempfile.TemporaryDirectory(prefix="tft-compute-") as tmp:
            result = Queue(args.remote, Path(tmp), args.batch).act(args)
        print(json.dumps(result, indent=2))
    except (ValueError, KeyError, TypeError, OSError) as error:
        parser.exit(1, f"compute queue: {error}\n")


if __name__ == "__main__":
    sys.exit(main())
