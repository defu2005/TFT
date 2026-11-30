import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from lldb_session_export import collect, detach_live, export_live, MAX_MODULES, MAX_THREADS


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.lldb = SimpleNamespace(eStateStopped=5, SBDebugger=SimpleNamespace(GetVersionString=lambda: "LLDB test"))
        self.thread = Mock()
        self.thread.IsValid.return_value = True
        self.thread.GetThreadID.return_value = 9007199254740993
        self.thread.GetName.return_value = None
        self.thread.GetStopReason.return_value = 3
        self.module = Mock()
        self.module.IsValid.return_value = True
        self.module.GetPlatformFileSpec.return_value.GetFilename.return_value = "libdemo.so"
        self.module.GetUUIDString.return_value = "abcd"
        self.process = Mock()
        self.process.IsValid.return_value = True
        self.process.GetState.return_value = 5
        self.process.GetProcessID.return_value = 42
        self.process.GetUniqueID.return_value = 7
        self.process.GetStopID.return_value = 2
        self.process.GetPluginName.return_value = "gdb-remote"
        self.process.IsLiveDebugSession.return_value = True
        self.process.GetNumThreads.return_value = 1
        self.process.GetThreadAtIndex.return_value = self.thread
        self.target = Mock()
        self.target.IsValid.return_value = True
        self.target.GetProcess.return_value = self.process
        self.target.GetTriple.return_value = "aarch64-unknown-linux-android"
        self.target.GetPlatform.return_value.GetName.return_value = "remote-android"
        self.target.GetNumModules.return_value = 1
        self.target.GetModuleAtIndex.return_value = self.module
        self.debugger = Mock()
        self.debugger.GetSelectedTarget.return_value = self.target

    def report(self):
        return collect(self.debugger, self.lldb, "org.example.app", 42)

    def test_metadata_and_precision(self):
        report = self.report()
        self.assertEqual(report["rows"], [["thread", "9007199254740993", None, "stop_reason=3"],
                                           ["module", "0", "libdemo.so", "abcd"]])
        self.assertFalse(report["raw_capture"])
        self.assertFalse(report["session"]["package_ownership_verified"])
        self.assertEqual(report["session"]["pid"], "42")
        self.process.ReadMemory.assert_not_called()
        self.process.Continue.assert_not_called()
        self.process.Stop.assert_not_called()
        self.target.Attach.assert_not_called()

    def test_denies_running_core_wrong_pid_and_platform(self):
        for obj, method, bad, good in ((self.process, "GetState", 6, 5),
                                       (self.process, "IsLiveDebugSession", False, True),
                                       (self.process, "GetProcessID", 43, 42),
                                       (self.target, "GetTriple", "x86_64-linux-gnu", "aarch64-unknown-linux-android")):
            with self.subTest(method=method):
                if method == "GetTriple":
                    self.target.GetPlatform.return_value.GetName.return_value = "host"
                getattr(obj, method).return_value = bad
                with self.assertRaises(ValueError):
                    self.report()
                getattr(obj, method).return_value = good
        self.process.GetThreadAtIndex.assert_not_called()

    def test_old_api_requires_remote_android_stopped_plugin_without_core_check(self):
        self.process.IsLiveDebugSession = None
        self.process.GetCoreFile = None
        self.process.GetPluginName.return_value = "elf-core"
        with self.assertRaisesRegex(ValueError, "not a verified live"):
            self.report()
        self.process.GetPluginName.return_value = "gdb-remote"
        self.assertEqual(self.report()["session"]["live_check"], "android_remote_plugin_and_stop")
        self.process.GetCoreFile = Mock()
        self.process.GetCoreFile.return_value.IsValid.return_value = False
        self.assertEqual(self.report()["session"]["live_check"], "remote_plugin_and_no_core")

    def test_caps_and_unavailable_entries(self):
        self.process.GetNumThreads.return_value = MAX_THREADS + 1
        self.target.GetNumModules.return_value = MAX_MODULES + 1
        self.thread.IsValid.return_value = False
        report = self.report()
        self.assertTrue(report["truncated"])
        self.assertEqual(len(report["rows"]), MAX_MODULES)
        self.assertEqual(report["session"]["unavailable_entries"], MAX_THREADS)
        self.assertEqual(self.process.GetThreadAtIndex.call_count, MAX_THREADS)

    def test_stop_change_rejected(self):
        self.process.GetStopID.side_effect = [2, 3]
        with self.assertRaisesRegex(ValueError, "changed"):
            self.report()

    def test_detach_requires_the_current_session_id(self):
        result = Mock()
        args = "--authorized --package org.example.app --pid 42 --session "
        with patch.dict(sys.modules, {"lldb": self.lldb}):
            detach_live(self.debugger, args + "8", result, {})
            self.process.Detach.assert_not_called()
            self.process.Detach.return_value.Success.return_value = True
            detach_live(self.debugger, args + "7", result, {})
        self.process.Detach.assert_called_once_with()
        result.SetError.assert_called_once()
        result.AppendMessage.assert_called_once()

    def test_export_confirmation_and_no_overwrite(self):
        with TemporaryDirectory() as directory, patch.dict(sys.modules, {"lldb": self.lldb}):
            path = Path(directory) / "report.json"
            result = Mock()
            command = f'--package org.example.app --pid 42 --output "{path}"'
            export_live(self.debugger, command, result, {})
            result.SetError.assert_called_once()
            self.assertFalse(path.exists())
            export_live(self.debugger, "--authorized " + command, result, {})
            self.assertEqual(json.loads(path.read_bytes())["schema"], "tft.lab.lldb-session.v1")
            original = path.read_bytes()
            export_live(self.debugger, "--authorized " + command, result, {})
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(result.SetError.call_count, 2)
            result.AppendMessage.assert_called_once()


if __name__ == "__main__":
    unittest.main()
