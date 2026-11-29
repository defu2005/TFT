"""Exercise the local HTTP contract without running ADB or a phone."""
import hashlib
import http.client
import json
from pathlib import Path
import tempfile
from threading import Event, Lock, Thread
import time
import unittest
from unittest.mock import patch
import zipfile

import server
from mobile_pilot import PilotError


class QuietHandler(server.Handler):
    def log_message(self, format, *args):
        pass


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="ram-http-test-")
        self.httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
        self.httpd.host = f"127.0.0.1:{self.httpd.server_port}"
        self.httpd.output = Path(self.temp.name)
        self.httpd.capture_lock = Lock()
        self.httpd.pilot = type("FakePilot", (), {"model": "fixture"})()
        self.httpd.process_snapshot = self.httpd.output / "helper"
        server.configure_jobs(self.httpd)
        self.thread = Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.httpd.jobs.close()
        self.httpd.shutdown()
        self.thread.join(timeout=3)
        self.httpd.server_close()
        self.temp.cleanup()

    def request(self, method, path, body=None, origin=True):
        connection = http.client.HTTPConnection("127.0.0.1", self.httpd.server_port, timeout=3)
        headers = {}
        if body is not None:
            body = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        if origin:
            headers["Origin"] = f"http://{self.httpd.host}"
        connection.request(method, path, body=body, headers=headers)
        result = connection.getresponse()
        payload = result.read()
        status, kind = result.status, result.getheader("Content-Type")
        connection.close()
        return status, json.loads(payload) if kind.startswith("application/json") else payload

    def fake_capture(self, pilot, binary, destination, request):
        self.assertEqual(binary, self.httpd.process_snapshot)
        self.assertEqual(request["kind"], "process")
        # A payload larger than the streaming copy buffer exercises the download.
        data = bytes(range(256)) * 513
        (destination / "snapshot.bin").write_bytes(data)
        return {
            "kind": "process", "process": {"pid": 42, "name": "owned.fixture", "start_time_ticks": "7"},
            "bytes": len(data), "requested_bytes": len(data), "missing_bytes": 0,
            "status": "complete", "verified_file": True, "sha256": hashlib.sha256(data).hexdigest(),
            "segments": [{"address": "0x1000", "requested_bytes": len(data), "bytes": len(data), "file_offset": 0, "error": None}],
        }

    def test_capture_history_report_and_download_round_trip(self):
        with patch.object(server, "capture_process_snapshot", side_effect=self.fake_capture):
            status, report = self.request("POST", "/api/runs", {"kind": "process"})
        self.assertEqual(status, 201)
        self.assertEqual(report["device"], "fixture")
        status, history = self.request("GET", "/api/runs")
        self.assertEqual(status, 200)
        self.assertEqual(history[0]["process"]["pid"], 42)
        self.assertNotIn("segments", history[0])
        status, detail = self.request("GET", f"/api/runs/{report['id']}")
        self.assertEqual(status, 200)
        self.assertEqual(detail["segments"], report["segments"])
        status, data = self.request("GET", f"/api/runs/{report['id']}/snapshot")
        self.assertEqual(status, 200)
        self.assertEqual(len(data), report["bytes"])
        self.assertEqual(hashlib.sha256(data).hexdigest(), report["sha256"])

    def test_process_capture_requires_local_origin(self):
        with patch.object(server, "capture_process_snapshot") as capture:
            status, _ = self.request("POST", "/api/runs", {"kind": "process"}, origin=False)
        self.assertEqual(status, 403)
        capture.assert_not_called()

    def test_history_does_not_expose_an_unpublished_staging_report(self):
        staging = self.httpd.output / ("." + "a" * 32)
        staging.mkdir()
        (staging / "report.json").write_text('{"partially_written":', encoding="utf-8")
        status, history = self.request("GET", "/api/runs")
        self.assertEqual(status, 200)
        self.assertEqual(history, [])

    def test_unknown_kind_does_not_run_the_synthetic_pilot(self):
        status, _ = self.request("POST", "/api/runs", {"kind": "typo"})
        self.assertEqual(status, 400)
        self.assertEqual(list(self.httpd.output.iterdir()), [])

    def test_invalid_body_releases_device_lock(self):
        status, _ = self.request("POST", "/api/runs", [])
        self.assertEqual(status, 400)
        self.assertFalse(self.httpd.capture_lock.locked())

    def test_stale_selection_cleans_staging_and_releases_lock(self):
        with patch.object(server, "capture_process_snapshot", side_effect=ValueError("process changed")):
            status, report = self.request("POST", "/api/runs", {"kind": "process"})
        self.assertEqual(status, 400)
        self.assertIn("process changed", report["error"])
        self.assertEqual(list(self.httpd.output.iterdir()), [])
        self.assertFalse(self.httpd.capture_lock.locked())

    def test_transport_failure_is_not_published_as_a_snapshot(self):
        with patch.object(server, "capture_process_snapshot", side_effect=PilotError("USB unavailable")):
            status, _ = self.request("POST", "/api/runs", {"kind": "process"})
        self.assertEqual(status, 503)
        self.assertEqual(list(self.httpd.output.iterdir()), [])
        self.assertFalse(self.httpd.capture_lock.locked())

    def test_overlapping_device_actions_are_rejected(self):
        self.httpd.capture_lock.acquire()
        try:
            self.assertEqual(self.request("POST", "/api/runs", {"kind": "process"})[0], 409)
        finally:
            self.httpd.capture_lock.release()

    def test_device_reads_queue_behind_an_active_operation(self):
        called = Event()
        replies = []

        def list_processes(_pilot):
            called.set()
            return [{"pid": 42, "name": "owned.fixture"}]

        self.httpd.capture_lock.acquire()
        with patch.object(server, "processes", side_effect=list_processes):
            worker = Thread(target=lambda: replies.append(self.request("GET", "/api/processes")), daemon=True)
            worker.start()
            try:
                self.assertFalse(called.wait(timeout=0.05))
            finally:
                self.httpd.capture_lock.release()
            worker.join(timeout=3)
        self.assertFalse(worker.is_alive())
        self.assertEqual(replies[0][0], 200)
        self.assertTrue(called.is_set())

    @staticmethod
    def full_request():
        return {"kind": "process_full", "pid": 42, "name": "owned.fixture",
                "start_time_ticks": "7", "use_root": False}

    def fake_full_capture(self, pilot, binary, destination, request, *, progress=None, cancel=None):
        self.assertEqual(binary, self.httpd.process_snapshot)
        self.assertEqual(request["kind"], "process_full")
        data = b"fixture-full-process-memory"
        report = {
            "kind": "process_full", "format": "tft-ram-snapshot", "format_version": 1,
            "id": request["id"], "time": request["time"], "device": request["device"],
            "process": {"pid": 42, "name": "owned.fixture", "start_time_ticks": "7"},
            "bytes": len(data), "requested_bytes": len(data), "missing_bytes": 0,
            "status": "cancelled" if cancel and cancel.is_set() else "complete",
            "verified_file": True, "memory_sha256": hashlib.sha256(data).hexdigest(),
            "regions": [{"index": 1}], "segments": [{"address": "0x1000"}], "chunks": [{"index": 1}],
        }
        progress({"phase": "packing", "bytes": len(data), "requested_bytes": len(data),
                  "completed_regions": 1, "total_regions": 1})
        with zipfile.ZipFile(destination / "snapshot.tftsnap", "w", allowZip64=True) as archive:
            archive.writestr("memory.bin", data)
            archive.writestr("manifest.json", json.dumps(report))
        return report

    def wait_job(self, job_id):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            status, job = self.request("GET", f"/api/jobs/{job_id}")
            self.assertEqual(status, 200)
            if job["state"] != "running":
                return job
            time.sleep(0.01)
        self.fail("capture job did not finish")

    def test_full_capture_is_async_resumable_and_downloads_one_archive(self):
        started, proceed = Event(), Event()

        def delayed(*args, **kwargs):
            started.set()
            self.assertTrue(proceed.wait(3))
            return self.fake_full_capture(*args, **kwargs)

        with patch.object(server, "capture_full_process_snapshot", side_effect=delayed):
            try:
                status, job = self.request("POST", "/api/runs", self.full_request())
                self.assertEqual(status, 202)
                self.assertTrue(started.wait(2))
                self.assertEqual(job["state"], "running")
                self.assertEqual(job["process"]["name"], "owned.fixture")
                self.assertTrue(self.httpd.capture_lock.locked())
                self.assertEqual(self.request("GET", "/api/jobs")[1][0]["id"], job["id"])
                self.assertEqual(self.request("GET", "/api/runs")[1], [])
                self.assertEqual(self.request("POST", "/api/runs", self.full_request())[0], 409)
                self.assertEqual(self.request("POST", "/api/process-maps", {"pid": 42, "name": "owned.fixture"})[0], 409)
            finally:
                proceed.set()
            completed = self.wait_job(job["id"])
        self.assertEqual(completed["state"], "complete")
        self.assertFalse(self.httpd.capture_lock.locked())
        report = completed["report"]
        self.assertEqual(report["id"], job["id"])
        self.assertEqual(report["device"], "fixture")
        status, data = self.request("GET", f"/api/runs/{job['id']}/snapshot")
        self.assertEqual(status, 200)
        self.assertTrue(data.startswith(b"PK"))
        from io import BytesIO
        with zipfile.ZipFile(BytesIO(data)) as archive:
            self.assertEqual(archive.read("memory.bin"), b"fixture-full-process-memory")
            manifest = json.loads(archive.read("manifest.json"))
            self.assertEqual(manifest["id"], report["id"])
        folder = self.httpd.output / job["id"]
        self.assertEqual({path.name for path in folder.iterdir()}, {"report.json", "snapshot.tftsnap"})
        history = self.request("GET", "/api/runs")[1]
        self.assertEqual(history[0]["kind"], "process_full")
        for key in ("regions", "segments", "chunks"):
            self.assertNotIn(key, history[0])
        self.assertNotIn("report", self.request("GET", "/api/jobs")[1][0])
        self.assertNotIn("report", self.httpd.jobs.get(job["id"]))
        self.assertEqual(self.httpd.jobs.get(job["id"])["report_id"], job["id"])

    def test_cancel_is_available_while_capture_holds_device_lock(self):
        started = Event()

        def wait_for_cancel(*args, **kwargs):
            started.set()
            self.assertTrue(kwargs["cancel"].wait(3))
            return self.fake_full_capture(*args, **kwargs)

        with patch.object(server, "capture_full_process_snapshot", side_effect=wait_for_cancel):
            status, job = self.request("POST", "/api/runs", self.full_request())
            self.assertEqual(status, 202)
            self.assertTrue(started.wait(2))
            self.assertTrue(self.httpd.capture_lock.locked())
            self.assertEqual(self.request("POST", f"/api/jobs/{job['id']}/cancel", {}, origin=False)[0], 403)
            status, stopped = self.request("POST", f"/api/jobs/{job['id']}/cancel", {})
            self.assertEqual(status, 200)
            self.assertTrue(stopped["cancel_requested"])
            completed = self.wait_job(job["id"])
        self.assertEqual(completed["report"]["status"], "cancelled")
        self.assertFalse(self.httpd.capture_lock.locked())
        self.assertEqual(self.request("GET", f"/api/runs/{job['id']}/snapshot")[0], 200)

    def test_failed_async_capture_cleans_staging_and_releases_device(self):
        with patch.object(server, "capture_full_process_snapshot", side_effect=PilotError("USB disconnected")):
            status, job = self.request("POST", "/api/runs", self.full_request())
            self.assertEqual(status, 202)
            completed = self.wait_job(job["id"])
        self.assertEqual(completed["state"], "failed")
        self.assertIn("USB disconnected", completed["error"])
        self.assertFalse(self.httpd.capture_lock.locked())
        self.assertEqual(self.request("GET", "/api/runs")[1], [])
        self.assertEqual(list(self.httpd.output.iterdir()), [])

    def test_full_capture_validates_identity_before_starting(self):
        invalid = self.full_request()
        invalid.pop("start_time_ticks")
        with patch.object(server, "capture_full_process_snapshot") as capture:
            self.assertEqual(self.request("POST", "/api/runs", invalid)[0], 400)
            self.assertEqual(self.request("POST", "/api/runs", self.full_request(), origin=False)[0], 403)
        capture.assert_not_called()
        self.assertEqual(self.request("GET", "/api/jobs")[1], [])
        self.assertFalse(self.httpd.capture_lock.locked())

    def test_unknown_job_and_cancel_are_not_found(self):
        job_id = "a" * 32
        self.assertEqual(self.request("GET", f"/api/jobs/{job_id}")[0], 404)
        self.assertEqual(self.request("POST", f"/api/jobs/{job_id}/cancel", {})[0], 404)
        self.assertFalse(self.httpd.capture_lock.locked())

    def test_full_capture_cannot_publish_report_without_archive(self):
        with patch.object(server, "capture_full_process_snapshot", return_value={"kind": "process_full"}):
            status, job = self.request("POST", "/api/runs", self.full_request())
            self.assertEqual(status, 202)
            completed = self.wait_job(job["id"])
        self.assertEqual(completed["state"], "failed")
        self.assertEqual(self.request("GET", "/api/runs")[1], [])
        self.assertFalse(self.httpd.capture_lock.locked())

    def test_server_shutdown_rejects_a_late_new_capture(self):
        self.httpd.jobs.close()
        with patch.object(server, "capture_full_process_snapshot") as capture:
            status, response = self.request("POST", "/api/runs", self.full_request())
        self.assertEqual(status, 409)
        self.assertIn("đang dừng", response["error"])
        capture.assert_not_called()
        self.assertEqual(self.httpd.jobs.list(), [])
        self.assertFalse(self.httpd.capture_lock.locked())

    def test_complete_archive_survives_history_metadata_write_failure(self):
        with patch.object(server, "capture_full_process_snapshot", side_effect=self.fake_full_capture), patch.object(
                server.json, "dump", side_effect=OSError("disk full while saving report")):
            status, job = self.request("POST", "/api/runs", self.full_request())
            self.assertEqual(status, 202)
            completed = self.wait_job(job["id"])
        self.assertEqual(completed["state"], "failed")
        saved = self.httpd.output / ("." + job["id"]) / "snapshot.tftsnap"
        self.assertTrue(saved.is_file())
        self.assertIn(str(saved), completed["error"])
        with zipfile.ZipFile(saved) as archive:
            self.assertEqual(archive.read("memory.bin"), b"fixture-full-process-memory")
        self.assertEqual(self.request("GET", "/api/runs")[1], [])
        self.assertFalse(self.httpd.capture_lock.locked())

    def test_complete_archive_survives_final_directory_rename_failure(self):
        with patch.object(server, "capture_full_process_snapshot", side_effect=self.fake_full_capture), patch.object(
                Path, "rename", side_effect=OSError("directory rename failed")):
            status, job = self.request("POST", "/api/runs", self.full_request())
            self.assertEqual(status, 202)
            completed = self.wait_job(job["id"])
        saved = self.httpd.output / ("." + job["id"]) / "snapshot.tftsnap"
        self.assertEqual(completed["state"], "failed")
        self.assertTrue(saved.is_file())
        self.assertIn(str(saved), completed["error"])
        self.assertEqual(self.request("GET", "/api/runs")[1], [])
        self.assertFalse(self.httpd.capture_lock.locked())


if __name__ == "__main__":
    unittest.main()
