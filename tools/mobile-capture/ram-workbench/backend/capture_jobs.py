"""Run a long capture without tying its lifetime to one HTTP connection."""
from copy import deepcopy
from datetime import datetime
from threading import Event, Lock, Thread
import traceback
import uuid

from mobile_pilot import PilotError


class CaptureBusy(Exception):
    pass


class CaptureJobs:
    """One device operation at a time; bounded, in-memory job status history."""

    def __init__(self, device_lock, runner):
        self.device_lock = device_lock
        self.runner = runner
        self.lock = Lock()
        self.jobs = {}
        self.closed = False

    @staticmethod
    def _public(job, include_report=True):
        return deepcopy({key: value for key, value in job.items()
                         if not key.startswith("_") and (include_report or key != "report")})

    def list(self):
        with self.lock:
            return [self._public(job, include_report=False) for job in reversed(self.jobs.values())]

    def get(self, job_id):
        with self.lock:
            if job_id not in self.jobs:
                raise KeyError(job_id)
            return self._public(self.jobs[job_id])

    def start(self, request):
        if not self.device_lock.acquire(blocking=False):
            raise CaptureBusy("Đang có một thao tác trên thiết bị. Hãy chờ hoặc dừng lượt chụp đang chạy.")
        job_id = uuid.uuid4().hex
        try:
            job = {
                "id": job_id, "kind": "process_full", "state": "running",
                "process": {key: request[key] for key in ("pid", "name", "start_time_ticks")},
                "created_at": datetime.now().astimezone().isoformat(),
                "cancel_requested": False,
                "progress": {"phase": "preparing", "bytes": 0, "requested_bytes": 0,
                             "completed_regions": 0, "total_regions": 0},
                "_cancel": Event(),
            }
            # Non-daemon: a server shutdown still allows root/device cleanup.
            thread = Thread(target=self._run, args=(job_id, deepcopy(request)),
                            name=f"ram-capture-{job_id[:8]}", daemon=False)
            job["_thread"] = thread
            with self.lock:
                if self.closed:
                    raise CaptureBusy("Máy chủ đang dừng, không nhận lượt chụp mới.")
                for old_id in list(self.jobs):
                    if len(self.jobs) < 30:
                        break
                    if self.jobs[old_id]["state"] != "running":
                        del self.jobs[old_id]
                self.jobs[job_id] = job
            thread.start()
        except Exception:
            with self.lock:
                self.jobs.pop(job_id, None)
            self.device_lock.release()
            raise
        return self.get(job_id)

    def cancel(self, job_id):
        with self.lock:
            if job_id not in self.jobs:
                raise KeyError(job_id)
            job = self.jobs[job_id]
            if job["state"] == "running":
                job["cancel_requested"] = True
                job["_cancel"].set()
            return self._public(job)

    def close(self):
        """Request cooperative cancellation; workers finish their cleanup."""
        with self.lock:
            self.closed = True
            for job in self.jobs.values():
                if job["state"] == "running":
                    job["cancel_requested"] = True
                    job["_cancel"].set()

    def _run(self, job_id, request):
        with self.lock:
            cancel = self.jobs[job_id]["_cancel"]

        def progress(update):
            with self.lock:
                self.jobs[job_id]["progress"].update(deepcopy(update))

        result = {"state": "failed", "error": "Lượt chụp bị gián đoạn."}
        try:
            report = self.runner(job_id, request, progress, cancel)
            # Reports may contain many MiB of mappings/segments. Keep them on
            # disk and load only the requested report in the HTTP handler.
            result = {"state": "complete", "report_id": job_id,
                      "capture_status": report.get("status")}
        except (ValueError, PilotError) as exc:
            result = {"state": "failed", "error": str(exc)}
        except OSError:
            result = {"state": "failed", "error": "Không lưu được file snapshot. Kiểm tra dung lượng và quyền ghi."}
        except Exception:
            traceback.print_exc()
            result = {"state": "failed", "error": "Lượt chụp gặp lỗi nội bộ. Xem thông báo trong cửa sổ máy chủ."}
        finally:
            with self.lock:
                # No client can observe completion while the device is still locked.
                self.device_lock.release()
                self.jobs[job_id].update(result)
                self.jobs[job_id]["finished_at"] = datetime.now().astimezone().isoformat()
                self.jobs[job_id].pop("_thread", None)
