from contextlib import nullcontext
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from debug_reader import DEFAULT_BUDGET, decode_debug, packaged_reader
from mobile_pilot import PilotError
from owned_archive import inspect_snapshot
from owned_diff import diff_snapshots
from owned_jobs import OwnedJobs, configuration


PACKAGE = "org.example.authorized"
NONCE = "b" * 32


def frames(nonce, pid, ticks, data=b"hello", terminal=b"DONE\n"):
    return (f"EXTERNAL {nonce} {pid} {ticks}\n".encode()
            + b"M 1000-1005 rw-p 00000000 00:00 0 [heap]\n"
            + b"M 2000-3000 ---p 00000000 00:00 0\nMAPS_END\n"
            + b"A 0\nD 0 " + data.hex().encode() + b"\n"
            + (b"A 1\nE 1 read_failed\n" if terminal == b"DONE\n" else b"")
            + terminal)


class DebugReaderTests(unittest.TestCase):
    def test_packaged_reader_must_match_trusted_local_binary(self):
        path = "/data/app/~~random==/org.example.authorized-abCD=="
        from unittest.mock import Mock
        device = SimpleNamespace(command=Mock(side_effect=[f"package:{path}/base.apk", "a" * 64 + "  path"]))
        relative_path = "lib/arm64/helper.so"
        self.assertEqual(packaged_reader(device, PACKAGE, "a" * 64, relative_path=relative_path), path + "/" + relative_path)
        device.command.side_effect = [f"package:{path}/base.apk", "b" * 64 + "  path"]
        with self.assertRaisesRegex(PilotError, "SHA-256"):
            packaged_reader(device, PACKAGE, "a" * 64, relative_path=relative_path)

    def test_partial_read_preserves_complete_frames_and_identity(self):
        raw = frames(NONCE, 42, 17, b"abc", b"D 0 64")
        args = dict(package=PACKAGE, pid=42, ticks=17)
        identity, payload, rows, _, reason, _ = decode_debug(raw, NONCE, "timeout", **args)
        self.assertEqual(identity["start_ticks"], 17)
        self.assertEqual(payload, b"abc")
        self.assertEqual(reason, "timeout")
        self.assertEqual(rows[0]["status"], "partial")
        self.assertEqual(rows[0]["captured_bytes"], 3)
        self.assertEqual(rows[1]["status"], "not_attempted")
        self.assertFalse(decode_debug(raw, NONCE, "completed", **dict(args, ticks=18))[1])
        raw = frames(NONCE, 42, 17, b"abc", b"E 0 read_failed\nA 1\nE 1 read_failed\nDONE\n")
        self.assertEqual(decode_debug(raw, NONCE, "completed", **args)[4], "region_read_errors")

    def test_budget_controls_terminal_marker_and_archive_size(self):
        budget = 2 * DEFAULT_BUDGET
        header = (f"EXTERNAL {NONCE} 42 17\n"
                  "M 1000-a1000 rw-p 0 0:0 0 [heap]\nMAPS_END\nA 0\n").encode()
        body = (b"D 0 " + b"aa" * 4096 + b"\n") * (budget // 4096)
        raw = header + body + b"LIMIT\n"
        args = dict(package=PACKAGE, pid=42, ticks=17)
        result = decode_debug(raw, NONCE, "completed", **args, budget=budget)
        self.assertEqual((len(result[1]), result[4]), (budget, "byte_budget"))
        default = decode_debug(raw, NONCE, "completed", **args)
        self.assertEqual((len(default[1]), default[4]), (DEFAULT_BUDGET, "read_failed"))

    def test_unattempted_mapping_is_distinct_from_permission_failure(self):
        rows = (f"EXTERNAL {NONCE} 42 17\n"
                "M 1000-2000 rw-p 0 0:0 0\nM 2000-3000 rw-p 0 0:0 0\n"
                "MAPS_END\nA 0\n").encode()
        result = decode_debug(rows, NONCE, "permission_denied", package=PACKAGE, pid=42, ticks=17)
        self.assertEqual([row["status"] for row in result[2]], ["permission_denied", "not_attempted"])

    def test_requires_explicit_allowlist_and_distinct_pids(self):
        config = dict(mode="single", max_capture_seconds=1, target="debug_process", device_id=8,
                      package=PACKAGE, pids=[42, 42])
        with self.assertRaisesRegex(ValueError, "PID"):
            configuration(config)
        config["pids"] = [42]
        with TemporaryDirectory() as temporary:
            jobs = OwnedJobs(Path(temporary), SimpleNamespace(model="ares"), None, Lock())
            with self.assertRaisesRegex(ValueError, "package|Package"):
                jobs.start(config)

    def test_continuous_batch_preserves_other_pid_when_one_is_denied(self):
        with TemporaryDirectory() as temporary:
            folder = Path(temporary)
            jobs = OwnedJobs(folder, SimpleNamespace(model="ares"), None, Lock(),
                             debug_reader=folder / "reader", debug_packages=[PACKAGE])

            def read(_pilot, _worker, package, pid, ticks, nonce, _deadline, _cancel, _progress):
                self.assertEqual(package, PACKAGE)
                if pid == 57:
                    return b"", "permission_denied"
                return frames(nonce, pid, ticks), "completed"

            device = SimpleNamespace(model="ares")
            with patch("owned_jobs.prepare_debug", return_value=nullcontext((device, "./reader", [(42, 17), (57, 22)]))), \
                    patch("owned_jobs.read_debug", side_effect=read):
                identity = jobs.start(dict(mode="continuous", target="debug_process", device_id=8,
                                           package=PACKAGE, pids=[42, 57], max_capture_seconds=0.35,
                                           duration_seconds=0.8, interval_seconds=0.4))["id"]
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline and jobs.get(identity)["state"] not in {"PARTIAL", "FAILED", "COMPLETED"}:
                    time.sleep(0.025)
                job = jobs.get(identity)
            jobs.close()
            self.assertEqual(job["state"], "PARTIAL", job)
            reports = job["snapshots"]
            self.assertEqual([(row["sequence"], row["process"]["pid"]) for row in reports],
                             [(1, 42), (1, 57), (2, 42), (2, 57)])
            self.assertEqual([row["stats"]["captured_bytes"] for row in reports], [5, 0, 5, 0])
            self.assertEqual(reports[1]["termination_reason"], "permission_denied")
            session = folder / identity
            self.assertEqual(json.loads((session / "session.json").read_bytes())["state"], "PARTIAL")
            archives = [session / f"{row['id']}.tftsnap" for row in reports]
            self.assertEqual(inspect_snapshot(archives[0], view=(0x1000, 0))["view"]["hex"], "68 65 6c 6c 6f")
            self.assertTrue(inspect_snapshot(archives[2])["verified"])
            self.assertEqual(diff_snapshots(archives[0], archives[2])["totals"]["compared_bytes"], 5)
            with self.assertRaisesRegex(ValueError, "same debug process"):
                diff_snapshots(archives[0], archives[1])


if __name__ == "__main__":
    unittest.main()
