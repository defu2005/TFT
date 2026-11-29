"""Exercise the local HTTP contract without running ADB or a phone."""
import hashlib
import http.client
import json
from pathlib import Path
import tempfile
from threading import Event, Lock, Thread
import unittest
from unittest.mock import patch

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
        self.thread = Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        self.thread.start()

    def tearDown(self):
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


if __name__ == "__main__":
    unittest.main()
