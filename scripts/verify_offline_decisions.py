"""Verify two local, committed TFT snapshots without switching branches or launching a client."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parents[1]
TEACHER = (
    "scripts/test_teacher_replay_offline.py", "scripts/test_hud_availability.py",
    "scripts/test_benchmark_hud_timing.py", "tft-sim/tests/test_teacher_context.py",
    "tft-sim/tests/test_teacher_vod_compare.py", "tft-sim/tests/test_teacher_critic.py",
    "tft-sim/tests/test_distillation_cache.py", "tft-sim/tests/test_replay_hud_purchase.py",
    "tft-sim/tests/test_plan_hud_sequence.py",
)
RECOVERY = ("scripts/test_runner_recovery_offline.py",)
WINDOWS = ("scripts/test_window_student.py", "scripts/test_live_normal_runner.py")
# Only reuse the two Windows suites for the known, reviewed common source tree.
# Any further changes outside this allowlist force two separate runs.
BASE = "63413b5015b1d0842c3b81bbd7ac83aadd7920e7"
PRIVATE = {
    "docs/handoffs/orchestrator-chat.md", "docs/technical-decisions.md",
    "docs/handoffs/teacher-replay-offline.md", "docs/handoffs/runner-input-1212.md",
    "scripts/verify_offline_decisions.py", "scripts/test_verify_offline_decisions.py",
    "docs/agents/offline-decision-workflow.md",
    "scripts/synthetic_hud_log_timing.py", "scripts/test_synthetic_hud_log_timing.py",
    "scripts/verify_recovery_synthetic.py", "scripts/verify_recovery_formulas.py",
    "docs/handoffs/runner-recovery-formula-review.md",
}
PATHS = ("scripts", "tools/swarm-factory", "tools/windows-coach", "packages/local-vision",
         "packages/hud-ocr", "tft-sim/src", "tft-sim/scripts")


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT).decode().strip()


def commit(ref):
    return git("rev-parse", "--verify", "--end-of-options", ref + "^{commit}")


def changes(old, new):
    return set(git("diff", "--no-renames", "--name-only", "-z", old, new).strip("\0").split("\0")) - {""}


def shared_windows(teacher, recovery):
    # At these two base revisions we verified the differing files were only
    # offline modules, their specs, handoffs and the unrelated VOD queue.
    # In particular, do not ignore common runner edits or future import changes.
    original_recovery = "c133ba8ca7c4182f232abba220479173db3cc6ed"
    try:
        return (changes(BASE, teacher) <= PRIVATE and
                changes(original_recovery, recovery) <= PRIVATE)
    except subprocess.CalledProcessError:
        return False  # shallow checkout, do not infer equivalence


def jobs(shared):
    work = {"teacher": ("teacher", TEACHER), "recovery": ("recovery", RECOVERY)}
    for side in (("teacher",) if shared else ("teacher", "recovery")):
        for test in WINDOWS:
            work[side + "-" + Path(test).stem] = (side, (test,))
    return work


def extract(sha, dest):
    archive = dest.with_suffix(".zip")
    git("archive", "--format=zip", "-o", str(archive), sha)
    with zipfile.ZipFile(archive) as z:
        z.extractall(dest)


def verdict(xml, returncode):
    if not xml.exists():
        return {"ok": False, "error": "pytest did not write its report", "returncode": returncode}
    suite = ET.parse(xml)
    cases = suite.findall(".//testcase")
    skipped = sum(c.find("skipped") is not None for c in cases)
    failed = sum(c.find("failure") is not None or c.find("error") is not None for c in cases)
    return dict(ok=bool(cases) and not (returncode or skipped or failed), returncode=returncode,
                passed=len(cases) - failed - skipped, failed=failed, skipped=skipped)


def run(name, side, tests, tmp, env):
    root = tmp / side
    if name == "teacher":
        additions = ("scripts/test_synthetic_hud_log_timing.py", "scripts/test_verify_offline_decisions.py")
        tests = (*tests, *(test for test in additions if (root / test).exists()))
    xml = tmp / (name + ".xml")
    paths = [str(root / p) for p in PATHS] + [env["TFT_GOAT_SRC"]]
    cmd = [sys.executable, "-B", "-m", "pytest", "-p", "no:cacheprovider",
           "-q", "-rs", "--tb=short", "--junitxml", str(xml), *tests]
    start = perf_counter()
    try:
        proc = subprocess.run(cmd, cwd=root, env=dict(env, PYTHONPATH=os.pathsep.join(paths)),
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=180)
    except subprocess.TimeoutExpired:
        return dict(ok=False, side=side, error="timeout", seconds=round(perf_counter() - start, 3))
    result = verdict(xml, proc.returncode)
    output = proc.stdout.decode("utf-8", "replace")
    if not result["ok"]:
        print(name, output[-3000:], file=sys.stderr)
    subs = re.search(r"(\d+) subtests? passed", output)
    return dict(result, side=side, tests=tests, seconds=round(perf_counter() - start, 3),
                subtests=int(subs[1]) if subs else 0)


def verify(teacher, recovery, serial=False):
    start = perf_counter()
    env = dict(os.environ, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1", PYTEST_ADDOPTS="",
               OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1")
    for var in ("TFT_HUD_CHECKPOINT", "TFT_GOAT_SRC"):
        if not env.get(var):
            raise ValueError("missing " + var)
        env[var] = str(Path(env[var]).resolve(strict=True))
    if not (Path(env["TFT_GOAT_SRC"]) / "tft_goat").is_dir():
        raise ValueError("TFT_GOAT_SRC must contain tft_goat")
    weights = sha256(Path(env["TFT_HUD_CHECKPOINT"]).read_bytes()).hexdigest()
    snapshots = {"teacher": commit(teacher), "recovery": commit(recovery)}
    shared = not serial and shared_windows(**snapshots)
    schedule = jobs(shared)
    with TemporaryDirectory(prefix="tft-verify-") as path:
        tmp = Path(path)
        with ThreadPoolExecutor(max_workers=1 if serial else 4) as pool:
            copies = [pool.submit(extract, sha, tmp / side) for side, sha in snapshots.items()]
            for task in copies:
                task.result()
            futures = {n: pool.submit(run, n, side, tests, tmp, env)
                       for n, (side, tests) in schedule.items()}
            results = {k: v.result() for k, v in futures.items()}
    return dict(schema="tft.offline.verification.v1", snapshots=snapshots,
                checkpoint_sha256=weights, serial=serial, shared_windows=shared,
                ok=all(r["ok"] for r in results.values()), seconds=round(perf_counter() - start, 3),
                suites=results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--teacher", default="HEAD")
    parser.add_argument("--recovery", required=True)
    parser.add_argument("--serial", action="store_true", help="baseline with both Windows runs")
    parser.add_argument("--report", type=Path, help="new JSON file outside the checkout")
    args = parser.parse_args()
    if args.report and (args.report.resolve().is_relative_to(ROOT) or args.report.exists()):
        parser.error("use a new output path outside this checkout")
    result = verify(args.teacher, args.recovery, args.serial)
    body = json.dumps(result, indent=2, sort_keys=True)
    if args.report:
        with args.report.open("x", encoding="utf-8", newline="\n") as out:
            out.write(body + "\n")
    print(body)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
