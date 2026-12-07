#!/usr/bin/env python3
"""Dispatch swarm jobs to configured Codex Cloud seats and collect receipts."""
from __future__ import annotations

import argparse
import concurrent.futures
import ctypes
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

SEATS = tuple([f"B{i}" for i in range(1, 6)] + [f"P{i}" for i in range(1, 3)])
PINNED_MODEL = "gpt-6-luna"
SAFE_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
SEALED_RE = re.compile(r"holdout[\W_]*sealed|sealed[\W_]*holdout", re.I)
TRANSPORTS = ("cloud-exec", "conpty-cloud")
MAX_CONCURRENCY = 50
DEFAULT_LAUNCH_TIMEOUT_S = 45.0
MAX_LAUNCH_TIMEOUT_S = 60.0
DEFAULT_SETTLE_S = 10.0
MAX_SETTLE_S = 20.0
ANSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07]*(?:\x07|\x1b\\)|\x1b[@-Z\\-_]")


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


def _resolve_native_codex_exe() -> str:
    codex_cmd = shutil.which("codex.cmd")
    if codex_cmd:
        pkg_dir = Path(codex_cmd).resolve().parent / "node_modules" / "@openai" / "codex"
        matches = list(pkg_dir.rglob("codex.exe"))
        if matches:
            return str(matches[0])
    exe = shutil.which("codex.exe") or shutil.which("codex")
    if exe and not exe.lower().endswith((".cmd", ".bat")):
        return exe
    raise FileNotFoundError("native codex.exe entrypoint not found")


def _default_runner(args: list[str], env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    child_env = os.environ.copy()
    if env:
        child_env.update(env)
    resolved_args = [*_resolve_codex_cmd(args[0]), *args[1:]] if args else args
    try:
        return subprocess.run(resolved_args, capture_output=True, text=True, check=False, env=child_env, timeout=MAX_LAUNCH_TIMEOUT_S)
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        return subprocess.CompletedProcess(resolved_args, 124, stdout=out, stderr="command timed out")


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


def _reject_nonfinite_json(const: str) -> Any:
    raise ValueError(f"non-finite JSON constant not allowed: {const}")


def _check_finite(value: Any, path: str = "receipt") -> None:
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError(f"non-finite float value at {path}")
    if isinstance(value, dict):
        for k, v in value.items():
            _check_finite(v, f"{path}.{k}")
    elif isinstance(value, list):
        for i, v in enumerate(value):
            _check_finite(v, f"{path}[{i}]")


def _loads_strict_finite(text: str) -> Any:
    data = json.loads(text, parse_constant=_reject_nonfinite_json)
    _check_finite(data)
    return data


def _validate_runtime_bounds(launch_timeout_s: float, settle_s: float, concurrency: int) -> None:
    if isinstance(launch_timeout_s, bool) or not isinstance(launch_timeout_s, (int, float)) or not math.isfinite(launch_timeout_s):
        raise ValueError("launch_timeout_s must be a finite number")
    if launch_timeout_s <= 0 or launch_timeout_s > MAX_LAUNCH_TIMEOUT_S:
        raise ValueError(f"launch_timeout_s must be in (0, {MAX_LAUNCH_TIMEOUT_S}]")
    if isinstance(settle_s, bool) or not isinstance(settle_s, (int, float)) or not math.isfinite(settle_s):
        raise ValueError("settle_s must be a finite number")
    if settle_s <= 0 or settle_s > MAX_SETTLE_S:
        raise ValueError(f"settle_s must be in (0, {MAX_SETTLE_S}]")
    if isinstance(concurrency, bool) or not isinstance(concurrency, int):
        raise ValueError("concurrency must be an integer")
    if concurrency < 1 or concurrency > MAX_CONCURRENCY:
        raise ValueError(f"concurrency must be in [1, {MAX_CONCURRENCY}]")


def _validate_ledger_batch(ledger: dict[str, Any], batch_id: str) -> None:
    ledger_batch = ledger.get("batch_id")
    if ledger_batch is not None and ledger_batch != "" and ledger_batch != batch_id:
        raise ValueError(f"ledger batch_id mismatch: {ledger_batch!r} != {batch_id!r}")
    ledger["batch_id"] = batch_id


def _find_session_by_token(seat_dir: Path, token: str) -> str | None:
    hist = seat_dir / "history.jsonl"
    if not hist.exists():
        return None
    try:
        lines = hist.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    for line in reversed(lines):
        if token not in line:
            continue
        try:
            row = json.loads(line.strip())
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict) and token in str(row.get("text", "")) and row.get("session_id"):
            return str(row["session_id"])
    return None


def _launch_conpty_cloud(
    seat: str,
    seat_home: Path,
    env_id: str | None,
    prompt: str,
    token: str,
    launch_timeout_s: float = DEFAULT_LAUNCH_TIMEOUT_S,
    settle_s: float = DEFAULT_SETTLE_S,
    cwd: Path | None = None,
) -> dict[str, Any]:
    if os.name != "nt":
        raise OSError("conpty-cloud transport requires Windows ConPTY")
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE = 0x00020016
    EXTENDED_STARTUPINFO_PRESENT = 0x00080000
    CREATE_UNICODE_ENVIRONMENT = 0x00000400

    class COORD(ctypes.Structure):
        _fields_ = [("X", wintypes.SHORT), ("Y", wintypes.SHORT)]

    class STARTUPINFOW(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("lpReserved", wintypes.LPWSTR),
            ("lpDesktop", wintypes.LPWSTR),
            ("lpTitle", wintypes.LPWSTR),
            ("dwX", wintypes.DWORD),
            ("dwY", wintypes.DWORD),
            ("dwXSize", wintypes.DWORD),
            ("dwYSize", wintypes.DWORD),
            ("dwXCountChars", wintypes.DWORD),
            ("dwYCountChars", wintypes.DWORD),
            ("dwFillAttribute", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("wShowWindow", wintypes.WORD),
            ("cbReserved2", wintypes.WORD),
            ("lpReserved2", ctypes.POINTER(wintypes.BYTE)),
            ("hStdInput", wintypes.HANDLE),
            ("hStdOutput", wintypes.HANDLE),
            ("hStdError", wintypes.HANDLE),
        ]

    class STARTUPINFOEXW(ctypes.Structure):
        _fields_ = [("StartupInfo", STARTUPINFOW), ("lpAttributeList", ctypes.c_void_p)]

    class PROCESS_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("hProcess", wintypes.HANDLE),
            ("hThread", wintypes.HANDLE),
            ("dwProcessId", wintypes.DWORD),
            ("dwThreadId", wintypes.DWORD),
        ]

    kernel32.CreatePipe.argtypes = [ctypes.POINTER(wintypes.HANDLE), ctypes.POINTER(wintypes.HANDLE), ctypes.c_void_p, wintypes.DWORD]
    kernel32.CreatePipe.restype = wintypes.BOOL
    kernel32.CreatePseudoConsole.argtypes = [COORD, wintypes.HANDLE, wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p)]
    kernel32.CreatePseudoConsole.restype = ctypes.c_long
    kernel32.ClosePseudoConsole.argtypes = [ctypes.c_void_p]
    kernel32.InitializeProcThreadAttributeList.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.c_size_t)]
    kernel32.InitializeProcThreadAttributeList.restype = wintypes.BOOL
    kernel32.UpdateProcThreadAttribute.argtypes = [ctypes.c_void_p, wintypes.DWORD, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_void_p]
    kernel32.UpdateProcThreadAttribute.restype = wintypes.BOOL
    kernel32.DeleteProcThreadAttributeList.argtypes = [ctypes.c_void_p]
    kernel32.CreateProcessW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, wintypes.BOOL, wintypes.DWORD, ctypes.c_void_p, wintypes.LPCWSTR, ctypes.POINTER(STARTUPINFOEXW), ctypes.POINTER(PROCESS_INFORMATION)]
    kernel32.CreateProcessW.restype = wintypes.BOOL
    kernel32.ReadFile.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
    kernel32.ReadFile.restype = wintypes.BOOL
    kernel32.WriteFile.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
    kernel32.WriteFile.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]

    def close_handle(handle: wintypes.HANDLE | None) -> None:
        if handle and getattr(handle, "value", None):
            kernel32.CloseHandle(handle)
            handle.value = None

    codex_exe = _resolve_native_codex_exe()
    use_env = bool(env_id and env_id.lower() != "auto")
    cmd_args = [codex_exe, "--cloud"]
    if use_env:
        cmd_args.extend(["--env", env_id])
    cmd_args.append(prompt)
    cmdline = subprocess.list2cmdline(cmd_args)

    child_env = os.environ.copy()
    child_env["CODEX_HOME"] = str(seat_home)
    child_env["TERM"] = "xterm-256color"
    env_buf = ctypes.create_unicode_buffer("\0".join(f"{k}={v}" for k, v in child_env.items()) + "\0\0")

    in_r, in_w = wintypes.HANDLE(), wintypes.HANDLE()
    out_r, out_w = wintypes.HANDLE(), wintypes.HANDLE()
    hpc = ctypes.c_void_p()
    attr_ptr = None
    attr_initialized = False
    pi = PROCESS_INFORMATION()
    stop_event = threading.Event()
    reader_thread: threading.Thread | None = None
    chunks: list[bytes] = []
    session_id: str | None = None
    exit_code_val: int | None = None
    err_msg: str | None = None

    try:
        if not kernel32.CreatePipe(ctypes.byref(in_r), ctypes.byref(in_w), None, 0):
            raise ctypes.WinError(ctypes.get_last_error())
        if not kernel32.CreatePipe(ctypes.byref(out_r), ctypes.byref(out_w), None, 0):
            raise ctypes.WinError(ctypes.get_last_error())
        hr = kernel32.CreatePseudoConsole(COORD(120, 35), in_r, out_w, 0, ctypes.byref(hpc))
        if hr != 0:
            raise OSError(f"CreatePseudoConsole failed: 0x{hr & 0xffffffff:08x}")
        close_handle(in_r)
        close_handle(out_w)

        attr_size = ctypes.c_size_t(0)
        kernel32.InitializeProcThreadAttributeList(None, 1, 0, ctypes.byref(attr_size))
        attr_buf = (ctypes.c_byte * attr_size.value)()
        attr_ptr = ctypes.cast(attr_buf, ctypes.c_void_p)
        if not kernel32.InitializeProcThreadAttributeList(attr_ptr, 1, 0, ctypes.byref(attr_size)):
            raise ctypes.WinError(ctypes.get_last_error())
        attr_initialized = True
        if not kernel32.UpdateProcThreadAttribute(attr_ptr, 0, PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE, hpc, ctypes.sizeof(ctypes.c_void_p), None, None):
            raise ctypes.WinError(ctypes.get_last_error())

        si = STARTUPINFOEXW()
        si.StartupInfo.cb = ctypes.sizeof(STARTUPINFOEXW)
        si.StartupInfo.dwFlags = 0x00000100
        si.lpAttributeList = attr_ptr

        cmd_buf = ctypes.create_unicode_buffer(cmdline)
        ok = kernel32.CreateProcessW(
            codex_exe,
            cmd_buf,
            None,
            None,
            False,
            EXTENDED_STARTUPINFO_PRESENT | CREATE_UNICODE_ENVIRONMENT,
            env_buf,
            str(cwd or Path.cwd()),
            ctypes.byref(si),
            ctypes.byref(pi),
        )
        if not ok:
            raise ctypes.WinError(ctypes.get_last_error())

        def reader() -> None:
            buf = ctypes.create_string_buffer(4096)
            read = wintypes.DWORD(0)
            while not stop_event.is_set():
                res = kernel32.ReadFile(out_r, buf, 4096, ctypes.byref(read), None)
                if not res or read.value == 0:
                    break
                chunks.append(buf.raw[: read.value])

        reader_thread = threading.Thread(target=reader, daemon=True)
        reader_thread.start()

        enter_count = 0
        cpr_replies = 0
        found_at: float | None = None
        start = time.time()
        while time.time() - start < launch_timeout_s:
            if kernel32.WaitForSingleObject(pi.hProcess, 400) == 0:
                break
            elapsed = time.time() - start
            joined = b"".join(chunks).decode("utf-8", errors="replace")
            if joined.count("\x1b[6n") > cpr_replies:
                cpr_replies = joined.count("\x1b[6n")
                written = wintypes.DWORD(0)
                kernel32.WriteFile(in_w, b"\x1b[1;1R", 7, ctypes.byref(written), None)
            if not use_env and enter_count == 0 and elapsed > 5.5 and len(joined) > 50:
                written = wintypes.DWORD(0)
                kernel32.WriteFile(in_w, b"\r", 1, ctypes.byref(written), None)
                enter_count = 1
            elif not use_env and enter_count == 1 and session_id is None and elapsed > 12.0:
                written = wintypes.DWORD(0)
                kernel32.WriteFile(in_w, b"\r", 1, ctypes.byref(written), None)
                enter_count = 2
            if session_id is None:
                sid = _find_session_by_token(seat_home, token)
                if sid:
                    session_id = sid
                    found_at = time.time()
            if session_id is not None and found_at is not None and (time.time() - found_at) >= settle_s:
                break

        if session_id is None:
            session_id = _find_session_by_token(seat_home, token)

        exit_code = wintypes.DWORD(0)
        if kernel32.WaitForSingleObject(pi.hProcess, 0) != 0:
            written = wintypes.DWORD(0)
            kernel32.WriteFile(in_w, b"\x03", 1, ctypes.byref(written), None)
            time.sleep(0.35)
            if kernel32.WaitForSingleObject(pi.hProcess, 0) != 0:
                kernel32.TerminateProcess(pi.hProcess, 0)
        kernel32.GetExitCodeProcess(pi.hProcess, ctypes.byref(exit_code))
        exit_code_val = int(exit_code.value)
    except Exception as exc:
        err_msg = f"{type(exc).__name__}: {exc}"
    finally:
        if hpc and getattr(hpc, "value", None):
            kernel32.ClosePseudoConsole(hpc)
            hpc.value = None
        stop_event.set()
        if reader_thread is not None:
            reader_thread.join(timeout=1.0)
        if attr_initialized and attr_ptr:
            kernel32.DeleteProcThreadAttributeList(attr_ptr)
        close_handle(in_r)
        close_handle(in_w)
        close_handle(out_r)
        close_handle(out_w)
        close_handle(pi.hProcess)
        close_handle(pi.hThread)

    clean = re.sub(r"\r+", "\n", ANSI_RE.sub("", b"".join(chunks).decode("utf-8", errors="replace")))
    lines = [line.strip() for line in clean.splitlines() if line.strip()]
    tail = "\n".join(lines[-5:]) if lines else ""
    return {
        "seat": seat,
        "session_id": session_id,
        "url": f"https://chatgpt.com/local/{session_id}" if session_id else None,
        "exit_code": exit_code_val,
        "error": err_msg or (None if session_id else f"session_id not registered (tail={tail[:200]})"),
    }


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
                "env_verified": False,
                "env_id": env if env_ok else None,
                "status": "CONFIGURED" if ready and env_ok else "NEEDS_ENV_BINDING" if ready else "UNAVAILABLE",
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
        if re.search(r"(?im)^\s*status\s*[:=]\s*(failed|error|cancelled|canceled)\b", text):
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
    _validate_ledger_batch(ledger, batch_id)
    raw_jobs = manifest.get("jobs")
    if not isinstance(raw_jobs, list):
        raise ValueError("manifest jobs must be a list")
    jobs = {j["job_id"]: j for j in raw_jobs if isinstance(j, dict) and "job_id" in j}
    for job in raw_jobs:
        _validate_job_path(manifest, job)

    batch_inbox = inbox_dir / batch_id
    if not batch_inbox.resolve().is_relative_to(inbox_dir.resolve()):
        raise ValueError(f"batch_inbox escapes inbox_dir: {batch_inbox}")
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
                    entry["status"] = "failed"
                    entry["collect_error"] = status_err
                    break
            if command == "diff":
                content = _diff_receipts(stdout, expected_relpath)
                if content is None:
                    entry["collect_error"] = "expected receipt not found in cloud diff"
                    break
                try:
                    receipt = _loads_strict_finite(content)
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
                if not target.resolve().is_relative_to(batch_inbox.resolve()):
                    raise ValueError(f"target receipt escapes batch_inbox: {target}")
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
    nested = inbox_dir / batch_id / f"{job_id}.json"
    if nested.exists():
        return True
    flat = inbox_dir / f"{job_id}.json"
    if flat.exists():
        try:
            obj = json.loads(flat.read_text(encoding="utf-8"))
            return isinstance(obj, dict) and obj.get("batch_id") == batch_id
        except (OSError, json.JSONDecodeError):
            return False
    return False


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
    transport: str = "cloud-exec",
    concurrency: int = 7,
    launch_timeout_s: float = DEFAULT_LAUNCH_TIMEOUT_S,
    settle_s: float = DEFAULT_SETTLE_S,
    conpty_launcher: Callable[..., dict[str, Any]] | None = None,
    workdir: Path | None = None,
) -> dict[str, Any]:
    if run_codex_fn is not None:
        runner = run_codex_fn
    if transport not in TRANSPORTS:
        raise ValueError(f"transport must be one of {TRANSPORTS}")
    _validate_runtime_bounds(launch_timeout_s, settle_s, concurrency)
    validate_model(model)
    if transport == "conpty-cloud" and (branch != "master" or model != PINNED_MODEL):
        raise ValueError("conpty-cloud transport cannot override branch or model; only master and gpt-6-luna are supported")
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
    _validate_ledger_batch(ledger, batch_id)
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
    eligible: list[dict[str, Any]] = []
    for job in jobs:
        jid = job.get("job_id")
        prev_entry = existing.get(jid, {})
        prev_status = prev_entry.get("status")
        is_rejected = prev_status == "rejected" or bool(prev_entry.get("retry_rejected"))
        if prev_status in ("collected", "dispatched"):
            continue
        if not is_rejected and _inbox_exists(inbox_dir, batch_id, jid):
            continue
        eligible.append(job)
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

    checkpoint_lock = threading.Lock()
    launcher = conpty_launcher or _launch_conpty_cloud

    for wave_start in range(0, len(eligible), wave_size):
        wave = eligible[wave_start : wave_start + wave_size]
        if transport == "conpty-cloud":
            planned: list[tuple[int, dict[str, Any], str, str | None, Path, str, str]] = []
            for offset, job in enumerate(wave):
                now = now_fn()
                available = [seat for seat in SEATS if not _is_cooling(state, seat, now)]
                if not available:
                    with checkpoint_lock:
                        prev_row = existing.get(job["job_id"], {})
                        was_rejected = prev_row.get("status") == "rejected" or bool(prev_row.get("retry_rejected"))
                        pending_row: dict[str, Any] = {"status": "pending", "reason": "no non-cooling seat"}
                        if was_rejected:
                            pending_row["retry_rejected"] = True
                        existing[job["job_id"]] = pending_row
                        if not dry_run:
                            _atomic_json(ledger_path, ledger)
                    continue
                seat = min(available, key=lambda s: (dispatch_counts[s], (SEATS.index(s) - wave_start) % len(SEATS)))
                seat_info = seats_map.setdefault(seat, {})
                raw_env = seat_info.get("env_id") or seat_info.get("default_env") or default_env
                env_val = None if (not raw_env or str(raw_env).lower() == "auto") else _validate_cli_token(str(raw_env), "env_id")
                seat_home = seats_root / seat
                prompt = prompts_by_id.get(
                    job["job_id"], f"Write only {job['output_relpath']} with a tft.swarm.receipt.v1 receipt."
                )
                token = f"{batch_id[:16]}-{job['job_id'][:20]}-{seat}-{uuid.uuid4().hex[:6]}"
                dispatch_counts[seat] += 1
                planned.append((offset, job, seat, env_val, seat_home, f"[{token}] {prompt}", token))

            if dry_run:
                for _offset, job, seat, env_val, seat_home, tagged_prompt, _token in planned:
                    cmd = ["codex", "--cloud", *(("--env", env_val) if env_val else ()), tagged_prompt]
                    existing[job["job_id"]] = {
                        "status": "dry-run",
                        "seat": seat,
                        "env_id": env_val or "auto",
                        "codex_home": str(seat_home),
                        "model": model,
                        "transport": "conpty-cloud",
                        "command": cmd,
                        "dispatched_at": datetime.now(timezone.utc).isoformat(),
                    }
                continue

            def _run_conpty_item(item: tuple[int, dict[str, Any], str, str | None, Path, str, str]) -> None:
                offset, job, seat, env_val, seat_home, tagged_prompt, token = item
                if conpty_launcher is None and offset > 0:
                    time.sleep(offset * 0.15)
                res = launcher(
                    seat,
                    seat_home,
                    env_val,
                    tagged_prompt,
                    token,
                    launch_timeout_s=launch_timeout_s,
                    settle_s=settle_s,
                    cwd=workdir,
                )
                sid = res.get("session_id")
                err = res.get("error")
                cooldown_updated = False
                row: dict[str, Any] = {
                    "seat": seat,
                    "env_id": env_val or "auto",
                    "codex_home": str(seat_home),
                    "model": model,
                    "transport": "conpty-cloud",
                    "token": token,
                    "dispatched_at": datetime.now(timezone.utc).isoformat(),
                }
                if err and _quota_error(str(err)):
                    with checkpoint_lock:
                        seat_info = seats_map.setdefault(seat, {})
                        cooldown = float(seat_info.get("cooldown_seconds", 300))
                        seat_info["cooldown_until"] = now_fn() + cooldown
                        cooldown_updated = True
                        row.update(
                            status="quota-cooldown",
                            error=str(err)[-1000:],
                            cooldown_until=seat_info["cooldown_until"],
                        )
                        dispatch_counts[seat] = max(0, dispatch_counts[seat] - 1)
                elif sid:
                    row.update(
                        status="dispatched",
                        task_id=str(sid),
                        session_id=str(sid),
                        url=res.get("url") or f"https://chatgpt.com/local/{sid}",
                    )
                else:
                    row.update(status="failed", error=str(err or "session_id not registered")[-1000:])
                    with checkpoint_lock:
                        dispatch_counts[seat] = max(0, dispatch_counts[seat] - 1)
                with checkpoint_lock:
                    existing[job["job_id"]] = row
                    _atomic_json(ledger_path, ledger)
                    if cooldown_updated and state_path is not None:
                        _atomic_json(state_path, state)

            if planned:
                workers = min(concurrency, len(planned))
                with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
                    for fut in concurrent.futures.as_completed([ex.submit(_run_conpty_item, it) for it in planned]):
                        fut.result()
            continue

        for job in wave:
            now = now_fn()
            available = [
                seat
                for seat in SEATS
                if not _is_cooling(state, seat, now)
                and (seats_map.get(seat, {}).get("env_id") or seats_map.get(seat, {}).get("default_env") or default_env)
            ]
            if not available:
                prev_row = existing.get(job["job_id"], {})
                was_rejected = prev_row.get("status") == "rejected" or bool(prev_row.get("retry_rejected"))
                pending_row: dict[str, Any] = {"status": "pending", "reason": "no configured non-cooling seat"}
                if was_rejected:
                    pending_row["retry_rejected"] = True
                existing[job["job_id"]] = pending_row
                if not dry_run:
                    _atomic_json(ledger_path, ledger)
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
                "transport": "cloud-exec",
                "command": command,
                "dispatched_at": datetime.now(timezone.utc).isoformat(),
            }
            cooldown_updated = False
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
    p.add_argument("--transport", choices=TRANSPORTS, default="cloud-exec")
    p.add_argument("--concurrency", type=int, default=7)
    p.add_argument("--launch-timeout-s", type=float, default=DEFAULT_LAUNCH_TIMEOUT_S)
    p.add_argument("--settle-s", type=float, default=DEFAULT_SETTLE_S)
    a = p.parse_args(argv)
    try:
        validate_model(a.model)
        _validate_runtime_bounds(a.launch_timeout_s, a.settle_s, a.concurrency)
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
        manifest_batch = _validate_batch_id(manifest.get("batch_id"))
        _validate_ledger_batch(ledger, manifest_batch)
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
                transport=a.transport,
                concurrency=a.concurrency,
                launch_timeout_s=a.launch_timeout_s,
                settle_s=a.settle_s,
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
