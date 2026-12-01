"""Schedule single and repeated self-snapshots on one device."""
from copy import deepcopy
from datetime import datetime, timezone
import errno
import json
import logging
import math
import shutil
from threading import Event, Lock, Thread
import time
import uuid

from fixture_history import DEFAULT_LIMIT, archive_budget
from mobile_pilot import PilotError
from owned_archive import encode, snapshot_stats
from fixture_session import write_fixture_snapshot
from owned_reader import decode_stream, prepare, read_stream

MAX_SLOTS = 120
DISK_RESERVE = 2 * 1024 * 1024
SESSION_LIMIT = 64 * 1024 * 1024


class CaptureBusy(Exception):
    pass


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def configuration(request):
    mode = request.get("mode")
    if mode not in ("single", "continuous"):
        raise ValueError("Chọn chế độ chụp một lần hoặc chụp lặp.")
    limits = {"max_capture_seconds": (0.01, 60)}
    if mode == "continuous":
        limits.update(duration_seconds=(0.1, 3600), interval_seconds=(0.1, 3600))
    required = set(limits) | {"mode"}
    if not required <= request.keys() <= required | {"device_id", "target", "storage_mode"}:
        raise ValueError("Thông số capture không hợp lệ.")
    storage_mode = request.get("storage_mode", "full")
    if storage_mode not in ("full", "incremental") or (storage_mode == "incremental" and mode != "continuous"):
        raise ValueError("Lưu delta chỉ khả dụng trong phiên chụp lặp.")
    if request.get("target", "permission_probe") != "permission_probe":
        raise ValueError("Hãy chọn tiến trình mẫu của Lab.")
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
    def __init__(self, output, pilot, binary, device_lock, *, history_limit=DEFAULT_LIMIT):
        if type(history_limit) is not int or history_limit < 0:
            raise ValueError("History limit must be a nonnegative integer")
        self.history_limit = history_limit
        self.output = output
        self.output.mkdir(exist_ok=True)
        self.pilot = pilot
        self.binary = binary
        self.device_lock = device_lock
        self.lock = Lock()
        self.job = None
        self.cancel_event = Event()
        self.worker = None
        self.closing = False
        self.clock = None
        self.pending_cleanup = {}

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
            latest = max(self.output.glob("*/session.json"), key=lambda path: path.stat().st_mtime, default=None)
        else:
            latest = self.output / job_id / "session.json"
        return json.loads(latest.read_bytes()) if latest and latest.is_file() else None

    def start(self, request):
        config = configuration(request)
        with self.lock:
            if self.closing or not self.device_lock.acquire(blocking=False):
                raise CaptureBusy("Thiết bị đang dùng cho một yêu cầu khác.")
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

    def _run(self, job_id, config, cancel):
        folder = self.output / job_id
        state, reason = "FAILED", "read_failed"
        try:
            folder.mkdir()
            with prepare(self.pilot, self.binary, job_id, cancel, device_id=config.get("device_id"),
                         cleanup=self.pending_cleanup) as (pilot, remote):
                state, reason = self._capture(pilot, remote, folder, config, cancel)
        except (ValueError, OSError, PilotError) as exc:
            if cancel.is_set():
                state, reason = "CANCELLED", "cancelled"
            else:
                state = "PARTIAL" if self.get(job_id)["snapshots"] else "FAILED"
                reason = ("storage_limit" if isinstance(exc, OSError) and
                          exc.errno in {errno.ENOSPC, errno.EDQUOT, errno.EFBIG} else str(exc))
        finally:
            # Publish terminal state only after the session manifest is on disk.
            self._update(state="FINALIZING")
            result = dict(self.get(job_id), state=state, reason=reason, finished_at=timestamp(), remaining_seconds=0)
            try:
                pending = folder / "session.tmp"
                pending.write_bytes(encode(result))
                pending.replace(folder / "session.json")
            except OSError:
                logging.exception("Could not finalize the owned capture session")
                result.update(state="FAILED", reason="session_manifest_write_failed")
            finally:
                self._update(**result)
                self.device_lock.release()

    def _capture(self, pilot, remote, folder, config, cancel):
        continuous = config["mode"] == "continuous"
        maximum = config["max_capture_seconds"]
        duration = config.get("duration_seconds", maximum)
        interval = config.get("interval_seconds", duration)
        start = time.monotonic()
        end = start + duration
        with self.lock:
            self.clock = (start, end)
        totals = 0
        last = None
        baseline_id = None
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
            budget = archive_budget(self.output, SESSION_LIMIT - totals, self.history_limit)
            self._update(storage=budget)
            if shutil.disk_usage(folder).free < DISK_RESERVE or not budget["remaining_archive_bytes"]:
                self._record("skipped", dict(sequence=slot + 1, reason="storage_limit"))
                return ("PARTIAL" if last else "FAILED"), "storage_limit"
            try:
                last = self._snapshot(pilot, remote, folder, slot + 1, min(end, now + maximum),
                                      start, end, cancel, max_archive_bytes=budget["remaining_archive_bytes"],
                                      baseline_id=baseline_id if incremental else None)
            except OSError as exc:
                if exc.errno not in {errno.ENOSPC, errno.EDQUOT, errno.EFBIG}:
                    raise
                self._record("skipped", dict(sequence=slot + 1, reason="storage_limit"))
                return ("PARTIAL" if last else "FAILED"), "storage_limit"
            totals += last["archive_bytes"]
            if incremental and last["storage_mode"] == "full":
                baseline_id = last["id"]
            self._record("snapshots", last)
            budget["history_archive_bytes"] += last["archive_bytes"]
            budget["remaining_archive_bytes"] -= last["archive_bytes"]
            self._update(storage=budget)
            if last["termination_reason"] in {"read_failed", "mapping_changed"}:
                has_data = any(row["stats"]["captured_bytes"] for row in self.get()["snapshots"])
                return ("PARTIAL" if has_data else "FAILED"), last["termination_reason"]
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
        if not self.get()["skipped"] and all(row["termination_reason"] == "completed" for row in reports):
            return "COMPLETED", "session_deadline" if continuous else "completed"
        return "PARTIAL", "session_deadline" if continuous else reports[0]["termination_reason"]

    def _snapshot(self, pilot, remote, folder, sequence, deadline, start, end, cancel, *,
                  max_archive_bytes=None, baseline_id=None):
        snapshot_id = uuid.uuid4().hex
        started_at = timestamp()
        began = time.monotonic()
        self._update(state="CAPTURING", sequence=sequence, elapsed_seconds=began - start,
                     remaining_seconds=max(0, end - began), progress=None)

        def progress(received):
            try:
                identity, data, regions, _, reason, _ = decode_stream(received, snapshot_id, sequence, "not_attempted")
            except ValueError:
                return  # Final decoding reports the invalid frame.
            if identity:
                elapsed = max(time.monotonic() - began, 0.001)
                self._update(progress=dict(snapshot_stats(regions, len(data)),
                                           inventory_complete=identity["inventory_complete"],
                                           bytes_per_second=len(data) / elapsed))

        raw, reason = read_stream(pilot, remote, snapshot_id, sequence, deadline, cancel, progress)
        identity, payload, regions, maps, reason, verified = decode_stream(raw, snapshot_id, sequence, reason)
        self._update(state="FINALIZING", progress=None)
        elapsed = time.monotonic() - began
        manifest = dict(id=snapshot_id, session_id=folder.name, sequence=sequence, device=self.pilot.model,
                        process=identity, started_at=started_at, finished_at=timestamp(), duration_seconds=elapsed,
                        status="complete" if reason == "completed" else "incomplete",
                        termination_reason=reason, fixture_verified=verified,
                        bytes_per_second=len(payload) / elapsed if elapsed else None)
        return write_fixture_snapshot(folder, snapshot_id, manifest, payload, regions, maps,
                                      baseline_id=baseline_id, max_archive_bytes=max_archive_bytes,
                                      disk_reserve=DISK_RESERVE)
