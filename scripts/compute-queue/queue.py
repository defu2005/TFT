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


def legacy_partition_error(jobs, manifest):
    """Same partition walk `Queue` used before audit existed.

    Returns the historical error text, or None when the jobs tile
    `[0, ceil(scenarios / shardSize))` without gaps or overlaps.
    """
    upper = 0
    for key, job in sorted(jobs.items(), key=lambda item: item[1]["from"]):
        if not (job["id"] == key and job["from"] == upper < job["to"]):
            return "job partition has a gap or overlap"
        upper = job["to"]
    size = manifest["shardSize"]
    if upper != (manifest["scenarios"] + size - 1) // size:
        return "job partition is incomplete"
    return None


def describe_ranges(jobs, manifest):
    """Read-only range report. Coverage math lives here once; audit prints it
    and the strict queue path still rejects `legacy_partition_error`."""
    legacy = legacy_partition_error(jobs, manifest)
    size = manifest["shardSize"]
    expected = (manifest["scenarios"] + size - 1) // size
    id_mismatches = []
    invalid_ranges = []
    outside = []
    valid = []
    for key, job in sorted(jobs.items(), key=lambda item: item[1]["from"]):
        if job.get("id") != key:
            id_mismatches.append({"job": key, "id": job.get("id")})
        start, end = job["from"], job["to"]
        if type(start) is not int or type(end) is not int or not start < end:
            invalid_ranges.append({"job": key, "from": start, "to": end})
            continue
        if start < 0 or end > expected:
            outside.append({"job": key, "from": start, "to": end, "manifest_to": expected})
        valid.append((start, end, key))
    valid.sort(key=lambda item: (item[0], item[1], item[2]))
    overlapping = []
    for index, (left, right, left_id) in enumerate(valid):
        for other_left, other_right, other_id in valid[index + 1:]:
            if other_left >= right:
                break
            overlapping.append({
                "from": max(left, other_left),
                "to": min(right, other_right),
                "jobs": sorted((left_id, other_id)),
            })
    covered = []
    for start, end, key in valid:
        clipped_start, clipped_end = max(start, 0), min(end, expected)
        if clipped_start < clipped_end:
            covered.append((clipped_start, clipped_end, key))
    covered.sort()
    cursor = 0
    missing = []
    for start, end, _key in covered:
        if start > cursor:
            missing.append({"from": cursor, "to": start})
        if end > cursor:
            cursor = end
    if cursor < expected:
        missing.append({"from": cursor, "to": expected})
    id_mismatches.sort(key=lambda item: item["job"])
    invalid_ranges.sort(key=lambda item: item["job"])
    outside.sort(key=lambda item: (item["from"], item["to"], item["job"]))
    overlapping.sort(key=lambda item: (item["from"], item["to"], item["jobs"]))
    return {
        "expected_to": expected,
        "legacy_error": legacy,
        "missing_ranges": missing,
        "overlapping_ranges": overlapping,
        "out_of_manifest": outside,
        "id_mismatches": id_mismatches,
        "invalid_ranges": invalid_ranges,
    }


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
    def __init__(self, remote, workspace, batch, strict_partition=True):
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
        partition_error = legacy_partition_error(self.jobs, self.manifest)
        if strict_partition and partition_error:
            raise ValueError(partition_error)
        self.range_report = describe_ranges(self.jobs, self.manifest)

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

    def summary_binding_faults(self, job, summary):
        keys_ok = set(summary) == {"schema", "fingerprint", "from", "to", "groups"}
        faults = []
        if not keys_ok or summary["schema"] != "tft.economy-shard-summary.v1":
            faults.append("schema")
        if not keys_ok:
            if isinstance(summary, dict) and summary.get("fingerprint") != self.fingerprint and "fingerprint" in summary:
                faults.append("fingerprint")
            if isinstance(summary, dict) and "from" in summary and "to" in summary and (
                    summary["from"], summary["to"]) != (job["from"], job["to"]):
                faults.append("range")
            return faults
        if summary["fingerprint"] != self.fingerprint:
            faults.append("fingerprint")
        if (summary["from"], summary["to"]) != (job["from"], job["to"]):
            faults.append("range")
        return faults

    def verify_summary(self, job, summary):
        require(not self.summary_binding_faults(job, summary), "wrong summary run or shard range")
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

    def receipt_path(self, job):
        return self.root / "results" / job["id"] / f"{ident(job['attempt'])}.json"

    def read_receipt(self, job):
        require(job["status"] == "submitted", f"job not submitted: {job['id']}")
        receipt = read(self.receipt_path(job))
        require((receipt["job"], receipt["worker"], receipt["attempt"]) ==
                (job["id"], job["worker"], job["attempt"]), "receipt job or lease mismatch")
        summary = receipt["summary"]
        require(receipt["sha256"] == job["receipt_sha256"] == sha(canonical(summary)), "summary checksum mismatch")
        self.verify_summary(job, summary)
        return summary

    def classify_receipt_error(self, job, detail):
        if detail == "summary checksum mismatch":
            return ["checksum"]
        if detail == "receipt job or lease mismatch":
            return ["lease"]
        if detail.startswith("invalid ID:"):
            return ["receipt"]
        if detail == "wrong summary run or shard range":
            try:
                faults = self.summary_binding_faults(job, read(self.receipt_path(job))["summary"])
            except (OSError, ValueError, KeyError, TypeError):
                faults = []
            return faults or ["schema"]
        if detail.startswith("job not submitted:"):
            return ["missing"]
        return ["summary"]

    def audit_receipt(self, job):
        job_id = job.get("id")
        try:
            return self.read_receipt(job), None
        except FileNotFoundError:
            return None, {"job": job_id, "codes": ["receipt"], "detail": "missing receipt"}
        except json.JSONDecodeError as error:
            return None, {"job": job_id, "codes": ["receipt"], "detail": error.msg}
        except OSError as error:
            return None, {"job": job_id, "codes": ["receipt"], "detail": error.strerror or "receipt unreadable"}
        except (KeyError, TypeError, ValueError) as error:
            detail = str(error)
            try:
                codes = self.classify_receipt_error(job, detail)
            except (OSError, ValueError, KeyError, TypeError):
                codes = ["receipt"]
            return None, {"job": job_id, "codes": codes, "detail": detail}

    def audit(self):
        ranges = self.range_report
        missing_jobs = []
        bad_receipts = []
        samples = 0
        for key in sorted(self.jobs):
            job = self.jobs[key]
            if job.get("status") != "submitted":
                missing_jobs.append({
                    "id": job.get("id", key),
                    "from": job.get("from"),
                    "to": job.get("to"),
                    "status": job.get("status"),
                })
                continue
            summary, problem = self.audit_receipt(job)
            if problem:
                bad_receipts.append(problem)
                continue
            samples += summary["groups"]["all"]["scenarios"]
        missing_jobs.sort(key=lambda item: (item["from"] if type(item["from"]) is int else 1 << 30, str(item["id"])))
        bad_receipts.sort(key=lambda item: item["job"])
        problems = bool(
            missing_jobs or bad_receipts or ranges["missing_ranges"] or ranges["overlapping_ranges"]
            or ranges["out_of_manifest"] or ranges["id_mismatches"] or ranges["invalid_ranges"]
            or ranges["legacy_error"]
        )
        return {
            "batch": self.batch,
            "fingerprint": self.fingerprint,
            "ok": not problems,
            "samples_checked": samples,
            "missing_jobs": missing_jobs,
            "missing_ranges": ranges["missing_ranges"],
            "overlapping_ranges": ranges["overlapping_ranges"],
            "out_of_manifest": ranges["out_of_manifest"],
            "bad_receipts": bad_receipts,
            "id_mismatches": ranges["id_mismatches"],
            "invalid_ranges": ranges["invalid_ranges"],
        }

    def combine(self):
        combined = {}
        for job in self.jobs.values():
            summary = self.read_receipt(job)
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
        if args.command == "audit":
            return self.audit()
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
    sub.add_parser("audit")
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
            result = Queue(args.remote, Path(tmp), args.batch, strict_partition=args.command != "audit").act(args)
        print(json.dumps(result, indent=2))
    except (ValueError, KeyError, TypeError, OSError) as error:
        parser.exit(1, f"compute queue: {error}\n")


if __name__ == "__main__":
    sys.exit(main())
