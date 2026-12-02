"""Schedule single and repeated snapshots on one device."""
from copy import deepcopy
from datetime import datetime, timezone
import errno
import json
import logging
import math
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
from threading import Event, Lock, Thread
from tempfile import TemporaryDirectory
import time
import uuid

from debug_reader import DEFAULT_BUDGET, PACKAGE, STREAM_METADATA_LIMIT, decode_debug, prepare_debug, read_debug
from fixture_history import history_bytes
from mobile_pilot import PilotError
from owned_archive import MAX_DEBUG_PAYLOAD, MAX_FULL_PAYLOAD, encode, snapshot_stats, write_snapshot
from owned_reader import decode_stream, prepare, read_stream
from root_app_reader import RootAppReader
from root_children import MAX_CHILDREN, prepare_root_children
from perfetto_profile import ProfileFailed, ProfileStopped, capture_profile, profile_configuration
from screen_recording import ScreenRecording

MAX_SLOTS = 120
DISK_RESERVE = 2 * 1024 * 1024
SESSION_LIMIT = 64 * 1024 * 1024
FULL_SESSION_LIMIT = 2 * MAX_FULL_PAYLOAD
ROOT_TERMINAL_ACCESS = frozenset({"permission_denied", "unsupported", "process_changed", "target_unverified"})


class CaptureBusy(Exception):
    pass


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def configuration(request):
    if request.get("target") == "perfetto_profile":
        return profile_configuration(request)
    mode = request.get("mode")
    if mode not in ("single", "continuous"):
        raise ValueError("Chọn chế độ chụp một lần hoặc chụp lặp.")
    limits = {"max_capture_seconds": (0.01, 60)}
    if mode == "continuous":
        limits.update(duration_seconds=(0.1, 3600), interval_seconds=(0.1, 3600))
    required = set(limits) | {"mode"}
    target = request.get("target", "permission_probe")
    fields = ({"device_id", "package", "pids"} if target in {"debug_process", "root_app_process"} else
              {"device_id", "child_count"} if target == "root_owned_child" else set())
    if target == "root_app_process":
        fields |= {"authorized", "start_ticks"}
    required |= fields
    optional = {"device_id", "target", "storage_mode"}
    if target in {"debug_process", "root_app_process"}:
        optional.add("byte_budget")
    if target == "root_app_process":
        optional.update(("capture_scope", "session_bytes", "metadata_bytes", "disk_reserve_bytes"))
    if not required <= request.keys() <= required | optional:
        raise ValueError("Thông số capture không hợp lệ.")
    if request.get("storage_mode", "full") not in ("full", "incremental"):
        raise ValueError("Chế độ lưu snapshot không hợp lệ.")
    if target not in ("permission_probe", "debug_process", "root_owned_child", "root_app_process"):
        raise ValueError("Mục tiêu capture không hợp lệ.")
    if target in {"debug_process", "root_app_process"}:
        budget = request.get("byte_budget", DEFAULT_BUDGET)
        scope = request.get("capture_scope", "quick")
        full = target == "root_app_process" and scope == "full"
        if type(budget) is not int or not DEFAULT_BUDGET <= budget <= (MAX_FULL_PAYLOAD if full else MAX_DEBUG_PAYLOAD):
            raise ValueError("Ngân sách mỗi PID nằm ngoài giới hạn của chế độ đọc.")
        package, pids = request["package"], request["pids"]
        if not isinstance(package, str) or not PACKAGE.fullmatch(package):
            raise ValueError("Tên package debug không hợp lệ.")
        if (not isinstance(pids, list) or not 1 <= len(pids) <= 8
                or any(type(pid) is not int or not 1 <= pid <= 4194304 for pid in pids)
                or len(set(pids)) != len(pids)):
            raise ValueError("Chọn từ một đến tám PID khác nhau.")
        if target == "root_app_process":
            session_bytes = request.get("session_bytes", FULL_SESSION_LIMIT if full else SESSION_LIMIT)
            if scope not in ("quick", "full") or ("session_bytes" in request and not full) or (
                    type(session_bytes) is not int or not budget <= session_bytes <= FULL_SESSION_LIMIT):
                raise ValueError("Chế độ hoặc giới hạn dung lượng phiên không hợp lệ.")
            for name, minimum, maximum in (("metadata_bytes", DEFAULT_BUDGET, STREAM_METADATA_LIMIT),
                                           ("disk_reserve_bytes", DISK_RESERVE, 256 * 1024 * 1024)):
                if name in request and (not full or type(request[name]) is not int
                                        or not minimum <= request[name] <= maximum):
                    raise ValueError(f"{name} nằm ngoài giới hạn.")
            ticks = request["start_ticks"]
            if (request["authorized"] is not True or not isinstance(ticks, dict)
                    or ticks.keys() != {str(pid) for pid in pids}
                    or any(type(value) is not int or not 0 < value < 2**53 for value in ticks.values())):
                raise ValueError("Xác nhận quyền kiểm thử và kiểm PID trước khi đọc bằng root.")
    if target == "root_owned_child":
        count = request["child_count"]
        if type(count) is not int or not 1 <= count <= MAX_CHILDREN:
            raise ValueError("Chọn từ một đến bốn tiến trình con của Lab.")
        if mode == "continuous":
            limits["duration_seconds"] = (0.1, 60)
    if "device_id" in request and (type(request["device_id"]) is not int or not 1 <= request["device_id"] <= 4294967295):
        raise ValueError("Thiết bị USB không hợp lệ.")
    for field, (minimum, maximum) in limits.items():
        value = request[field]
        if type(value) not in (int, float) or not minimum <= value <= maximum:
            raise ValueError(f"{field} cần nằm trong khoảng {minimum}–{maximum} giây.")
    if mode == "continuous" and math.ceil(request["duration_seconds"] / request["interval_seconds"]) > MAX_SLOTS:
        raise ValueError(f"Mỗi phiên có tối đa {MAX_SLOTS} nhịp.")
    return dict(request)


class OwnedJobs:
    def __init__(self, output, pilot, binary, device_lock, *, debug_reader=None, debug_packages=(),
                 root_child_digest=None, trace_processor=None, root_app_digest=None, root_app_pins=None,
                 root_app_registry=None, snapshot_store=None, archive_history_limit=None, scrcpy=None):
        self.output = output
        self.output.mkdir(exist_ok=True)
        self.pilot = pilot
        self.binary = binary
        self.debug_reader = debug_reader
        self.debug_packages = frozenset(debug_packages)
        self.root_child_digest = root_child_digest
        self.root_app_digest = root_app_digest
        self.root_app_pins = dict(root_app_pins or {})
        self.root_app_registry = root_app_registry
        self.snapshot_store = snapshot_store
        self.archive_history_limit = archive_history_limit
        self.trace_processor = trace_processor
        self.scrcpy = scrcpy
        self.device_lock = device_lock
        self.lock = Lock()
        self.job = None
        self.cancel_event = Event()
        self.worker = None
        self.closing = False
        self.clock = None
        self.pending_cleanup = {}
        # Keep public archives and remove only old private staging from earlier runs.
        now = time.time()
        for pattern, retention in ((".perfetto-*", 300), (".full-*", 3600)):
            for staging in self.output.glob(f"*/{pattern}"):
                if (not re.fullmatch(r"[0-9a-f]{32}", staging.parent.name)
                        or staging.parent.is_symlink() or staging.is_symlink()):
                    continue
                try:
                    if not staging.is_dir() or staging.stat().st_mtime >= now - retention:
                        continue
                    if pattern == ".full-*" and (not re.fullmatch(r"\.full-[a-z0-9_]{8}", staging.name)
                            or any(item.lstat().st_mtime >= now - retention for item in staging.iterdir())):
                        continue
                    shutil.rmtree(staging)
                except OSError:
                    logging.warning("Could not remove stale capture staging directory")

        for pending in self.output.glob("*/.snapshot-*.tmp"):
            if (not re.fullmatch(r"[a-f0-9]{32}", pending.parent.name) or pending.parent.is_symlink()
                    or not re.fullmatch(r"\.snapshot-[a-z0-9_]{8}\.tmp", pending.name)):
                continue
            try:
                if not pending.is_symlink() and pending.is_file() and pending.stat().st_mtime < now - 3600:
                    pending.unlink(missing_ok=True)
            except OSError:
                logging.warning("Could not remove stale archive temporary file")

    def get(self, job_id=None):
        with self.lock:
            if self.job and (job_id is None or self.job["id"] == job_id):
                result = deepcopy(self.job)
                if self.clock and result["state"] in {"WAITING", "CAPTURING", "FINALIZING"}:
                    start, end = self.clock
                    now = time.monotonic()
                    result.update(elapsed_seconds=now - start, remaining_seconds=max(0, end - now))
                return result
        if job_id is None:
            latest = max(self.output.glob("*/session.json"), key=lambda path: path.stat().st_mtime_ns, default=None)
            if self.snapshot_store:
                recent = self.snapshot_store.history(1)
                if recent and re.fullmatch(r"[a-f0-9]{32}/[a-f0-9]{32}", recent[0]["id"]) and (
                        latest is None or latest.stat().st_mtime_ns < recent[0]["created_ns"]):
                    job_id = recent[0]["id"].split("/", 1)[0]
            if job_id is None and latest is not None:
                job_id = latest.parent.name
        if job_id is None:
            return None
        manifest = self.output / job_id / "session.json"
        job = json.loads(manifest.read_bytes()) if manifest.is_file() else None
        if self.snapshot_store and (job is None or job.get("configuration", {}).get("storage_mode") == "incremental"):
            snapshots = self.snapshot_store.checkpoint(job_id)
            if job is None and snapshots:
                return dict(id=job_id, state="PARTIAL", reason="host_interrupted", snapshots=snapshots,
                            skipped=[], progress=None, remaining_seconds=0, device=snapshots[-1].get("device"),
                            configuration=dict(storage_mode="incremental", target=snapshots[-1]["kind"]))
            if job is not None:
                job["snapshots"] = snapshots
        return job

    def start(self, request):
        config = configuration(request)
        if config.get("storage_mode") == "incremental" and self.snapshot_store is None:
            raise ValueError("Máy chủ chưa cấu hình kho snapshot incremental.")
        if config.get("target") == "perfetto_profile" and not self.trace_processor:
            raise ValueError("Máy chủ chưa cấu hình Trace Processor.")
        if config.get("target") == "root_owned_child" and not self.root_child_digest:
            raise ValueError("Máy chủ chưa cấu hình root child helper.")
        if config.get("target") == "root_app_process" and not self.root_app_digest:
            raise ValueError("Máy chủ chưa cấu hình và xác minh native Root App Reader helper.")
        if (config.get("target") == "root_app_process" and self.root_app_registry is None
                and config["package"] not in self.root_app_pins):
            raise ValueError("Package chưa được cấu hình cho legacy Root App Reader.")
        if config.get("target") == "debug_process" and (
                not self.debug_reader or config["package"] not in self.debug_packages):
            raise ValueError("Package chưa được cấu hình cho reader debug trên máy chủ.")
        with self.lock:
            if self.closing or not self.device_lock.acquire(blocking=False):
                raise CaptureBusy("Thiết bị đang dùng cho một yêu cầu khác.")
            try:
                if config.get("target") == "root_app_process" and self.root_app_registry is not None:
                    self.root_app_registry.reader_pins(self.pilot, config["device_id"], config["package"])
            except (ValueError, OSError, PilotError):
                self.device_lock.release()
                raise
            job = dict(id=uuid.uuid4().hex, state="PREPARING", device=self.pilot.model, configuration=config,
                       created_at=timestamp(), snapshots=[], skipped=[], reason=None, elapsed_seconds=0,
                       remaining_seconds=None, progress=None)
            self.job = job
            self.clock = None
            self.cancel_event = Event()
            try:
                self.worker = Thread(target=self._run, args=(job["id"], config, self.cancel_event))
                self.worker.start()
            except BaseException:
                self.job = None
                self.device_lock.release()
                raise
            return deepcopy(job)

    def cancel(self, job_id):
        with self.lock:
            if self.job and self.job["id"] == job_id:
                if self.job["state"] in {"PREPARING", "CAPTURING", "WAITING", "FINALIZING"}:
                    self.cancel_event.set()
                return True
            return False

    def revoke_root_app(self, device, device_id, package, action):
        # Serialize with start(), which validates the registry under the same lock.
        with self.lock:
            if self.job and self.job["state"] in {"PREPARING", "CAPTURING", "WAITING", "FINALIZING"}:
                config = self.job["configuration"]
                if (config["target"] == "root_app_process" and config["device_id"] == device_id
                        and config["package"] == package):
                    self.cancel_event.set()
            return self.root_app_registry.action(device, package, action)

    def close(self):
        with self.lock:
            self.closing = True
            self.cancel_event.set()
            worker = self.worker
        if worker:
            worker.join()

    def _update(self, **changes):
        with self.lock:
            self.job.update(changes)

    def _record(self, field, row):
        with self.lock:
            self.job[field].append(row)

    def _write_session(self, folder, result):
        pending = folder / "session.tmp"
        try:
            pending.write_bytes(encode(result))
            for attempt in range(4):
                try:
                    pending.replace(folder / "session.json")
                    break
                except PermissionError as exc:
                    # Windows readers can temporarily block replacement of an open manifest.
                    if getattr(exc, "winerror", None) not in {5, 32} or attempt == 3:
                        raise
                    time.sleep(0.02)
        finally:
            pending.unlink(missing_ok=True)

    def _run(self, job_id, config, cancel):
        folder = self.output / job_id
        state, reason = "FAILED", "read_failed"
        recording = None
        try:
            folder.mkdir()
            if config.get("target") == "perfetto_profile":
                state, reason = self._profile(folder, config, cancel)
            elif config.get("target") == "root_owned_child":
                with prepare_root_children(self.pilot, self.root_child_digest, job_id, config, cancel) as session:
                    if getattr(session, "model", None):
                        self._update(device=session.model)
                    state, reason = self._capture(self.pilot, None, folder, config, cancel,
                                                  session.targets, root_session=session)
            elif config.get("target") == "debug_process":
                with prepare_debug(self.pilot, self.debug_reader, job_id, cancel, config,
                                   self.pending_cleanup) as (pilot, remote, targets):
                    state, reason = self._capture(pilot, remote, folder, config, cancel, targets)
            elif config.get("target") == "root_app_process":
                reader = self.root_app_reader(config["device_id"], config["package"])
                targets = []
                for pid in config["pids"]:
                    if cancel.is_set():
                        break
                    ticks, status = reader.probe(pid, config["start_ticks"][str(pid)])
                    if status in ROOT_TERMINAL_ACCESS:
                        ticks = None
                    if ticks is None:
                        reader.failures[pid] = status
                    targets.append((pid, ticks))
                if self.scrcpy and config.get("capture_scope") == "full" and not cancel.is_set():
                    try:
                        duration = config.get("duration_seconds", config["max_capture_seconds"])
                        recording = ScreenRecording(self.scrcpy, reader.device, folder, duration)
                        recording.ready.wait(timeout=5)
                        self._update(screen_recording=dict(status="recording" if recording.started_at else "starting",
                                                           started_at=recording.started_at))
                    except (OSError, PilotError) as exc:
                        self._update(screen_recording=dict(status="failed", error=str(exc)))
                state, reason = self._capture(reader.device, None, folder, config, cancel, targets, root_app=reader)
            else:
                with prepare(self.pilot, self.binary, job_id, cancel, device_id=config.get("device_id"),
                             cleanup=self.pending_cleanup) as (pilot, remote):
                    state, reason = self._capture(pilot, remote, folder, config, cancel)
        except ProfileStopped as exc:
            state, reason = "CANCELLED", str(exc)
            if exc.cleanup is not None:
                self._update(profile_cleanup=exc.cleanup)
        except ProfileFailed as exc:
            state, reason = "FAILED", str(exc)
            self._update(profile_cleanup=exc.cleanup)
        except (ValueError, OSError, PilotError, sqlite3.Error, subprocess.SubprocessError) as exc:
            if cancel.is_set():
                state, reason = "CANCELLED", "cancelled"
            else:
                state = "PARTIAL" if self.get(job_id)["snapshots"] else "FAILED"
                storage_full = (isinstance(exc, OSError) and exc.errno in {errno.ENOSPC, errno.EDQUOT, errno.EFBIG}
                                or getattr(exc, "sqlite_errorcode", None) == sqlite3.SQLITE_FULL)
                reason = "storage_limit" if storage_full else str(exc)
        finally:
            # Publish terminal state only after the session manifest is on disk.
            self._update(state="FINALIZING")
            if recording is not None:
                try:
                    self._update(screen_recording=recording.finish())
                except (OSError, subprocess.SubprocessError):
                    logging.exception("Could not finalize screen recording")
                    self._update(screen_recording=dict(status="failed", log=recording.log.name,
                                                       started_at=recording.started_at,
                                                       finished_at=recording.finished_at))
            result = dict(self.get(job_id), state=state, reason=reason, finished_at=timestamp(), remaining_seconds=0)
            try:
                self._write_session(folder, result)
            except OSError:
                logging.exception("Could not finalize the owned capture session")
                result.update(state="FAILED", reason="session_manifest_write_failed")
            finally:
                self._update(**result)
                self.device_lock.release()

    def root_app_reader(self, device_id, package):
        if self.root_app_registry is None:
            return RootAppReader(self.pilot, device_id, package, self.root_app_pins, self.root_app_digest)
        pins, uid = self.root_app_registry.reader_pins(self.pilot, device_id, package)
        return RootAppReader(self.pilot, device_id, package, pins, self.root_app_digest, registered_uid=uid)

    def _profile(self, folder, config, cancel):
        def phase(state):
            if state == "CAPTURING":
                start = time.monotonic()
                with self.lock:
                    self.clock = (start, start + config["duration_seconds"])
            self._update(state=state)

        summary = capture_profile(self.pilot, self.trace_processor, folder, config, cancel, phase)
        self._update(profile=summary)
        if summary["capture"].get("device_model"):
            self._update(device=summary["capture"]["device_model"])
        if cancel.is_set():
            return "CANCELLED", "cancelled"
        if not summary["rows"]:
            return "PARTIAL", "no_profile_samples"
        if summary["truncated"]:
            return "PARTIAL", "profile_truncated"
        if (summary["trace_health"] or {}).get("status") == "loss_or_error":
            return "PARTIAL", "profile_trace_loss"
        return "COMPLETED", "completed"

    def _capture(self, pilot, remote, folder, config, cancel, targets=None, *, root_session=None, root_app=None):
        continuous = config["mode"] == "continuous"
        maximum = config["max_capture_seconds"]
        duration = config.get("duration_seconds", maximum)
        interval = config.get("interval_seconds", duration)
        start = time.monotonic()
        end = start + duration
        if pilot is not None and pilot.model is not None:
            self._update(device=pilot.model)
        with self.lock:
            self.clock = (start, end)
        totals = 0
        last = None
        blocked_pids = {}
        full = config.get("capture_scope") == "full"
        session_limit = config.get("session_bytes", FULL_SESSION_LIMIT if full else SESSION_LIMIT)
        reserve = config.get("disk_reserve_bytes", DISK_RESERVE)
        incremental = config.get("storage_mode") == "incremental"
        for slot in range(math.ceil(duration / interval)):
            scheduled = start + slot * interval
            now = time.monotonic()
            if cancel.is_set():
                break
            if slot and now >= scheduled:
                self._record("skipped", dict(sequence=slot + 1, reason="previous_capture_overran"))
                continue
            if scheduled > now:
                self._update(state="WAITING", elapsed_seconds=now - start, remaining_seconds=max(0, end - now))
                if cancel.wait(scheduled - now):
                    break
            now = time.monotonic()
            if now >= end:
                self._record("skipped", dict(sequence=slot + 1, reason="session_deadline"))
                break
            if shutil.disk_usage(folder).free < reserve or totals + DISK_RESERVE > session_limit:
                self._record("skipped", dict(sequence=slot + 1, reason="storage_limit"))
                return ("PARTIAL" if last else "FAILED"), "storage_limit"
            deadline = min(end, now + maximum)
            for index, target in enumerate(targets if targets is not None else [None]):
                if cancel.is_set():
                    break
                pid, ticks = target or (None, None)
                if root_app is not None and pid in blocked_pids:
                    self._record("skipped", dict(sequence=slot + 1, pid=pid, reason=blocked_pids[pid]))
                    continue
                current = time.monotonic()
                if target and current >= deadline:
                    self._record("skipped", dict(sequence=slot + 1, pid=pid, reason="timeout"))
                    continue
                budget = config.get("byte_budget", DEFAULT_BUDGET) if (
                    root_app or config.get("target") == "debug_process") else 0
                free = shutil.disk_usage(folder).free
                # Full capture stages the wire and decoded payload before publishing the ZIP.
                staging = 4 * budget + 4 * 1024 * 1024 if full else 0
                archive_budget = min(session_limit - totals, free - reserve - staging)
                if not incremental and self.archive_history_limit is not None:
                    archive_budget = min(archive_budget, self.archive_history_limit - history_bytes(self.output))
                if archive_budget <= (0 if incremental else budget):
                    self._record("skipped", dict(sequence=slot + 1, pid=pid, reason="storage_limit"))
                    return ("PARTIAL" if last else "FAILED"), "storage_limit"
                if target:
                    share = current + (deadline - current) / (len(targets) - index)
                    if root_session is not None:
                        last = self._snapshot(pilot, remote, folder, slot + 1, share, start, end, cancel,
                                              root=(root_session, ticks), archive_budget=archive_budget)
                    else:
                        last = self._snapshot(pilot, remote, folder, slot + 1, share, start, end, cancel,
                                              debug=(config["package"], pid, ticks), archive_budget=archive_budget,
                                              byte_budget=budget, root_app=root_app,
                                              full_metadata=config.get("metadata_bytes", STREAM_METADATA_LIMIT) if full else None)
                else:
                    last = self._snapshot(pilot, remote, folder, slot + 1, deadline, start, end, cancel,
                                          archive_budget=archive_budget)
                totals += last["archive_bytes"]
                if root_session is not None or root_app is not None or incremental:
                    # Persist the next snapshot before making it visible in the live job.
                    checkpoint = self.get(folder.name)
                    checkpoint["snapshots"].append(last)
                    checkpoint.update(state="PARTIAL", reason="host_interrupted",
                                      remaining_seconds=0, progress=None, active_pid=None)
                    self._write_session(folder, checkpoint)
                self._record("snapshots", last)
                if root_app is not None and last["termination_reason"] in ROOT_TERMINAL_ACCESS:
                    blocked_pids[pid] = last["termination_reason"]
                if root_session is not None and root_session.broken:
                    has_data = any(row["stats"]["captured_bytes"] for row in self.get()["snapshots"])
                    if cancel.is_set():
                        return "CANCELLED", "cancelled"
                    return ("PARTIAL" if has_data else "FAILED"), last["termination_reason"]
                if last["termination_reason"] == "transport_lost" or (
                        target is None and last["termination_reason"] in {"read_failed", "mapping_changed"}):
                    has_data = any(row["stats"]["captured_bytes"] for row in self.get()["snapshots"])
                    return ("PARTIAL" if has_data else "FAILED"), last["termination_reason"]
            if root_app is not None and targets and all(pid in blocked_pids for pid, _ in targets):
                if cancel.is_set():
                    return "CANCELLED", "cancelled"
                has_data = any(row["stats"]["captured_bytes"] for row in self.get()["snapshots"])
                return ("PARTIAL" if has_data else "FAILED"), next(iter(blocked_pids.values()))
        if continuous and time.monotonic() < end and not cancel.is_set():
            now = time.monotonic()
            self._update(state="WAITING", elapsed_seconds=now - start, remaining_seconds=end - now)
            cancel.wait(end - now)
        self._update(elapsed_seconds=time.monotonic() - start)
        if cancel.is_set():
            return "CANCELLED", "cancelled"
        reports = self.get()["snapshots"]
        if not reports:
            return "FAILED", "session_deadline"
        if targets is not None and not any(row["stats"]["captured_bytes"] for row in reports):
            return "FAILED", reports[0]["termination_reason"]
        if not self.get()["skipped"] and all(row["termination_reason"] == "completed" for row in reports):
            return "COMPLETED", "session_deadline" if continuous else "completed"
        return "PARTIAL", "session_deadline" if continuous else reports[0]["termination_reason"]

    def _snapshot(self, pilot, remote, folder, sequence, deadline, start, end, cancel, *, debug=None,
                  archive_budget=None, root=None, byte_budget=DEFAULT_BUDGET, root_app=None, full_metadata=None):
        if full_metadata is not None:
            with TemporaryDirectory(prefix=".full-", dir=folder) as staging:
                return self._collect_snapshot(pilot, remote, folder, sequence, deadline, start, end, cancel,
                                              debug, archive_budget, root, byte_budget, root_app, Path(staging), full_metadata)
        return self._collect_snapshot(pilot, remote, folder, sequence, deadline, start, end, cancel,
                                      debug, archive_budget, root, byte_budget, root_app, None, None)

    def _collect_snapshot(self, pilot, remote, folder, sequence, deadline, start, end, cancel,
                          debug, archive_budget, root, byte_budget, root_app, staging, metadata_limit):
        snapshot_id = uuid.uuid4().hex
        started_at = timestamp()
        began = time.monotonic()
        self._update(state="CAPTURING", sequence=sequence, elapsed_seconds=began - start,
                     remaining_seconds=max(0, end - began), progress=None,
                     active_pid=root[0].children[root[1]].pid if root else debug[1] if debug else None)

        if debug is None:
            def decode(raw, reason):
                return decode_stream(raw, snapshot_id, sequence, reason)
        else:
            package, pid, ticks = debug

            def decode(raw, reason):
                return decode_debug(raw, snapshot_id, reason, package=package, pid=pid, ticks=ticks,
                                    budget=byte_budget, attempt_all_mappings=root_app is not None)

        last_progress = began

        def progress(received):
            nonlocal last_progress
            current = time.monotonic()
            if debug and current - last_progress < 0.2:
                return
            last_progress = current
            try:
                identity, data, regions, _, _, _ = decode(received, "not_attempted")
            except ValueError:
                return  # Final decoding reports the invalid frame.
            if identity:
                elapsed = max(time.monotonic() - began, 0.001)
                self._update(progress=dict(snapshot_stats(regions, len(data), inventory_complete=identity["inventory_complete"]),
                                           bytes_per_second=len(data) / elapsed))

        if root is not None:
            identity, payload, regions, maps, reason, verified = root[0].capture(root[1], sequence, deadline, cancel)
        elif debug is None:
            raw, reason = read_stream(pilot, remote, snapshot_id, sequence, deadline, cancel, progress)
        elif root_app is not None and staging is None:
            raw, reason = (root_app.capture(pid, ticks, snapshot_id, deadline, cancel, progress, byte_budget)
                           if ticks is not None else (b"", root_app.failures[pid]))
        elif staging is not None:
            wire = staging / "wire"
            wire.touch()
            def streamed_progress(size, mapping=None, mappings=None):
                nonlocal last_progress
                now = time.monotonic()
                if now - last_progress >= .2:
                    last_progress = now
                    self._update(progress=dict(stream_bytes=size, decoded=mapping is not None,
                                               mapping=mapping, mappings=mappings,
                                               bytes_per_second=size / max(now - began, .001)))
            reason = (root_app.capture_to(pid, ticks, snapshot_id, deadline, cancel, wire, byte_budget,
                                          streamed_progress)
                      if ticks is not None else root_app.failures[pid])
            self._update(state="FINALIZING")
            payload = staging / "payload"
            with wire.open("rb") as source, payload.open("wb") as sink:
                identity, _, regions, maps, reason, verified = decode_debug(
                    source, snapshot_id, reason, package=package, pid=pid, ticks=ticks,
                    budget=byte_budget, payload_file=sink, progress=streamed_progress, metadata_limit=metadata_limit,
                    attempt_all_mappings=root_app is not None)
            wire.unlink()
        elif ticks is None:
            raw, reason = b"", "target_unverified"
        elif byte_budget == DEFAULT_BUDGET:
            raw, reason = read_debug(pilot, remote, package, pid, ticks, snapshot_id, deadline, cancel, progress)
        else:
            raw, reason = read_debug(pilot, remote, package, pid, ticks, snapshot_id, deadline, cancel, None,
                                     budget=byte_budget)
        if root is None and staging is None:
            identity, payload, regions, maps, reason, verified = decode(raw, reason)
        if root_app is not None:
            identity.update(execution_uid=0, target_uid=root_app.uid, selinux_context=root_app.context,
                            apk_sha256=root_app.apk_digest)
            if ticks is None:
                reason = root_app.failures[pid]
        self._update(state="FINALIZING", progress=None, active_pid=None)
        path = folder / f"{snapshot_id}.tftsnap"
        elapsed = time.monotonic() - began
        length = payload.stat().st_size if staging is not None else len(payload)
        with self.lock:
            device = self.job["device"]
            incremental = self.job["configuration"].get("storage_mode") == "incremental"
        manifest = dict(id=snapshot_id, session_id=folder.name, sequence=sequence, device=device,
                        process=identity, started_at=started_at, finished_at=timestamp(), duration_seconds=elapsed,
                        status="complete" if reason == "completed" else "incomplete",
                        termination_reason=reason, fixture_verified=verified,
                        bytes_per_second=length / elapsed if elapsed else None)
        if staging is not None:
            manifest.update(capture_scope="full", capture_result=("FULL_READABLE" if reason == "completed" else
                            "PARTIAL" if length else "FAILED"), atomic=False)
        if debug:
            manifest["byte_budget"] = byte_budget
        kind = ("root_owned_child" if root else "root_app_process" if root_app else
                "debug_process" if debug else "owned_fixture")
        if incremental:
            report = write_snapshot(path, manifest, payload, regions, maps, kind=kind,
                                    max_archive_bytes=archive_budget, store=self.snapshot_store, cancel=cancel)
            report["archive_bytes"] = report["storage"]["stored_chunk_bytes"] + report["storage"]["metadata_bytes"]
        else:
            report = write_snapshot(path, manifest, payload, regions, maps, kind=kind, max_archive_bytes=archive_budget)
            report["archive_bytes"] = path.stat().st_size
        return report
