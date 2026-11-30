"""Supervise bounded debugger sessions for authorized Android debug targets."""
from dataclasses import dataclass, field
import hashlib
import json
import logging
import math
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
from tempfile import TemporaryDirectory
from threading import Event, Lock, Thread
import time
import uuid

from debug_reader import debug_uid, packaged_reader
from lldb_session_export import MAX_REPORT, SCHEMA
from mobile_pilot import Pilot, PilotError
from owned_jobs import CaptureBusy, timestamp
from owned_reader import select_device

ACTIVE = {"PREPARING", "ATTACHING", "STOPPED", "RUNNING", "DETACHING"}
MAX_ACTIVE = 4
MAX_RECENT = 24
REMOTE_SERVER = "lib/arm64/libram_lab_lldb_server.so"
STOP_REMOTE = r"""
proc=/proc/$1
[ "$(readlink "$proc/exe")" = "$2" ] || exit 1
actual=$(tr '\000' ' ' < "$proc/cmdline") || exit 1
suffix=" gdbserver unix-abstract://$3 --attach $4 "
[ "$actual" = "$2$suffix" ] || [ "$actual" = "${2##*/}$suffix" ] || exit 1
kill -KILL "$1"
"""


@dataclass
class Session:
    record: dict
    stop: Event = field(default_factory=Event)
    worker: Thread | None = None


class SessionEnded(Exception):
    def __init__(self, state, reason):
        self.state, self.reason = state, reason


def json_file(path, value):
    partial = path.with_suffix(".tmp")
    partial.write_text(json.dumps(value, ensure_ascii=True), encoding="utf-8")
    partial.replace(path)


def worker_state(path):
    try:
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)
    except FileNotFoundError:
        return {}


def debug_start_ticks(device, package, reader, pid, timeout):
    ticks = device.command("shell", "-T", "run-as", package, reader, "--identify",
                           str(pid), package, timeout=timeout)
    if not ticks.isascii() or not ticks.isdecimal() or not 0 < int(ticks) < 2**64:
        raise PilotError("PID không còn khớp với tiến trình debug đã chọn.")
    return ticks


def stop_worker(worker):
    if worker is not None and worker.poll() is None:
        worker.kill()
        worker.wait(timeout=2)


def transport_ready(device):
    try:
        return device.command("get-state", timeout=1) == "device"
    except PilotError:
        return False


def remove_forward(device, serial, remote):
    host = Pilot(device.adb, device.model, ())

    def rules():
        return [row.split()[1] for row in host.command("forward", "--list", timeout=2).splitlines()
                if len(row.split()) == 3 and row.split()[0] == serial and row.split()[1].startswith("tcp:")
                and row.split()[2] == f"localabstract:{remote}"]

    try:
        scoped = Pilot(device.adb, device.model, ("-s", serial))
        for spec in rules():
            scoped.command("forward", "--remove", spec, timeout=2)
        return not rules()
    except PilotError:
        return False


def lldb_environment(binary):
    env = dict(os.environ, DEBUGINFOD_URLS="", PYTHONDONTWRITEBYTECODE="1")
    env.pop("PYTHONHOME", None)
    env.pop("PYTHONPATH", None)
    python = binary.parent.parent / "python3"
    if os.name == "nt" and (python / "python311.dll").is_file():
        env.update(PYTHONHOME=str(python), PATH=str(python) + os.pathsep + env.get("PATH", ""))
    return env


class LldbJobs:
    def __init__(self, output, owned, binary, server_digest):
        self.output = output
        self.output.mkdir(exist_ok=True)
        self.owned = owned
        self.binary = binary
        self.server_digest = server_digest
        self.reader_digest = hashlib.sha256(owned.debug_reader.read_bytes()).hexdigest()
        self.lock = Lock()
        self.active = {}
        self.closing = False

    def list(self):
        with self.lock:
            self._recover_forwards()
            current = {key: dict(job.record) for key, job in self.active.items()}
        paths = sorted(self.output.glob("*/session.json"), reverse=True)
        history = []
        for path in paths:
            if path.parent.name not in current:
                try:
                    history.append(worker_state(path))
                except (OSError, ValueError):
                    continue
        history.sort(key=lambda row: row.get("created_at", ""), reverse=True)
        return sorted(current.values(), key=lambda row: row["created_at"], reverse=True) + history[:MAX_RECENT]

    def _recover_forwards(self):
        for path in self.output.glob("*/forward-recovery.json"):
            folder = path.parent
            if (folder.name in self.active or not re.fullmatch(r"[0-9a-f]{32}", folder.name)
                    or folder.is_symlink() or path.is_symlink()):
                continue
            try:
                recovery = worker_state(path)
                serial, expires = recovery["serial"], recovery["expires"]
                if (not isinstance(serial, str) or not re.fullmatch(r"[A-Za-z0-9._:-]{1,255}", serial)
                        or type(expires) not in (float, int) or not math.isfinite(expires)
                        or time.time() < expires):
                    continue
                if not remove_forward(self.owned.pilot, serial, "ramlab-" + folder.name):
                    continue
                # The remote watchdog and the host worker lease have both expired.
                for staging in folder.glob(".lldb-*"):
                    if staging.is_dir() and not staging.is_symlink():
                        shutil.rmtree(staging)
                record = worker_state(folder / "session.json") or recovery["session"]
                if record.get("reason") in {None, "host_interrupted"}:
                    record.update(state="FAILED", reason="host_interrupted", finished_at=timestamp(),
                                  cleanup={"local": True, "forward": True, "remote": "device_deadline"})
                else:
                    record["cleanup"]["forward"] = True
                json_file(folder / "session.json", record)
                path.unlink()
            except (OSError, ValueError, KeyError, TypeError):
                logging.warning("Could not reconcile expired LLDB session %s", folder.name)

    def start(self, request):
        if set(request) != {"device_id", "package", "pid", "authorized", "attach_seconds", "session_seconds"}:
            raise ValueError("Thông số phiên LLDB không hợp lệ.")
        device, package, pid = (request[key] for key in ("device_id", "package", "pid"))
        if (type(device) is not int or not 1 <= device <= 4294967295 or
                not isinstance(package, str) or package not in self.owned.debug_packages or
                type(pid) is not int or not 1 <= pid <= 4194304 or request["authorized"] is not True):
            raise ValueError("Chọn PID của package debug đã cấu hình và xác nhận attach.")
        attach, lease = request["attach_seconds"], request["session_seconds"]
        if (type(attach) not in (int, float) or not 0.25 <= attach <= 30 or
                type(lease) is not int or not 5 <= lease <= 240):
            raise ValueError("Thời hạn attach là 0,25–30 giây và thời hạn giữ phiên là 5–240 giây.")
        with self.lock:
            if self.closing or len(self.active) >= MAX_ACTIVE:
                raise CaptureBusy("Lab hỗ trợ tối đa bốn phiên LLDB đang hoạt động.")
            if any(row.record["device_id"] == device and row.record["pid"] == pid for row in self.active.values()):
                raise CaptureBusy("PID này đang có một phiên LLDB.")
            job_id = uuid.uuid4().hex
            job = Session(dict(id=job_id, state="PREPARING", device_id=device, package=package, pid=pid,
                               created_at=timestamp(), reason=None, report=False))
            folder = self.output / job_id
            folder.mkdir()
            self.active[job_id] = job
            try:
                job.worker = Thread(target=self._run, args=(job, folder, attach, lease))
                job.worker.start()
            except BaseException:
                del self.active[job_id]
                folder.rmdir()
                raise
            return dict(job.record)

    def detach(self, job_id):
        with self.lock:
            job = self.active.get(job_id)
            if job is None:
                return (self.output / job_id / "session.json").is_file()
            job.stop.set()
            return True

    def close(self):
        with self.lock:
            self.closing = True
            jobs = list(self.active.values())
            for job in jobs:
                job.stop.set()
        for job in jobs:
            job.worker.join()

    def _change(self, job, **values):
        with self.lock:
            job.record.update(values)

    def _run(self, job, folder, attach, lease):
        state, reason = "FAILED", "lldb_failed"
        cleanup = {"local": True, "forward": True, "remote": "not_started"}
        try:
            with TemporaryDirectory(prefix=".lldb-", dir=folder) as temporary:
                state, reason = self._operate(job, folder, Path(temporary), attach, lease, cleanup)
        except SessionEnded as end:
            state, reason = end.state, end.reason
        except (OSError, ValueError, PilotError, subprocess.SubprocessError) as exc:
            logging.warning("LLDB session %s: %s", job.record["id"], exc)
        finally:
            result = dict(job.record, state=state, reason=reason, cleanup=cleanup, finished_at=timestamp())
            try:
                json_file(folder / "session.json", result)
            except OSError:
                logging.exception("Could not finalize LLDB session")
            finally:
                with self.lock:
                    self.active.pop(job.record["id"], None)

    def _operate(self, job, folder, staging, attach, lease, cleanup):
        deadline = time.monotonic() + attach

        def remaining():
            if job.stop.is_set():
                raise SessionEnded("CANCELLED", "cancelled_before_attach")
            left = deadline - time.monotonic()
            if left <= 0:
                raise SessionEnded("TIMED_OUT", "attach_timeout")
            return min(3, left)

        package, pid = job.record["package"], job.record["pid"]
        try:
            device, serial = select_device(self.owned.pilot, job.record["device_id"], budget=remaining)
            uid = debug_uid(device, package, timeout=remaining())
            reader = packaged_reader(device, package, self.reader_digest, budget=remaining)
            server = packaged_reader(device, package, self.server_digest, relative_path=REMOTE_SERVER, budget=remaining)
        except PilotError:
            remaining()
            raise
        remaining()
        if reader is None or server is None:
            raise SessionEnded("FAILED", "packaged_helpers_missing")
        try:
            ticks = debug_start_ticks(device, package, reader, pid, remaining())
        except PilotError:
            remaining()
            raise SessionEnded("FAILED", "target_unverified") from None
        self._change(job, execution_uid=uid, start_ticks=ticks, model=device.model)
        for remote_path in ("/system/bin/app_process64", "/apex/com.android.runtime/lib64/bionic/libc.so"):
            destination = staging / Path(remote_path).name
            try:
                device.command("pull", remote_path, destination, timeout=remaining())
            except PilotError:
                remaining()
                if destination.name == "app_process64":
                    raise SessionEnded("FAILED", "target_executable_unavailable") from None
        remaining()
        return self._attach(job, folder, staging, device, serial, server, reader, ticks, deadline, lease, cleanup)

    def _attach(self, job, folder, staging, device, serial, server, reader, ticks, deadline, lease, cleanup):
        nonce = "ramlab-" + job.record["id"]
        package, pid = job.record["package"], job.record["pid"]
        limit = math.ceil(max(0, deadline - time.monotonic())) + lease + 5
        command = [device.adb, *device.selector, "shell", "-T", "run-as", package, "timeout", "-s", "HUP", "-k", "2",
                   str(limit), server, "gdbserver", f"unix-abstract://{nonce}", "--attach", str(pid)]
        workers = []
        recovery = folder / "forward-recovery.json"
        json_file(recovery, dict(serial=serial, expires=time.time() + limit + 5, session=job.record))
        try:
            try:
                raw_port = device.command("forward", "tcp:0", f"localabstract:{nonce}",
                                          timeout=max(.05, min(2, deadline - time.monotonic())))
            except PilotError:
                if time.monotonic() >= deadline:
                    return "TIMED_OUT", "attach_timeout"
                raise
            if not raw_port.isascii() or not raw_port.isdecimal() or not 1 <= int(raw_port) <= 65535:
                raise PilotError("ADB không trả cổng loopback hợp lệ.")
            port = int(raw_port)
            if job.stop.is_set():
                return "CANCELLED", "cancelled_before_attach"
            if time.monotonic() >= deadline:
                return "TIMED_OUT", "attach_timeout"
            self._change(job, state="ATTACHING")
            workers.append(self._spawn(command))
            settings = staging / "worker.json"
            json_file(settings, dict(port=port, pid=pid, package=package, lease=lease))
            exporter = Path(__file__).with_name("lldb_session_export.py").as_posix()
            workers.append(self._spawn(
                [str(self.binary), "--no-lldbinit", "--batch", "-o", f'command script import "{exporter}"',
                 "-o", f'lab-managed-session "{settings.as_posix()}"'],
                env=lldb_environment(self.binary),
            ))
            return self._monitor(job, folder, staging, device, reader, ticks, deadline, lease, workers)
        finally:
            detach = staging / "detach"
            try:
                detach.touch(exist_ok=True)
            except OSError:
                logging.warning("Could not request LLDB detach through its control file")
            if len(workers) == 2 and workers[1].poll() is None:
                try:
                    workers[1].wait(timeout=2)
                except subprocess.TimeoutExpired:
                    pass
            if workers:
                if workers[0].poll() is None:
                    try:
                        workers[0].wait(timeout=1)
                    except subprocess.TimeoutExpired:
                        pass
                cleanup["remote"] = "exited" if workers[0].poll() == 0 else "check_after_reconnect"
            for worker in reversed(workers):
                try:
                    stop_worker(worker)
                except (OSError, subprocess.SubprocessError):
                    cleanup["local"] = False
            if workers and cleanup["remote"] != "exited":
                cleanup["remote"] = self._cleanup_remote(device, serial, package, pid, server, nonce)
            cleanup["forward"] = remove_forward(device, serial, nonce)
            if cleanup["forward"]:
                recovery.unlink(missing_ok=True)

    @staticmethod
    def _spawn(command, **options):
        return subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, **options)

    @staticmethod
    def _cleanup_remote(device, serial, package, target_pid, server, nonce):
        # The original transport ID is deliberately never reused for a new attach.
        same_device = Pilot(device.adb, device.model, ("-s", serial))
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline:
            try:
                if same_device.command("shell", "getprop", "ro.product.device", timeout=1) != device.model:
                    break
                listing = same_device.command("shell", "ps", "-A", "-o", "PID,ARGS", timeout=1)
                matches = []
                for line in listing.splitlines():
                    fields = line.split()
                    if (len(fields) == 6 and fields[0].isascii() and fields[0].isdecimal() and
                            fields[1] in {server, Path(server).name} and
                            fields[2:] == ["gdbserver", f"unix-abstract://{nonce}", "--attach", str(target_pid)]):
                        matches.append(fields[0])
                if not matches:
                    return "exited"
                for helper_pid in matches:
                    same_device.command("shell", "-T", "run-as", package, "sh", "-c", shlex.quote(STOP_REMOTE),
                                        "sh", helper_pid, server, nonce, str(target_pid), timeout=1)
            except PilotError:
                pass
            time.sleep(0.15)
        return "device_deadline"

    def _monitor(self, job, folder, staging, device, reader, ticks, deadline, lease, workers):
        attach_deadline = deadline
        next_usb = time.monotonic() + 0.5
        approved = False
        requested = None
        seen_stop = None
        while True:
            now = time.monotonic()
            event = worker_state(staging / "state.json")
            state = event.get("state")
            if state == "connected" and not approved and requested is None and now < attach_deadline:
                try:
                    observed = debug_start_ticks(device, job.record["package"], reader, job.record["pid"],
                                                 max(.05, min(1, attach_deadline - now)))
                except PilotError:
                    observed = None
                if observed == ticks and time.monotonic() < attach_deadline:
                    (staging / "verified").touch()
                    approved = True
                elif time.monotonic() < attach_deadline:
                    if not transport_ready(device):
                        return "DISCONNECTED", "transport_lost"
                    return "FAILED", "target_changed"
            if (state == "stopped" and approved and requested is None and
                    (seen_stop is not None or now < attach_deadline) and event["stop_id"] != seen_stop):
                stop_id = event["stop_id"]
                if not isinstance(stop_id, str) or not stop_id.isascii() or not stop_id.isdecimal() or len(stop_id) > 10:
                    return "FAILED", "invalid_debugger_report"
                report_path = staging / f"stop-{stop_id}.json"
                if report_path.stat().st_size > MAX_REPORT:
                    return "FAILED", "invalid_debugger_report"
                report = worker_state(report_path)
                if (report.get("schema") != SCHEMA or report.get("session", {}).get("pid") != str(job.record["pid"])
                        or report["session"].get("stop_id") != event["stop_id"]):
                    return "FAILED", "invalid_debugger_report"
                report_path.replace(folder / report_path.name)
                if seen_stop is None:
                    deadline = now + lease
                seen_stop = event["stop_id"]
                details = report["session"]
                self._change(job, state="STOPPED", report=True, stop_id=seen_stop,
                             threads=details["threads_reported"], modules=details["modules_reported"])
                json_file(folder / "session.json", dict(job.record, state="FAILED", reason="host_interrupted"))
            if state == "running" and seen_stop and requested is None:
                self._change(job, state="RUNNING")
            if state == "detached":
                return requested or ("DETACHED", "detached")
            if now >= next_usb:
                if not transport_ready(device):
                    return "DISCONNECTED", "transport_lost"
                next_usb = now + 1
            if state in {"failed", "exited"} or any(worker.poll() is not None for worker in workers):
                if not transport_ready(device):
                    return "DISCONNECTED", "transport_lost"
                if requested is not None and requested[0] != "DETACHED":
                    return requested
                if requested is not None:
                    if worker_state(staging / "state.json").get("state") == "detached":
                        return requested
                    return "FAILED", "detach_unconfirmed"
                self._change(job, detail=event.get("detail"))
                return "FAILED", "debugger_exited"
            if requested is None and (job.stop.is_set() or now >= deadline):
                if job.stop.is_set():
                    requested = ("DETACHED", "detached") if seen_stop else ("CANCELLED", "cancelled_before_attach")
                else:
                    requested = ("TIMED_OUT", "session_timeout" if seen_stop else "attach_timeout")
                self._change(job, state="DETACHING")
                (staging / "detach").touch()
                deadline = now + 2
            elif requested is not None and now >= deadline:
                if requested[0] == "DETACHED":
                    return "FAILED", "detach_unconfirmed"
                return requested
            time.sleep(.05)
