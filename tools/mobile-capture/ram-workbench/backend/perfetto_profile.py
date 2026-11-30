"""Bounded Android system-counter tracing; no raw process memory access."""
import base64
import binascii
import json
import math
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
import time
import uuid

from mobile_pilot import PilotError
from offline_evidence import MAX_REPORT, analyze, perfetto_sql

MAX_TRACE = 16 * 1024**2
# Account for base64 expansion and line endings from the ADB shell.
MAX_ENCODED_TRACE = MAX_TRACE * 3 // 2
REMOTE_GRACE_SECONDS = 8
FIELDS = {"target", "mode", "device_id", "package", "duration_seconds", "interval_seconds",
          "consent_system_counters"}


class ProfileStopped(Exception):
    def __init__(self, reason, cleanup=None):
        super().__init__(reason)
        self.cleanup = cleanup


class ProfileFailed(ValueError):
    def __init__(self, reason, cleanup):
        super().__init__(reason)
        self.cleanup = cleanup


def profile_configuration(request):
    if (set(request) != FIELDS or request["target"] != "perfetto_profile"
            or request["mode"] != "continuous" or request["consent_system_counters"] is not True):
        raise ValueError("Perfetto needs explicit consent to temporary device-wide counters.")
    device = request["device_id"]
    if type(device) is not int or not 1 <= device <= 4294967295:
        raise ValueError("Invalid USB transport ID.")
    perfetto_sql(request["package"])
    for name, low, high in (("duration_seconds", 1, 60), ("interval_seconds", 0.2, 5)):
        value = request[name]
        if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
            raise ValueError(f"{name} must be between {low} and {high} seconds.")
    if request["interval_seconds"] > request["duration_seconds"]:
        raise ValueError("Sampling interval exceeds duration.")
    return dict(request)


def trace_config(request, name):
    config = profile_configuration(request)
    duration = round(config["duration_seconds"] * 1000)
    interval = round(config["interval_seconds"] * 1000)
    # No ftrace, heap dumps, call stacks or application memory bytes.
    return (f'unique_session_name: "{name}"\n'
            'trigger_config { trigger_mode: STOP_TRACING '
            f'trigger_timeout_ms: {duration + REMOTE_GRACE_SECONDS * 1000} '
            f'triggers {{ name: "{name}" }} }}\n'
            "buffers { size_kb: 8192 fill_policy: DISCARD }\n"
            'data_sources { config { name: "linux.process_stats" '
            "process_stats_config { scan_all_processes_on_start: true "
            f"proc_stats_poll_ms: {interval} }} }} }}\n").encode("ascii")


def remote_state(device, name):
    try:
        report = device.command("shell", "-T", "perfetto", "--query", timeout=2)
    except PilotError:
        return "unverified"
    _, delimiter, rows = report.partition("TRACING SESSIONS:")
    if not delimiter or not re.search(r"(?m)^ID\s+UID\s+STATE\b.*\bNAME\s*$", rows):
        return "unverified"
    for row in rows.splitlines():
        fields = row.split()
        if fields and fields[0].isdecimal() and fields[-1] == name:
            return "present"
    return "absent"


def request_remote_stop(device, name):
    try:
        device.command("shell", "-T", "perfetto", "--txt", "-c", "-",
                       input_data=f'activate_triggers: "{name}"\n'.encode("ascii"), timeout=2)
        return True
    except PilotError:
        return False


def verify_remote_stop(device, name, worker):
    """Stop just this named session and confirm absence without inferring it from ADB exit."""
    acknowledged = request_remote_stop(device, name)
    state = remote_state(device, name)
    if acknowledged and state == "present":
        for _ in range(5):
            time.sleep(.1)
            state = remote_state(device, name)
            if state != "present":
                break
    # An early cancel can precede registration. Absence is conclusive once
    # the local recording subprocess has exited or has returned a full trace.
    if state == "absent" and worker.poll() is None:
        try:
            worker.wait(timeout=.6)
        except subprocess.TimeoutExpired:
            state = "unverified"
    return dict(remote_session=name, remote_state=state, stop_requested=acknowledged)


def record_trace(device, destination, config, cancel):
    if cancel.is_set():
        raise ProfileStopped("cancelled")
    session_id = destination.parent.parent.name
    if not re.fullmatch(r"[0-9a-f]{32}", session_id):
        session_id = uuid.uuid4().hex
    name = "ramlab-" + session_id
    # Some Android shell transports rewrite LF to CRLF even with -T.
    # Transport ASCII so protobuf bytes survive, without a remote trace file.
    command = [device.adb, *device.selector, "shell", "-T",
               "set -o pipefail; perfetto --txt -c - -o - | base64"]
    encoded = destination.with_suffix(".b64")
    with encoded.open("xb") as output, subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=output, stderr=subprocess.DEVNULL) as worker:
        cleanup = None
        try:
            worker.stdin.write(trace_config(config, name))
            worker.stdin.close()
            stop_at = time.monotonic() + config["duration_seconds"]
            deadline = stop_at + REMOTE_GRACE_SECONDS + 4
            next_trigger = stop_at
            while worker.poll() is None:
                if cancel.is_set():
                    cleanup = verify_remote_stop(device, name, worker)
                    raise ProfileStopped("cancelled_remote_stopped" if cleanup["remote_state"] == "absent"
                                         else "cancelled_local_remote_deadline", cleanup)
                if time.monotonic() >= deadline:
                    cleanup = verify_remote_stop(device, name, worker)
                    raise ProfileFailed("perfetto_timeout_remote_deadline", cleanup)
                if encoded.stat().st_size > MAX_ENCODED_TRACE:
                    cleanup = verify_remote_stop(device, name, worker)
                    raise ProfileFailed("perfetto_trace_size_limit", cleanup)
                if time.monotonic() >= next_trigger:
                    request_remote_stop(device, name)
                    next_trigger = time.monotonic() + .5
                cancel.wait(0.05)
            if cancel.is_set():
                cleanup = verify_remote_stop(device, name, worker)
                raise ProfileStopped("cancelled_remote_stopped" if cleanup["remote_state"] == "absent"
                                     else "cancelled_local_remote_deadline", cleanup)
            cleanup = dict(remote_session=name, remote_state=remote_state(device, name))
            if encoded.stat().st_size > MAX_ENCODED_TRACE:
                raise ProfileFailed("perfetto_trace_size_limit", cleanup)
            if worker.returncode or not encoded.stat().st_size:
                try:
                    connected = device.command("get-state", timeout=2) == "device"
                except PilotError:
                    connected = False
                raise ProfileFailed("perfetto_failed_or_empty_trace" if connected else "transport_lost", cleanup)
        finally:
            if worker.poll() is None:
                if cleanup is None:
                    verify_remote_stop(device, name, worker)
            if worker.poll() is None:
                worker.kill()
                worker.wait(timeout=3)
    try:
        payload = base64.b64decode(b"".join(encoded.read_bytes().split()), validate=True)
    except binascii.Error as exc:
        raise ValueError("perfetto_invalid_trace_transport") from exc
    if not 0 < len(payload) <= MAX_TRACE:
        raise ValueError("perfetto_trace_size_limit")
    destination.write_bytes(payload)
    encoded.unlink()
    return cleanup


def capture_profile(pilot, binary, folder, request, cancel, phase):
    """Persist only selected package counters; delete temporary full-device trace."""
    from app_memory import installed_packages, scoped_device

    config = profile_configuration(request)
    if cancel.is_set():
        raise ProfileStopped("cancelled")
    device = scoped_device(pilot, config["device_id"])
    if device.adb_uid != 2000:
        raise ValueError("Perfetto mode requires normal ADB shell UID 2000.")
    sdk = device.command("shell", "getprop", "ro.build.version.sdk", timeout=5)
    if not sdk.isdecimal() or int(sdk) < 29:
        raise ValueError("Perfetto text configuration requires Android 10 or newer.")
    if config["package"] not in installed_packages(device):
        raise ValueError("Selected package is not installed.")
    if cancel.is_set():
        raise ProfileStopped("cancelled")
    with TemporaryDirectory(prefix=".perfetto-", dir=folder) as temporary:
        trace = Path(temporary) / "trace.pftrace"
        phase("CAPTURING")
        began = time.monotonic()
        cleanup = record_trace(device, trace, config, cancel)
        capture_ms = round((time.monotonic() - began) * 1000)
        phase("FINALIZING")
        began = time.monotonic()
        if cancel.is_set():
            raise ProfileStopped("cancelled", cleanup)
        try:
            report = analyze("perfetto", trace, binary, config["package"], cancel=cancel)
        except InterruptedError as exc:
            raise ProfileStopped("cancelled", cleanup) from exc
        if cancel.is_set():
            raise ProfileStopped("cancelled", cleanup)
        report["capture"] = dict(requested_duration_ms=round(config["duration_seconds"] * 1000),
                                 requested_poll_ms=round(config["interval_seconds"] * 1000),
                                 capture_ms=capture_ms,
                                 analysis_ms=round((time.monotonic() - began) * 1000),
                                 trace_retained=False, device_model=getattr(device, "model", None),
                                 cleanup=cleanup,
                                 scope="device_counters_filtered_by_process_name",
                                 coverage=None)
        payload = json.dumps(report, ensure_ascii=True, allow_nan=False).encode("utf-8")
        if len(payload) > MAX_REPORT:
            raise ValueError("Profile report exceeds size limit.")
        pending = Path(temporary) / "profile.json"
        pending.write_bytes(payload)
        pending.replace(folder / "profile.json")
    return dict(rows=len(report["rows"]), processes=len({row[1] for row in report["rows"]}),
                truncated=report["truncated"], source=report["source"], capture=report["capture"],
                trace_health=report.get("trace_health"))
