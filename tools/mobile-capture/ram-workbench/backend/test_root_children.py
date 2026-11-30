from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from types import SimpleNamespace
from contextlib import nullcontext
import time
import unittest
from unittest.mock import patch

from owned_archive import inspect_snapshot
from owned_diff import diff_snapshots
from owned_jobs import OwnedJobs, configuration
from root_children import Child, decode_root_frame

TOKEN = "a" * 32
DIGEST = "b" * 64


class RootChildTests(unittest.TestCase):
    def test_only_child_count_is_accepted(self):
        request = dict(device_id=1, target="root_owned_child", child_count=2,
                       mode="single", max_capture_seconds=1)
        self.assertEqual(configuration(request), request)
        for extra in ({"pids": [12]}, {"package": "org.example.app"}, {"address": "1000"},
                      {"child_count": 5}, {"child_count": True}):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                configuration(dict(request, **extra))
        with TemporaryDirectory() as directory:
            jobs = OwnedJobs(Path(directory), SimpleNamespace(model="ares"), None, Lock())
            with self.assertRaisesRegex(ValueError, "root child"):
                jobs.start(request)

    def test_missing_partial_and_verified_bytes(self):
        child = Child(0, 11, 0x1000)
        for reason in ("unsupported", "permission_denied", "read_failed"):
            identity, payload, rows, _, state, verified = decode_root_frame(
                child, TOKEN, 1, f"ERROR 0 1 {reason}".encode())
            self.assertEqual((payload, state, verified), (b"", reason, False))
            self.assertFalse(identity["inventory_complete"])
            self.assertFalse(identity["controlled_prefix_verified"])
            self.assertEqual(rows[0]["captured_bytes"], 0)
        partial = decode_root_frame(child, TOKEN, 1, b"DATA 0 1 1212")
        self.assertEqual(partial[1], b"\x12\x12")
        self.assertEqual(partial[4], "partial_read")
        self.assertEqual(partial[2][0]["status"], "partial")
        self.assertTrue(partial[0]["controlled_prefix_verified"])
        self.assertFalse(partial[0]["controlled_data_verified"])
        wrong_prefix = decode_root_frame(child, TOKEN, 1, b"DATA 0 1 1200")
        self.assertEqual(wrong_prefix[4], "controlled_pattern_mismatch")
        self.assertFalse(wrong_prefix[0]["controlled_prefix_verified"])
        full = decode_root_frame(child, TOKEN, 1, b"DATA 0 1 " + b"12" * 4096)
        self.assertEqual(len(full[1]), 4096)
        self.assertTrue(full[0]["controlled_data_verified"])
        self.assertEqual(full[4], "completed")
        wrong = decode_root_frame(child, TOKEN, 1, b"DATA 0 1 " + b"ff" * 4096)
        self.assertEqual(wrong[4], "controlled_pattern_mismatch")
        self.assertEqual(wrong[1], b"\xff" * 4096)
        self.assertFalse(wrong[0]["controlled_data_verified"])
        self.assertEqual(decode_root_frame(child, TOKEN, 1, b"DATA 1 1 12")[1], b"")

    def test_multi_child_schedule_archive_and_diff(self):
        class Session:
            children = [Child(0, 11, 0x1000), Child(1, 12, 0x1000)]
            targets = [(11, 0), (12, 1)]
            broken = False

            def capture(self, index, sequence, deadline, cancel):
                value = (17 * (index + 1) + sequence) & 255
                frame = f"DATA {index} {sequence} ".encode() + f"{value:02x}".encode() * 4096
                return decode_root_frame(self.children[index], TOKEN, sequence, frame)

        with TemporaryDirectory() as directory:
            output = Path(directory)
            jobs = OwnedJobs(output, SimpleNamespace(model="ares"), None, Lock(), root_child_digest=DIGEST)
            with patch("owned_jobs.prepare_root_children", return_value=nullcontext(Session())):
                session = jobs.start(dict(device_id=1, target="root_owned_child", child_count=2,
                                          mode="continuous", max_capture_seconds=0.7,
                                          interval_seconds=0.8, duration_seconds=1.6))["id"]
                deadline = time.monotonic() + 5
                restarted = OwnedJobs(output, SimpleNamespace(model="ares"), None, Lock())
                while not (checkpoint := restarted.get(session)) and time.monotonic() < deadline:
                    time.sleep(0.02)
                self.assertIsNotNone(checkpoint)
                self.assertEqual((checkpoint["state"], checkpoint["reason"]), ("PARTIAL", "host_interrupted"))
                self.assertTrue(checkpoint["snapshots"])
                for row in checkpoint["snapshots"]:
                    self.assertTrue(inspect_snapshot(output / session / f"{row['id']}.tftsnap")["verified"])
                while jobs.get(session)["state"] not in ("COMPLETED", "PARTIAL", "FAILED") and time.monotonic() < deadline:
                    time.sleep(0.02)
                job = jobs.get(session)
            jobs.close()
            self.assertEqual(job["state"], "COMPLETED", job)
            reports = job["snapshots"]
            self.assertEqual([(row["sequence"], row["process"]["pid"]) for row in reports],
                             [(1, 11), (1, 12), (2, 11), (2, 12)])
            self.assertTrue(all(row["kind"] == "root_owned_child" and row["stats"]["captured_bytes"] == 4096
                                and row["process"]["controlled_prefix_verified"]
                                and row["stats"]["total_mapped_byte_coverage"] is None for row in reports))
            archives = [output / session / f"{row['id']}.tftsnap" for row in reports]
            self.assertTrue(inspect_snapshot(archives[0])["verified"])
            self.assertEqual(diff_snapshots(archives[0], archives[2])["totals"]["changed_bytes"], 4096)
            with self.assertRaisesRegex(ValueError, "same Lab-owned child"):
                diff_snapshots(archives[0], archives[1])


if __name__ == "__main__":
    unittest.main()
