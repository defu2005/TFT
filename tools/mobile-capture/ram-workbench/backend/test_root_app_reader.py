import errno
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from owned_archive import inspect_snapshot
from owned_jobs import OwnedJobs, configuration
from root_app_reader import RootAppReader, package_pins


PACKAGE = "org.example.reader"
DIGEST = "a" * 64
REQUEST = dict(target="root_app_process", mode="single", device_id=11, package=PACKAGE,
               pids=[42], start_ticks={"42": 17}, authorized=True, max_capture_seconds=.25)


class RootAppReaderTests(unittest.TestCase):
    def test_pins_and_explicit_capture_confirmation(self):
        self.assertEqual(package_pins([f"{PACKAGE}={DIGEST}"]), {PACKAGE: DIGEST})
        for pins in ([f"{PACKAGE}=xyz"], [f"{PACKAGE}={DIGEST}"] * 2):
            with self.assertRaises(ValueError):
                package_pins(pins)
        for update in (dict(authorized=1), dict(start_ticks={"99": 17}), dict(start_ticks={"42": "17"})):
            with self.assertRaises(ValueError):
                configuration(dict(REQUEST, **update))

    def test_kernel_denial_and_unsupported_are_distinct_from_uid_zero(self):
        device = Mock()
        device.adb_uid = 0
        device.selector = ("-t", "11")
        row = f"package:{PACKAGE} uid:10100"
        device.command.side_effect = ["aarch64", "u:r:su:s0", row, row,
                                      "package:/data/app/example/base.apk", "root-app-reader-v1"]
        with patch("root_app_reader.scoped_device", return_value=device):
            reader = RootAppReader(None, 11, PACKAGE, {PACKAGE: DIGEST}, DIGEST)
        for code, expected in ((77, (None, "permission_denied")), (78, (None, "unsupported")),
                               (75, (None, "process_changed")), (0, (17, "readable"))):
            device.command.side_effect = None
            device.command.return_value = "17"
            with patch("root_app_reader.subprocess.run",
                       return_value=SimpleNamespace(returncode=code, stdout=b"readable")):
                self.assertEqual(reader.probe(42), expected)
        with patch("root_app_reader.subprocess.run") as probe:
            self.assertEqual(reader.probe(42, 19), (None, "process_changed"))
            probe.assert_not_called()

    def test_single_multiple_and_continuous_share_scheduler(self):
        for mode, pids in (("single", [42]), ("single", [42, 43]), ("continuous", [42, 43])):
            with self.subTest(mode=mode, pids=pids), TemporaryDirectory() as temporary:
                folder = Path(temporary)
                reader = Mock(device=SimpleNamespace(model="ares"), uid=10100, context="u:r:su:s0",
                              apk_digest=DIGEST, failures={})
                reader.probe.side_effect = lambda pid, _: (17, "readable") if pid == 42 else (None, "permission_denied")
                reader.capture.side_effect = lambda pid, ticks, nonce, *_: (
                    (f"EXTERNAL {nonce} {pid} {ticks}\nM 1000-1004 rw-p 0 0:0 0 [heap]\n"
                     "MAPS_END\nA 0\nD 0 6869\n").encode(), "timeout")
                jobs = OwnedJobs(folder, reader.device, None, Lock(), root_app_digest=DIGEST,
                                 root_app_pins={PACKAGE: DIGEST})
                args = dict(REQUEST, pids=pids, start_ticks={str(pid): 17 for pid in pids}, mode=mode)
                if mode == "continuous":
                    args.update(duration_seconds=.62, interval_seconds=.31)
                with patch("owned_jobs.RootAppReader", return_value=reader):
                    id = jobs.start(args)["id"]
                    jobs.worker.join(4)
                result = jobs.get(id)
                self.assertEqual(result["state"], "PARTIAL", result)
                self.assertEqual(len(result["snapshots"]), len(pids) * (2 if mode == "continuous" else 1))
                for row in result["snapshots"]:
                    archived = inspect_snapshot(folder / id / (row["id"] + ".tftsnap"))
                    self.assertTrue(archived["verified"])
                    self.assertEqual(row["process"]["execution_uid"], 0)
                    self.assertEqual(row["termination_reason"],
                                     "timeout" if row["process"]["pid"] == 42 else "permission_denied")

    def test_pid_reuse_fails_without_reading_and_storage_failure_is_terminal(self):
        with TemporaryDirectory() as temporary:
            reader = Mock(device=SimpleNamespace(model="ares"), uid=10100, context="u:r:su:s0",
                          apk_digest=DIGEST, failures={})
            reader.probe.return_value = (None, "process_changed")
            jobs = OwnedJobs(Path(temporary), reader.device, None, Lock(), root_app_digest=DIGEST,
                             root_app_pins={PACKAGE: DIGEST})
            with patch("owned_jobs.RootAppReader", return_value=reader):
                id = jobs.start(REQUEST)["id"]
                jobs.worker.join(4)
                self.assertEqual(jobs.get(id)["reason"], "process_changed")
                reader.probe.return_value = (17, "readable")
                with patch("owned_jobs.write_snapshot", side_effect=OSError(errno.EFBIG, "storage limit")):
                    reader.capture.return_value = (b"", "timeout")
                    next_id = jobs.start(REQUEST)["id"]
                    jobs.worker.join(4)
                self.assertEqual(jobs.get(next_id)["reason"], "storage_limit")
            self.assertEqual(reader.capture.call_count, 1)

    def test_cancel_and_lost_transport_keep_published_snapshots(self):
        for stop_reason in ("cancelled", "transport_lost"):
            with self.subTest(reason=stop_reason), TemporaryDirectory() as temporary:
                folder = Path(temporary)
                reader = Mock(device=SimpleNamespace(model="ares"), uid=10100, context="u:r:su:s0",
                              apk_digest=DIGEST, failures={})
                reader.probe.return_value = 17, "readable"
                jobs = OwnedJobs(folder, reader.device, None, Lock(), root_app_digest=DIGEST,
                                 root_app_pins={PACKAGE: DIGEST})
                def capture(pid, ticks, nonce, _deadline, cancel, *_):
                    if reader.capture.call_count > 1:
                        if stop_reason == "cancelled":
                            cancel.set()
                        return b"", stop_reason
                    return ((f"EXTERNAL {nonce} {pid} {ticks}\nM 1000-1002 rw-p 0 0:0 0 [heap]\n"
                             "MAPS_END\nD 0 6869\nDONE\n").encode(), "completed")
                reader.capture.side_effect = capture
                with patch("owned_jobs.RootAppReader", return_value=reader):
                    id = jobs.start(dict(REQUEST, mode="continuous", duration_seconds=.75,
                                         interval_seconds=.375))["id"]
                    jobs.worker.join(4)
                result = jobs.get(id)
                self.assertEqual(result["reason"], stop_reason)
                self.assertEqual(result["state"], "CANCELLED" if stop_reason == "cancelled" else "PARTIAL")
                first = result["snapshots"][0]
                self.assertEqual(first["stats"]["captured_bytes"], 2)
                self.assertTrue(inspect_snapshot(folder / id / (first["id"] + ".tftsnap"))["verified"])
