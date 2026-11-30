from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from mobile_pilot import PilotError
from reader_access import debug_targets, reader_access


class ReaderAccessTests(unittest.TestCase):
    def test_adb_shell_does_not_establish_root_or_memory_access(self):
        device = SimpleNamespace(adb_uid=2000, command=Mock(side_effect=["1", "Enforcing"]))
        with patch("reader_access.scoped_device", return_value=device):
            result = reader_access(None, {"device_id": 6}, {"org.example.debug"})
        self.assertEqual(result["device"], dict(root="not_verified", build_debuggable=True, selinux="Enforcing"))
        self.assertEqual(result["modes"]["shell"]["execution_uid"], 2000)
        self.assertEqual(result["modes"]["root"]["memory_access"], "not_available")
        self.assertEqual(result["modes"]["debug"]["memory_access"], "requires_target_probe")
        commands = [call.args for call in device.command.call_args_list]
        self.assertEqual(commands, [("shell", "getprop", "ro.debuggable"), ("shell", "getenforce")])

    def test_uid_zero_confirms_root_separately_from_memory_access(self):
        device = SimpleNamespace(adb_uid=0, command=Mock(side_effect=["1", "Enforcing"]))
        with patch("reader_access.scoped_device", return_value=device):
            result = reader_access(None, {"device_id": 6}, {"org.example.debug"})
        self.assertEqual(result["adb"], {"uid": 0, "mode": "root"})
        self.assertEqual(result["device"]["root"], "confirmed_by_adb")
        self.assertEqual(result["modes"]["root"]["execution_uid"], 0)
        self.assertEqual(result["modes"]["root"]["memory_access"], "not_available")

    def test_su_identity_probe_does_not_change_adb_or_memory_access(self):
        device = SimpleNamespace(adb_uid=2000, command=Mock(side_effect=["1", "0", "Enforcing"]))
        with patch("reader_access.scoped_device", return_value=device):
            result = reader_access(None, {"device_id": 6, "probe_root": True}, {"org.example.debug"})
        self.assertEqual(result["adb"], {"uid": 2000, "mode": "shell"})
        self.assertEqual(result["device"]["root"], "confirmed_by_su")
        self.assertEqual(result["root_probe"], {"method": "su", "status": "verified", "uid": 0})
        self.assertEqual(result["modes"]["root"]["execution_uid"], 0)
        self.assertEqual(result["modes"]["root"]["memory_access"], "not_available")
        self.assertEqual(result["modes"]["debug"]["memory_access"], "requires_target_probe")
        self.assertEqual(device.command.call_args_list[1].args, ("shell", "su", "-c", "'id -u'"))
        self.assertEqual(device.command.call_args_list[1].kwargs, {"timeout": 8})

    def test_failed_or_nonzero_su_identity_is_not_root(self):
        for value in (PilotError("not authorized"), "2000", "0\nextra"):
            with self.subTest(value=value):
                device = SimpleNamespace(adb_uid=2000, command=Mock(side_effect=["1", value, "Enforcing"]))
                with patch("reader_access.scoped_device", return_value=device):
                    result = reader_access(None, {"device_id": 6, "probe_root": True}, set())
                self.assertEqual(result["device"]["root"], "not_verified")
                self.assertEqual(result["root_probe"], {"method": "su", "status": "unconfirmed", "uid": None})
                self.assertIsNone(result["modes"]["root"]["execution_uid"])
                self.assertEqual(result["modes"]["root"]["memory_access"], "not_available")

    def test_explicit_probe_is_not_repeated_if_adb_already_root(self):
        device = SimpleNamespace(adb_uid=0, command=Mock(side_effect=["1", "Enforcing"]))
        with patch("reader_access.scoped_device", return_value=device):
            result = reader_access(None, {"device_id": 6, "probe_root": True}, set())
        self.assertEqual(result["root_probe"], {"method": "adb", "status": "verified", "uid": 0})
        self.assertEqual(device.command.call_count, 2)

    def test_rejects_non_boolean_or_unexpected_probe_fields(self):
        for request in ({"device_id": 6, "probe_root": "yes"},
                        {"device_id": 6, "probe_root": True, "command": "id"},
                        {"probe_root": True}):
            with self.subTest(request=request), patch("reader_access.scoped_device") as scoped:
                with self.assertRaises(ValueError):
                    reader_access(None, request, set())
                scoped.assert_not_called()

    def test_debug_process_catalog_requires_run_as_and_filters_exact_processes(self):
        request = {"device_id": 6, "package": "org.example.debug"}
        allowed = {request["package"]}
        ps = [{"pid": 11, "name": "org.example.debug"}, {"pid": 12, "name": "org.example.debug:worker"},
              {"pid": 13, "name": "org.example.debug2"}]
        with patch("reader_access.scoped_device", return_value=SimpleNamespace(adb_uid=2000)), \
                patch("reader_access.debug_uid", return_value=10100) as run_as, \
                patch("reader_access.processes", return_value=ps):
            with self.assertRaisesRegex(ValueError, "Package"):
                debug_targets(None, request, set())
            run_as.assert_not_called()
            result = debug_targets(None, request, allowed)
            run_as.assert_called_once()
            self.assertEqual(result["processes"], ps[:2])
            self.assertEqual(result["memory_access"], "unverified_until_capture")
            run_as.side_effect = PilotError("permission denied")
            with self.assertRaisesRegex(PilotError, "permission denied"):
                debug_targets(None, request, allowed)


if __name__ == "__main__":
    unittest.main()
