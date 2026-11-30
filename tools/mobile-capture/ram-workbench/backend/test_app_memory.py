"""Unit tests for package diagnostics; Android transport is mocked."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app_memory import app_maps, app_profile, installed_packages, package_catalog, parse_meminfo, scoped_device
from mobile_pilot import PilotError

SAMPLE = """Applications Memory Usage (in Kilobytes):
** MEMINFO in pid 123 [com.example.app] **
 App Summary
 TOTAL PSS: 1200 TOTAL RSS: 2500 TOTAL SWAP PSS: 12
** MEMINFO in pid 456 [com.example.app:worker] **
 App Summary
 TOTAL: 800 TOTAL SWAP PSS: 0
** MEMINFO in pid 789 [com.example.app:isolated] **
 unrecognized or missing metrics
"""


class AppMemoryTests(unittest.TestCase):
    def test_multiple_processes_and_unknown_metrics(self):
        rows = parse_meminfo(SAMPLE)
        self.assertEqual([row["pid"] for row in rows], [123, 456, 789])
        self.assertEqual([row["pss_kb"] for row in rows], [1200, 800, None])
        self.assertEqual([row["rss_kb"] for row in rows], [2500, None, None])
        self.assertEqual([row["swap_pss_kb"] for row in rows], [12, 0, None])
        self.assertEqual(rows[-1]["status"], "unavailable")

    def test_no_process_is_not_a_zero_memory_measurement(self):
        self.assertEqual(parse_meminfo("No process found for: com.example.app"), [])

    def test_unrecognized_report_rejected(self):
        with self.assertRaises(PilotError):
            parse_meminfo("Permission Denial")

    def test_duplicate_pid_rejected(self):
        with self.assertRaises(PilotError):
            parse_meminfo(SAMPLE + "\n** MEMINFO in pid 123 [other] **\n TOTAL: 1")

    def test_package_catalog_filters_and_deduplicates(self):
        device = SimpleNamespace(command=lambda *a, **k: "package:com.example.app\npackage:android\npackage:com.example.app\npackage:bad;id")
        self.assertEqual(installed_packages(device), ["android", "com.example.app"])

    def test_invalid_target_arguments_rejected_before_adb(self):
        for name in ("com.example;id", "../etc", "--all", "", None):
            with self.subTest(name=name), patch("app_memory.scoped_device") as mock:
                with self.assertRaises(ValueError):
                    app_profile(None, {"device_id": 1, "package": name})
                mock.assert_not_called()
        with self.assertRaises(ValueError):
            package_catalog(None, {"device_id": 1, "pid": 123})
        with self.assertRaises(ValueError):
            scoped_device(None, True)

    def test_package_not_installed_rejected(self):
        with patch("app_memory.scoped_device") as device:
            device.return_value.command.return_value = "package:android"
            with self.assertRaises(ValueError):
                app_profile(None, {"device_id": 1, "package": "com.example.app"})
            self.assertEqual(device.return_value.command.call_count, 1)

    def test_profile_uses_only_standard_diagnostics(self):
        with patch("app_memory.scoped_device") as device:
            device.return_value.command.side_effect = ["package:com.example.app", SAMPLE]
            report = app_profile(None, {"device_id": 1, "package": "com.example.app"})
            self.assertEqual(report["reported_process_count"], 3)
            self.assertEqual(report["measured_pss_count"], 2)
            self.assertEqual(report["reported_pss_sum_kb"], 2000)
            self.assertFalse(report["raw_memory_bytes"])
            device.return_value.command.assert_called_with("shell", "dumpsys", "meminfo", "-s", "com.example.app", timeout=15)

    def test_maps_only_for_reported_process_with_shell_rights(self):
        request = {"device_id": 7, "package": "com.example.app", "pid": 123, "name": "com.example.app"}
        with patch("app_memory.scoped_device") as device:
            device.return_value.command.side_effect = [
                "package:com.example.app", SAMPLE,
                "1000-2000 rw-p 00000000 00:00 0 [heap]\n",
                "PID NAME\n123 com.example.app\n",
            ]
            result = app_maps(None, request)
            self.assertEqual(result["counts"], {"rw-p": 1})
            self.assertEqual(result["regions"][0]["bytes"], 4096)
            self.assertFalse(result["raw_memory_bytes"])
            self.assertEqual(result["access"], "shell")
            self.assertEqual(device.return_value.command.call_count, 4)

    def test_maps_refuses_unreported_or_denied_process(self):
        request = {"device_id": 7, "package": "com.example.app", "pid": 999, "name": "other"}
        with patch("app_memory.scoped_device") as device:
            device.return_value.command.side_effect = ["package:com.example.app", SAMPLE]
            with self.assertRaises(ValueError):
                app_maps(None, request)
            self.assertEqual(device.return_value.command.call_count, 2)
        request.update(pid=123, name="com.example.app")
        with patch("app_memory.scoped_device") as device:
            device.return_value.command.side_effect = ["package:com.example.app", SAMPLE, PilotError("denied")]
            with self.assertRaisesRegex(PilotError, "ADB shell"):
                app_maps(None, request)
            self.assertEqual(device.return_value.command.call_count, 3)

    def test_maps_discards_exited_process(self):
        request = {"device_id": 7, "package": "com.example.app", "pid": 123, "name": "com.example.app"}
        with patch("app_memory.scoped_device") as device:
            device.return_value.command.side_effect = [
                "package:com.example.app", SAMPLE, "1000-2000 rw-p 00000000 00:00 0", "PID NAME\n123 other"]
            with self.assertRaises(ValueError):
                app_maps(None, request)

    def test_device_scope_and_shell_required(self):
        pilot = SimpleNamespace(adb="adb", model="ares")
        with patch("app_memory.device_catalog", return_value=[{"id": 7}]), patch("app_memory.Pilot") as factory:
            factory.return_value.command.side_effect = ["ares", "2000"]
            self.assertIs(scoped_device(pilot, 7), factory.return_value)
            factory.assert_called_once_with("adb", "ares", ("-t", "7"))
            factory.return_value.command.side_effect = ["ares", "0"]
            with self.assertRaises(PilotError):
                scoped_device(pilot, 7)
            with self.assertRaises(PilotError):
                scoped_device(pilot, 8)


if __name__ == "__main__":
    unittest.main()
