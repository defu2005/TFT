"""Claim, submit, and combine one synthetic range on a temporary remote.

The manifest and summary come from the Node runner in this tree. Historical
batches, receipts, and claim files are not read and are not created here.
"""

import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
QUEUE = ROOT / "scripts" / "compute-queue" / "queue.py"
BATCH = "smoke-mini"
WORKER = "smoke-worker"


def git(cwd, *args):
    result = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip() or "git failed")
    return result.stdout.strip()


def run(cmd, cwd):
    result = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(
            f"{' '.join(cmd)} failed\n{result.stderr.strip()}\n{result.stdout.strip()}"
        )
    return result


def queue_cmd(client, *args):
    result = run([sys.executable, str(QUEUE), "--remote", "queue", BATCH, *args], client)
    return json.loads(result.stdout)


def main():
    with tempfile.TemporaryDirectory(prefix="tft-queue-smoke-") as tmp_name:
        tmp = Path(tmp_name)
        run_dir = tmp / "run"
        run_dir.mkdir()
        run(
            [
                "node", "scripts/economy-pilot/run.js", "init", str(run_dir),
                "--scenarios", "4", "--trials", "1", "--shard-size", "2", "--seed", "20261203",
            ],
            ROOT,
        )
        run(["node", "scripts/economy-pilot/run.js", "run", str(run_dir), "--workers", "1"], ROOT)
        summarized = run(
            [
                "node", "scripts/economy-pilot/run.js", "summarize", str(run_dir),
                "--from", "0", "--to", "2",
            ],
            ROOT,
        )
        summary = json.loads(summarized.stdout)
        summary_path = tmp / "summary.json"
        summary_path.write_text(summarized.stdout if summarized.stdout.endswith("\n") else summarized.stdout + "\n", encoding="utf8")
        manifest_bytes = (run_dir / "manifest.json").read_bytes()
        fingerprint = hashlib.sha256(manifest_bytes.rstrip(b"\n")).hexdigest()
        if summary["schema"] != "tft.economy-shard-summary.v1" or summary["fingerprint"] != fingerprint:
            raise RuntimeError("runner summary fingerprint does not match the queue manifest contract")
        if summary["groups"]["all"]["scenarios"] != 4:
            raise RuntimeError("runner summary did not cover 4 scenarios")

        src = tmp / "src"
        src.mkdir()
        git(src, "init", "-q")
        git(src, "config", "user.email", "smoke@example.com")
        git(src, "config", "user.name", "TFT Smoke")
        batch = src / "compute-queue" / BATCH
        (batch / "jobs").mkdir(parents=True)
        (batch / "manifest.json").write_bytes(manifest_bytes)
        job = {"id": "smoke-01", "from": 0, "to": 2, "status": "queued"}
        (batch / "jobs" / "smoke-01.json").write_text(json.dumps(job, indent=2) + "\n", encoding="utf8")
        git(src, "add", "--", "compute-queue")
        git(src, "commit", "-qm", "synthetic smoke fixture")
        git(src, "branch", "-M", "codex/compute-queue")
        bare = tmp / "bare.git"
        git(tmp, "clone", "--bare", "-q", str(src), str(bare))
        client = tmp / "client"
        git(tmp, "init", "-q", str(client))
        git(client, "remote", "add", "queue", str(bare))

        listed = queue_cmd(client, "list")
        if listed["jobs"][0]["status"] != "queued" or not listed["jobs"][0]["claimable"]:
            raise RuntimeError("queued job was not claimable")
        claimed = queue_cmd(client, "claim", "smoke-01", WORKER, "--seconds", "120")
        attempt = claimed["job"]["attempt"]
        if claimed["job"]["status"] != "leased" or not attempt:
            raise RuntimeError("claim did not return a live lease")
        submitted = queue_cmd(client, "submit", "smoke-01", WORKER, attempt, str(summary_path))
        if submitted["job"]["status"] != "submitted" or submitted["job"]["receipt_sha256"] is None:
            raise RuntimeError("submit did not record a receipt")
        combined = queue_cmd(client, "combine")
        group = combined["groups"]["all"]
        if combined["batch"] != BATCH or combined["fingerprint"] != fingerprint or combined["jobs"] != 1:
            raise RuntimeError("combine did not preserve the batch contract")
        if group["scenarios"] != 4 or group["trialsPerArm"] != 4:
            raise RuntimeError("combine scenario or trial totals changed")
        head = git(bare, "rev-parse", "refs/heads/codex/compute-queue")
        print(json.dumps({
            "ok": True,
            "remote": "temporary",
            "batch": BATCH,
            "head": head,
            "jobs": combined["jobs"],
            "scenarios": group["scenarios"],
            "trialsPerArm": group["trialsPerArm"],
            "fingerprint": combined["fingerprint"],
        }, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, subprocess.CalledProcessError, json.JSONDecodeError, OSError, KeyError) as error:
        sys.stderr.write(f"compute queue smoke: {error}\n")
        sys.exit(1)
