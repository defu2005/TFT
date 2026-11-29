"""Process selection and ADB lifetime checks using a simulated device."""
import unittest
from unittest.mock import patch

import process_maps
from mobile_pilot import PilotError


def stat_line(pid=42, ticks="123456", command="fixture (with) spaces"):
    return f"{pid} ({command}) " + " ".join(["S"] + ["0"] * 18 + [ticks])


class Device:
    def __init__(self, uid="2000"):
        self.uid = uid
        self.calls = []
        self.maps_need_root = False
        self.root_error = False
        self.denied_root = False

    def pilot(self, adb="adb", model="ares", selector=("-d",)):
        device = self

        class FakePilot:
            def __init__(self):
                self.adb, self.model, self.selector = adb, model, selector

            def check_device(self):
                device.calls.append((self.selector, ("check-device",)))

            def command(self, *args):
                device.calls.append((self.selector, args))
                if args == ("get-serialno",):
                    return "fixture-serial"
                if args == ("shell", "id", "-u"):
                    return device.uid
                if args == ("root",):
                    if device.denied_root:
                        return "adbd cannot run as root in production builds"
                    device.uid = "0"
                    if device.root_error:
                        raise PilotError("simulated timeout after adbd restarted")
                    return "restarting adbd as root"
                if args == ("unroot",):
                    device.uid = "2000"
                    return "restarting adbd as non root"
                if args == ("wait-for-device",):
                    return ""
                if args == ("shell", "ps", "-A", "-o", "PID,NAME"):
                    return "PID NAME\n42 owned.fixture"
                if args == ("shell", "cat", "/proc/42/stat"):
                    return stat_line()
                if args == ("shell", "cat", "/proc/42/maps"):
                    if device.maps_need_root and device.uid != "0":
                        raise PilotError("simulated maps permission denied")
                    return "700000000000-700000001000 rw-p 00000000 00:00 0 [heap]"
                raise AssertionError(args)

        return FakePilot()


class MappingTests(unittest.TestCase):
    def test_mapping_address_and_fingerprint_are_lossless(self):
        line = "a0000000001000-a0000000002000 rw-p 00000000 00:00 0 [heap]"
        row = process_maps.mapping_rows(line)[0]
        self.assertEqual(row["start"], "0xa0000000001000")
        self.assertEqual(row["end"], "0xa0000000002000")
        self.assertEqual(row["bytes"], 4096)
        self.assertEqual(len(row["mapping_id"]), 64)
        changed = process_maps.mapping_rows(line.replace("rw-p", "r--p"))[0]
        self.assertNotEqual(row["mapping_id"], changed["mapping_id"])
        changed_file = process_maps.mapping_rows(line.replace("[heap]", "/tmp/fixture"))[0]
        self.assertNotEqual(row["mapping_id"], changed_file["mapping_id"])

    def test_malformed_maps_are_not_reported_as_complete(self):
        for line in ("not a mapping", "1000-0000 rw-p 0 00:00 0", "0-10000000000000000 rw-p 0 00:00 0"):
            with self.subTest(line=line), self.assertRaises(PilotError):
                process_maps.mapping_rows(line)

    def test_mapping_retains_file_identity_without_numeric_precision_loss(self):
        row = process_maps.mapping_rows(
            "a0000000001000-a0000000002000 r-xp 0020000000000001 08:01 9007199254740993 /data/app/fixture lib.so (deleted)"
        )[0]
        self.assertEqual(row["pathname"], "/data/app/fixture lib.so (deleted)")
        self.assertEqual(row["file_offset"], "0x20000000000001")
        self.assertEqual(row["device"], "08:01")
        self.assertEqual(row["inode"], "9007199254740993")

    def test_process_identity_handles_parentheses_in_comm(self):
        identity = process_maps.process_identity(Device().pilot(), 42, "owned.fixture")
        self.assertEqual(identity["start_time_ticks"], "123456")

    def test_boolean_pid_is_not_a_process_selection(self):
        with self.assertRaises(ValueError):
            process_maps.process_identity(Device().pilot(), True, "owned.fixture")

    def test_inspection_restores_shell_and_reports_snapshot_identity(self):
        device = Device()
        device.maps_need_root = True
        with patch.object(process_maps, "Pilot", device.pilot):
            result = process_maps.inspect(device.pilot(), 42, "owned.fixture")
        self.assertEqual(result["start_time_ticks"], "123456")
        self.assertEqual(result["access"], "root")
        self.assertEqual(result["max_snapshot_bytes"], 64 * 1024 * 1024)
        self.assertEqual(device.uid, "2000")
        root_calls = [(selector, args) for selector, args in device.calls if args in (("root",), ("unroot",))]
        self.assertEqual(root_calls, [(("-s", "fixture-serial"), ("root",)), (("-s", "fixture-serial"), ("unroot",))])


class AccessTests(unittest.TestCase):
    def test_current_permissions_do_not_request_root(self):
        device = Device()
        with patch.object(process_maps, "Pilot", device.pilot):
            with process_maps.process_access(device.pilot()) as (scoped, uid):
                self.assertEqual(uid, 2000)
                self.assertEqual(scoped.selector, ("-s", "fixture-serial"))
        self.assertNotIn(("root",), [args for _, args in device.calls])

    def test_exception_during_capture_restores_shell(self):
        device = Device()
        with patch.object(process_maps, "Pilot", device.pilot):
            with self.assertRaisesRegex(ValueError, "capture failure"):
                with process_maps.process_access(device.pilot(), require_root=True) as (_, uid):
                    self.assertEqual(uid, 0)
                    raise ValueError("capture failure")
        self.assertEqual(device.uid, "2000")

    def test_root_command_failure_after_restart_restores_shell(self):
        device = Device()
        device.root_error = True
        with patch.object(process_maps, "Pilot", device.pilot):
            with self.assertRaisesRegex(PilotError, "simulated timeout"):
                with process_maps.process_access(device.pilot(), require_root=True):
                    self.fail("the failed command must not yield access")
        self.assertEqual(device.uid, "2000")

    def test_preexisting_root_session_is_preserved(self):
        device = Device(uid="0")
        with patch.object(process_maps, "Pilot", device.pilot):
            with process_maps.process_access(device.pilot(), require_root=True) as (_, uid):
                self.assertEqual(uid, 0)
        self.assertEqual(device.uid, "0")
        self.assertNotIn(("unroot",), [args for _, args in device.calls])

    def test_unavailable_root_reports_failure_without_capture(self):
        device = Device()
        device.denied_root = True
        with patch.object(process_maps, "Pilot", device.pilot):
            with self.assertRaises(PilotError):
                with process_maps.process_access(device.pilot(), require_root=True):
                    self.fail("root was not available")
        self.assertEqual(device.uid, "2000")


if __name__ == "__main__":
    unittest.main()
