from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from lldb_jobs import LldbJobs, json_file, remove_forward
from owned_jobs import CaptureBusy


class LldbJobsTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        folder = Path(temporary.name)
        reader = folder / "debug-reader"
        reader.write_bytes(b"reader")
        owned = SimpleNamespace(debug_reader=reader, debug_packages={"org.example.debug"})
        self.jobs = LldbJobs(folder / "evidence", owned, folder / "lldb", "a" * 64)
        self.addCleanup(self.jobs.close)
        self.request = dict(device_id=11, package="org.example.debug", pid=123,
                            authorized=True, attach_seconds=10, session_seconds=30)

    def test_requires_explicit_permission_and_allowlisted_package(self):
        with patch.object(self.jobs, "_operate") as operate:
            for override in (dict(authorized=1), dict(package="other.example.app"), dict(pid=True),
                             dict(attach_seconds=float("nan")), dict(session_seconds=241),
                             dict(command="process attach")):
                with self.subTest(override=override), self.assertRaises(ValueError):
                    self.jobs.start(dict(self.request, **override))
            operate.assert_not_called()
        self.assertEqual(self.jobs.list(), [])

    def test_tracks_independent_pids_and_blocks_duplicate_attach(self):
        entered, release = Event(), Event()

        def hold(*args):
            entered.set()
            if not release.wait(4):
                raise ValueError("Test did not release the worker")
            return "CANCELLED", "cancelled_before_attach"

        with patch.object(self.jobs, "_operate", side_effect=hold):
            try:
                first = self.jobs.start(self.request)
                self.assertTrue(entered.wait(3))
                with self.assertRaises(CaptureBusy):
                    self.jobs.start(self.request)
                second = self.jobs.start(dict(self.request, pid=124))
                self.assertEqual({row["id"] for row in self.jobs.list()}, {first["id"], second["id"]})
                self.assertTrue(self.jobs.detach(first["id"]))
                self.assertFalse(self.jobs.active[second["id"]].stop.is_set())
            finally:
                release.set()
                self.jobs.close()
        self.assertEqual({row["state"] for row in self.jobs.list()}, {"CANCELLED"})

    def test_remote_cleanup_passes_only_the_exact_helper_identity(self):
        nonce = "ramlab-" + "1" * 32
        remote = "/data/app/example/lib/arm64/libram_lab_lldb_server.so"
        address = "unix-abstract://" + nonce
        candidate = f"432 {Path(remote).name} gdbserver {address} --attach 123"
        decoy = f"431 timeout -s HUP 20 {remote} gdbserver {address} --attach 123"
        unrelated = f"433 {Path(remote).name} gdbserver {address} --attach 124"
        scoped = Mock()
        scoped.command.side_effect = ["ares", "\n".join([candidate, decoy, unrelated]), "", "ares", unrelated]
        device = SimpleNamespace(adb="adb", model="ares")
        with patch("lldb_jobs.Pilot", return_value=scoped):
            remote_state = self.jobs._cleanup_remote(device, "usb-device", self.request["package"],
                                                     123, remote, nonce)
        self.assertEqual(remote_state, "exited")
        cleanup = scoped.command.call_args_list[2].args
        self.assertEqual(cleanup[:6], ("shell", "-T", "run-as", self.request["package"], "sh", "-c"))
        self.assertEqual(cleanup[-5:], ("sh", "432", remote, nonce, "123"))

    def test_forward_cleanup_keeps_other_sessions_and_devices(self):
        host = Mock()
        scoped = Mock()
        retained = "device-a tcp:21002 localabstract:other\ndevice-b tcp:21003 localabstract:session"
        host.command.side_effect = [retained + "\ndevice-a tcp:21001 localabstract:session", retained]
        device = SimpleNamespace(adb="adb", model="ares")
        with patch("lldb_jobs.Pilot", side_effect=[host, scoped]):
            self.assertTrue(remove_forward(device, "device-a", "session"))
        scoped.command.assert_called_once_with("forward", "--remove", "tcp:21001", timeout=2)

    def test_recovers_only_expired_crashed_session_and_preserves_stop_report(self):
        self.jobs.owned.pilot = Mock()
        expired, leased = "a" * 32, "b" * 32
        for id, expires in ((expired, 10), (leased, 100)):
            folder = self.jobs.output / id
            folder.mkdir()
            record = dict(id=id, created_at="2026-11-30", reason="host_interrupted", stop_id="1")
            json_file(folder / "forward-recovery.json", dict(serial="usb-device", expires=expires, session=record))
            (folder / "stop-1.json").write_bytes(b"persisted-stop")
            (folder / ".lldb-scratch").mkdir()
        with patch("lldb_jobs.time.time", return_value=30), patch("lldb_jobs.remove_forward", return_value=True) as remove:
            records = self.jobs.list()
        remove.assert_called_once_with(self.jobs.owned.pilot, "usb-device", "ramlab-" + expired)
        self.assertEqual([(row["id"], row["reason"]) for row in records], [(expired, "host_interrupted")])
        recovered = self.jobs.output / expired
        self.assertEqual((recovered / "stop-1.json").read_bytes(), b"persisted-stop")
        self.assertFalse((recovered / "forward-recovery.json").exists())
        self.assertFalse((recovered / ".lldb-scratch").exists())
        self.assertTrue((self.jobs.output / leased / "forward-recovery.json").exists())


if __name__ == "__main__":
    unittest.main()
