#!/usr/bin/env python3
"""Dispatch swarm jobs to configured Codex Cloud seats and collect receipts."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

SEATS = tuple([f"B{i}" for i in range(1, 6)] + [f"P{i}" for i in range(1, 3)])
PINNED_MODEL = "gpt-6-luna"
SAFE_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
SEALED_RE = re.compile(r"holdout[\W_]*sealed|sealed[\W_]*holdout", re.I)


def reject_sealed(value: Any, label: str = "input") -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            reject_sealed(key, label)
            reject_sealed(item, label)
    elif isinstance(value, (list, tuple)):
        for item in value:
            reject_sealed(item, label)
    elif value is not None and SEALED_RE.search(str(value)):
        raise ValueError(f"{label} contains forbidden holdout-sealed reference")


def reject_sealed_path(path: Path | None, label: str = "path") -> None:
    if path is None:
        return
    reject_sealed(str(path), label)
    try:
        resolved = path.resolve()
    except OSError:
        resolved = path
    reject_sealed(str(resolved), label)


def default_state_path() -> Path:
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_DATA_HOME")
    return (
        Path(base) / "tft-factory" / "fleet-state.json"
        if base
        else Path.home() / ".local" / "share" / "tft-factory" / "fleet-state.json"
    )


def _resolve_codex_cmd(cmd_head: str) -> list[str]:
    if cmd_head != "codex":
        return [cmd_head]
    codex_cmd = shutil.which("codex.cmd")
    node_exe = shutil.which("node")
    if codex_cmd and node_exe:
        codex_js = Path(codex_cmd).resolve().parent / "node_modules" / "@openai" / "codex" / "bin" / "codex.js"
        if codex_js.exists():
            return [node_exe, str(codex_js)]
    exe = shutil.which("codex.exe") or shutil.which("codex")
    if exe and not exe.lower().endswith((".cmd", ".bat")):
        return [exe]
    raise ValueError("Safe direct codex executable/node entrypoint not found (refusing unsafe .cmd shell invocation)")


def _default_runner(args: list[str], env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    child_env = os.environ.copy()
    if env:
        child_env.update(env)
    resolved_args = [*_resolve_codex_cmd(args[0]), *args[1:]] if args else args
    return subprocess.run(resolved_args, capture_output=True, text=True, check=False, env=child_env)


def _run(runner: Callable[..., Any], args: list[str], env: dict[str, str] | None = None) -> tuple[int, str, str]:
    try:
        result = runner(args, env=env) if env is not None else runner(args)
    except TypeError:
        result = runner(args)
    if isinstance(result, str):
        return 0, result, ""
    if isinstance(result, tuple):
        return (
            int(result[0]),
            str(result[1]) if len(result) > 1 else "",
            str(result[2]) if len(result) > 2 else "",
        )
    return int(getattr(result, "returncode", 0)), str(getattr(result, "stdout", "")), str(getattr(result, "stderr", ""))


def _atomic_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(obj, stream, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _read_json(path: Path, default: Any, check_sealed: bool = True) -> Any:
    if not path.exists():
        return default
    obj = json.loads(path.read_text(encoding="utf-8"))
    if check_sealed:
        reject_sealed(obj, str(path))
    return obj


def _active_state_config(state: Any) -> Any:
    if not isinstance(state, dict):
        return state
    return {"seats": state.get("seats"), "default_env": state.get("default_env")}


def validate_model(model: str) -> str:
    if not isinstance(model, str) or not model:
        raise ValueError("model must be a non-empty string")
    if "astra" in model.lower() or "pro" in model.lower():
        raise ValueError("Astra/Pro models are forbidden")
    if re.search(r"[\"'\\\s\x00-\x1f]", model):
        raise ValueError("model contains unsafe characters")
    reject_sealed(model, "model")
    return model


def probe_envs(state: dict[str, Any], seats_root: Path, runner: Callable[..., Any]) -> dict[str, Any]:
    reject_sealed(_active_state_config(state), "fleet state config")
    reject_sealed_path(seats_root, "seats_root")
    default_env = state.get("default_env")
    result: dict[str, Any] = {"schema": "tft.swarm.probe.v1", "seats": []}
    for seat in SEATS:
        seat_state = state.get("seats", {}).get(seat, {})
        env = seat_state.get("env_id") or seat_state.get("default_env") or default_env
        home = seats_root / seat
        env_ok = bool(env and isinstance(env, str))
        code, stdout, stderr = _run(
            runner,
            ["codex", "cloud", "list", "--json", "--limit", "5", "--config", f"model={PINNED_MODEL}"],
            {"CODEX_HOME": str(home)},
        )
        ready = code == 0
        result["seats"].append(
            {
                "seat": seat,
                "codex_home": str(home),
                "ready": ready,
                "env_configured": env_ok,
                "env_id": env if env_ok else None,
                "status": "READY" if ready and env_ok else "NEEDS_ENV_BINDING" if ready else "UNAVAILABLE",
                "detail": stderr.strip() or ("" if ready else stdout.strip()),
            }
        )
    return result


def _task_id(stdout: str) -> str | None:
    candidate: str | None = None
    try:
        data = json.loads(stdout)
        if isinstance(data, dict):
            for key in ("task_id", "id", "taskId"):
                val = data.get(key)
                if isinstance(val, str) and val:
                    candidate = val
                    break
    except json.JSONDecodeError:
        pass
    if candidate is None:
        match = re.search(r"(?:task(?:_id)?|id)\s*[:=]\s*([A-Za-z0-9_-]+)", stdout, re.I)
        candidate = match.group(1) if match else None
    if candidate and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}", candidate):
        return candidate
    return None


def _validate_cli_token(value: str, label: str) -> str:
    if not isinstance(value, str) or not value or value.startswith("-") or re.search(r"[\s\x00-\x1f]", value):
        raise ValueError(f"{label} must be a non-empty token without leading '-' or whitespace")
    return value


def _quota_error(text: str) -> bool:
    return bool(re.search(r"\b429\b|rate.?limit|usage.?limit|quota", text, re.I))


def _validate_batch_id(batch_id: Any) -> str:
    if not isinstance(batch_id, str) or not SAFE_NAME_RE.fullmatch(batch_id):
        raise ValueError("batch_id must be a safe path component")
    return batch_id


def _validate_job_path(manifest: dict[str, Any], job: dict[str, Any]) -> str:
    batch_id = _validate_batch_id(manifest.get("batch_id"))
    if not isinstance(job, dict):
        raise ValueError("job entry must be an object")
    job_id = job.get("job_id")
    if not isinstance(job_id, str) or not SAFE_NAME_RE.fullmatch(job_id):
        raise ValueError("job_id must be a safe path component")
    expected = f"swarm-inbox/{batch_id}/{job_id}.json"
    if job.get("output_relpath") != expected:
        raise ValueError(f"unsafe or mismatched output_relpath for {job_id}")
    return expected


def _is_cooling(state: dict[str, Any], seat: str, now: float) -> bool:
    return float(state.get("seats", {}).get(seat, {}).get("cooldown_until", 0) or 0) > now


def _diff_receipts(diff: str, expected_relpath: str) -> str | None:
    lines = diff.splitlines()
    chunks: dict[str, list[str]] = {}
    current: str | None = None
    for line in lines:
        if line.startswith("+++ b/"):
            current = line[6:]
            chunks[current] = []
        elif line.startswith("diff --git "):
            current = None
        elif current is not None and line.startswith("+") and not line.startswith("+++"):
            chunks[current].append(line[1:])
    for path, content in chunks.items():
        normalized = path.replace("\\", "/")
        if normalized.startswith("./"):
            normalized = normalized[2:]
        if normalized == expected_relpath:
            return "\n".join(content).strip()
    return None


def _status_failed(stdout: str) -> str | None:
    text = stdout.strip()
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            st = str(data.get("status", "")).lower()
            if st in ("failed", "error", "cancelled", "canceled"):
                return f"cloud task status={st}"
    except json.JSONDecodeError:
        if re.search(r"\b(failed|cancelled|canceled)\b", text, re.I):
            return f"cloud task status reported failure: {text[:200]}"
    return None


def collect(
    manifest: dict[str, Any],
    ledger: dict[str, Any],
    ledger_path: Path,
    inbox_dir: Path,
    runner: Callable[..., Any],
    seats_root: Path | None = None,
) -> dict[str, Any]:
    reject_sealed_path(ledger_path, "ledger path")
    reject_sealed_path(inbox_dir, "inbox path")
    reject_sealed_path(seats_root, "seats_root")
    reject_sealed({"manifest": manifest, "ledger": ledger}, "collection input")
    if not isinstance(manifest, dict) or manifest.get("schema") != "tft.swarm.batch.v1":
        raise ValueError("invalid batch manifest")
    if not isinstance(ledger, dict) or not isinstance(ledger.get("jobs", {}), dict):
        raise ValueError("ledger must be a JSON object with a jobs map")
    if manifest.get("evidence_kind") not in ("real", "synthetic"):
        raise ValueError("manifest evidence_kind must be 'real' or 'synthetic'")
    batch_id = _validate_batch_id(manifest.get("batch_id"))
    raw_jobs = manifest.get("jobs")
    if not isinstance(raw_jobs, list):
        raise ValueError("manifest jobs must be a list")
    jobs = {j["job_id"]: j for j in raw_jobs if isinstance(j, dict) and "job_id" in j}
    for job in raw_jobs:
        _validate_job_path(manifest, job)

    batch_inbox = inbox_dir / batch_id
    batch_inbox.mkdir(parents=True, exist_ok=True)
    for job_id, entry in ledger.get("jobs", {}).items():
        if job_id not in jobs or not isinstance(entry, dict) or entry.get("status") != "dispatched" or not entry.get("task_id"):
            continue
        task_id = str(entry["task_id"])
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}", task_id):
            entry["collect_error"] = "invalid stored task_id"
            continue
        job = jobs[job_id]
        expected_relpath = _validate_job_path(manifest, job)
        codex_home = entry.get("codex_home") or (
            str(seats_root / entry["seat"]) if seats_root and entry.get("seat") else None
        )
        run_env = {"CODEX_HOME": str(codex_home)} if codex_home else None
        for command in ("status", "diff"):
            code, stdout, stderr = _run(runner, ["codex", "cloud", command, "--", task_id], run_env)
            if code:
                entry["collect_error"] = (stderr or stdout).strip()
                break
            if command == "status":
                status_err = _status_failed(stdout)
                if status_err:
                    entry["collect_error"] = status_err
                    break
            if command == "diff":
                content = _diff_receipts(stdout, expected_relpath)
                if content is None:
                    entry["collect_error"] = "expected receipt not found in cloud diff"
                    break
                try:
                    receipt = json.loads(content)
                    if not isinstance(receipt, dict):
                        raise ValueError("receipt must be a JSON object")
                    reject_sealed(receipt, "collected receipt")
                    if (
                        receipt.get("schema") != "tft.swarm.receipt.v1"
                        or receipt.get("job_id") != job_id
                        or receipt.get("batch_id") != batch_id
                        or receipt.get("evidence_kind") != manifest.get("evidence_kind")
                    ):
                        raise ValueError("receipt schema or identity mismatch")
                except (json.JSONDecodeError, ValueError) as exc:
                    entry["collect_error"] = str(exc)
                    break
                target = batch_inbox / f"{job_id}.json"
                _atomic_json(target, receipt)
                entry.update(
                    status="collected",
                    collected_at=datetime.now(timezone.utc).isoformat(),
                    inbox_path=str(target),
                )
                entry.pop("collect_error", None)
                break
        _atomic_json(ledger_path, ledger)
    return ledger


def _inbox_exists(inbox_dir: Path | None, batch_id: str, job_id: Any) -> bool:
    if not inbox_dir or not isinstance(job_id, str):
        return False
    return (inbox_dir / batch_id / f"{job_id}.json").exists() or (inbox_dir / f"{job_id}.json").exists()


def dispatch(
    manifest: dict[str, Any],
    ledger: dict[str, Any],
    ledger_path: Path,
    state: dict[str, Any],
    seats_root: Path,
    inbox_dir: Path | None,
    wave_size: int = 20,
    max_shards: int | None = None,
    branch: str = "master",
    dry_run: bool = False,
    model: str = PINNED_MODEL,
    runner: Callable[..., Any] = _default_runner,
    now_fn: Callable[[], float] = time.time,
    run_codex_fn: Callable[..., Any] | None = None,
    state_path: Path | None = None,
) -> dict[str, Any]:
    if run_codex_fn is not None:
        runner = run_codex_fn
    validate_model(model)
    reject_sealed_path(ledger_path, "ledger path")
    reject_sealed_path(inbox_dir, "inbox path")
    reject_sealed_path(seats_root, "seats_root")
    reject_sealed(
        {"manifest": manifest, "branch": branch, "ledger": ledger, "state": _active_state_config(state)},
        "dispatch input",
    )
    if not isinstance(manifest, dict) or manifest.get("schema") != "tft.swarm.batch.v1":
        raise ValueError("invalid batch manifest")
    if not isinstance(state, dict) or not isinstance(ledger, dict):
        raise ValueError("state and ledger must be JSON objects")
    _validate_cli_token(branch, "branch")
    batch_id = _validate_batch_id(manifest.get("batch_id"))
    jobs = manifest.get("jobs")
    if not isinstance(jobs, list):
        raise ValueError("manifest jobs must be a list")
    prompts_raw = manifest.get("prompts", [])
    if prompts_raw is None:
        prompts_raw = []
    if not isinstance(prompts_raw, list):
        raise ValueError("manifest prompts must be a list")
    for job in jobs:
        _validate_job_path(manifest, job)
    if wave_size < 1:
        raise ValueError("wave-size must be positive")
    if max_shards is not None and max_shards < 1:
        raise ValueError("max-shards must be positive")

    existing = ledger.setdefault("jobs", {})
    eligible = [
        job
        for job in jobs
        if existing.get(job.get("job_id"), {}).get("status") not in ("collected", "dispatched")
        and not _inbox_exists(inbox_dir, batch_id, job.get("job_id"))
    ]
    if max_shards is not None:
        eligible = eligible[:max_shards]

    seats_map = state.setdefault("seats", {})
    default_env = state.get("default_env")
    dispatch_counts = {
        seat: sum(
            1
            for row in existing.values()
            if row.get("seat") == seat and row.get("status") in ("dispatched", "collected")
        )
        for seat in SEATS
    }
    prompts_by_id = {
        p["job_id"]: p["prompt"]
        for p in prompts_raw
        if isinstance(p, dict) and isinstance(p.get("job_id"), str) and isinstance(p.get("prompt"), str)
    }

    for wave_start in range(0, len(eligible), wave_size):
        wave = eligible[wave_start : wave_start + wave_size]
        cooldown_updated = False
        for job in wave:
            now = now_fn()
            available = [
                seat
                for seat in SEATS
                if not _is_cooling(state, seat, now)
                and (seats_map.get(seat, {}).get("env_id") or seats_map.get(seat, {}).get("default_env") or default_env)
            ]
            if not available:
                existing[job["job_id"]] = {"status": "pending", "reason": "no configured non-cooling seat"}
                continue
            seat = min(available, key=lambda s: (dispatch_counts[s], (SEATS.index(s) - wave_start) % len(SEATS)))
            seat_info = seats_map.setdefault(seat, {})
            env = _validate_cli_token(str(seat_info.get("env_id") or seat_info.get("default_env") or default_env), "env_id")
            seat_home = seats_root / seat
            prompt = prompts_by_id.get(
                job["job_id"], f"Write only {job['output_relpath']} with a tft.swarm.receipt.v1 receipt."
            )
            command = [
                "codex",
                "cloud",
                "exec",
                "--env",
                str(env),
                "--branch",
                branch,
                "-c",
                f'model="{model}"',
                "--",
                prompt,
            ]
            row: dict[str, Any] = {
                "status": "dry-run" if dry_run else "dispatched",
                "seat": seat,
                "env_id": env,
                "codex_home": str(seat_home),
                "model": model,
                "command": command,
                "dispatched_at": datetime.now(timezone.utc).isoformat(),
            }
            if not dry_run:
                code, stdout, stderr = _run(runner, command, {"CODEX_HOME": str(seat_home)})
                message = stdout + "\n" + stderr
                if code != 0 and _quota_error(message):
                    cooldown = float(seat_info.get("cooldown_seconds", 300))
                    seat_info["cooldown_until"] = now + cooldown
                    cooldown_updated = True
                    row.update(
                        status="quota-cooldown",
                        error=message.strip()[-1000:],
                        cooldown_until=seat_info["cooldown_until"],
                    )
                elif code:
                    row.update(status="failed", error=message.strip()[-1000:])
                else:
                    row["task_id"] = _task_id(stdout)
                    if not row["task_id"]:
                        row.update(status="failed", error="failed to parse task_id from cloud exec output")
            existing[job["job_id"]] = row
            if dry_run or row["status"] in ("dispatched", "collected"):
                dispatch_counts[seat] += 1
        if not dry_run:
            _atomic_json(ledger_path, ledger)
            if cooldown_updated and state_path is not None:
                _atomic_json(state_path, state)
    return ledger


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--manifest", type=Path)
    p.add_argument("--ledger", type=Path)
    p.add_argument("--inbox-dir", type=Path)
    p.add_argument("--wave-size", type=int, default=20)
    p.add_argument("--max-shards", type=int)
    p.add_argument("--branch", default="master")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--collect", action="store_true")
    p.add_argument("--probe-envs", action="store_true")
    p.add_argument("--state-file", type=Path, default=default_state_path())
    p.add_argument("--seats-root", type=Path, default=Path.home() / ".codex-seats")
    p.add_argument("--model", default=PINNED_MODEL)
    a = p.parse_args(argv)
    try:
        validate_model(a.model)
        reject_sealed_path(a.manifest, "manifest path")
        reject_sealed_path(a.ledger, "ledger path")
        reject_sealed_path(a.inbox_dir, "inbox path")
        reject_sealed_path(a.state_file, "state file path")
        reject_sealed_path(a.seats_root, "seats root path")
        state = _read_json(a.state_file, {"seats": {}}, check_sealed=False)
        if not isinstance(state, dict):
            raise ValueError("fleet state must be a JSON object")
        reject_sealed(_active_state_config(state), "fleet state config")
        if a.probe_envs:
            print(json.dumps(probe_envs(state, a.seats_root, _default_runner), indent=2))
            return 0
        if a.manifest is None:
            raise ValueError("--manifest is required unless --probe-envs is used")
        manifest = _read_json(a.manifest, None)
        if not isinstance(manifest, dict):
            raise ValueError("manifest file not found or invalid")
        prompts_file = a.manifest.with_name("prompts.jsonl")
        if prompts_file.exists():
            prompts = []
            for line in prompts_file.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    prompt_row = json.loads(line)
                    reject_sealed(prompt_row, "prompt file")
                    prompts.append(prompt_row)
            manifest["prompts"] = prompts
        ledger_path = a.ledger or a.manifest.with_name("dispatch_ledger.json")
        ledger = _read_json(ledger_path, {"batch_id": manifest.get("batch_id"), "jobs": {}})
        if not isinstance(ledger, dict) or not isinstance(ledger.get("jobs", {}), dict):
            raise ValueError("ledger must be a JSON object with a jobs map")
        if a.collect:
            if a.inbox_dir is None:
                raise ValueError("--collect requires --inbox-dir")
            collect(manifest, ledger, ledger_path, a.inbox_dir, _default_runner, seats_root=a.seats_root)
        else:
            dispatch(
                manifest,
                ledger,
                ledger_path,
                state,
                a.seats_root,
                a.inbox_dir,
                a.wave_size,
                a.max_shards,
                a.branch,
                a.dry_run,
                a.model,
                state_path=a.state_file,
            )
        print(
            json.dumps(
                {
                    "batch_id": manifest.get("batch_id"),
                    "ledger": str(ledger_path),
                    "jobs": len(ledger.get("jobs", {})),
                }
            )
        )
        return 0
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
