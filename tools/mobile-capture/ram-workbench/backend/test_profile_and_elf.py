from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace, ModuleType
import json
import os
import sys
import time
import unittest
from unittest.mock import Mock, patch

from elf_details import details, SYMBOLS
from perfetto_profile import (ProfileStopped, capture_profile, profile_configuration,
                              record_trace, remote_state, trace_config)

CONFIG = dict(target="perfetto_profile", mode="continuous", device_id=7,
              package="org.example.app", duration_seconds=2, interval_seconds=0.5,
              consent_system_counters=True)


class ProfileTests(unittest.TestCase):
    def test_startup_removes_only_stale_perfetto_staging(self):
        from owned_jobs import OwnedJobs
        from threading import Lock
        with TemporaryDirectory() as directory:
            root = Path(directory)
            stale = root / ("a" * 32) / ".perfetto-old"
            fresh = stale.with_name(".perfetto-current")
            unrelated = root / "other" / ".perfetto-old"
            for path in (stale, fresh, unrelated):
                path.mkdir(parents=True)
            previous = time.time() - 7200
            for path in (stale, unrelated):
                os.utime(path, (previous, previous))
            OwnedJobs(root, None, None, Lock())
            self.assertFalse(stale.exists())
            self.assertTrue(fresh.exists())
            self.assertTrue(unrelated.exists())

    def test_consent_and_bounds(self):
        self.assertEqual(profile_configuration(CONFIG), CONFIG)
        for extra in ({"consent_system_counters": False}, {"duration_seconds": 61},
                      {"interval_seconds": 0.1}, {"duration_seconds": float("nan")},
                      {"interval_seconds": 3}, {"device_id": True}, {"pids": [1]},
                      {"package": "bad'package"}):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                profile_configuration(dict(CONFIG, **extra))
        text = trace_config(CONFIG, "ramlab-test").decode()
        self.assertIn("trigger_timeout_ms: 10000", text)
        self.assertIn('unique_session_name: "ramlab-test"', text)
        self.assertIn("proc_stats_poll_ms: 500", text)
        self.assertIn("linux.process_stats", text)
        self.assertNotIn(CONFIG["package"], text)
        self.assertNotIn("linux.ftrace", text)

    def test_remote_state_requires_session_table_and_exact_name(self):
        name = "ramlab-test"
        header = "TRACING SESSIONS:\n ID"
        table = "TRACING SESSIONS:\nID UID STATE BUF DUR NAME\n"
        device = SimpleNamespace(command=Mock(side_effect=[header, table + "1 2000 STARTED 8192 10 ramlab-test-more",
                                                             table + "2 2000 STARTED 8192 10 ramlab-test"]))
        self.assertEqual([remote_state(device, name) for _ in range(3)], ["unverified", "absent", "present"])

    def test_record_cancel_before_spawn(self):
        cancel = Event()
        cancel.set()
        with TemporaryDirectory() as directory, patch("perfetto_profile.subprocess.Popen") as spawn:
            with self.assertRaises(ProfileStopped):
                record_trace(None, Path(directory) / "trace", CONFIG, cancel)
            spawn.assert_not_called()

    def test_capture_filters_report_and_removes_trace(self):
        fake = ModuleType("app_memory")
        fake.scoped_device = Mock(return_value=SimpleNamespace(adb_uid=2000,
                                                             command=Mock(return_value="30")))
        fake.installed_packages = Mock(return_value=[CONFIG["package"]])
        phases = []
        with TemporaryDirectory() as directory:
            folder = Path(directory)

            def record(device, path, config, cancel):
                path.write_bytes(b"temporary trace")

            report = dict(rows=[["1", "3"], ["2", "3"], ["2", "4"]], truncated=False,
                          source={"sha256": "a" * 64, "size_bytes": 15}, raw_capture=False)
            with patch.dict(sys.modules, {"app_memory": fake}), \
                    patch("perfetto_profile.record_trace", side_effect=record), \
                    patch("perfetto_profile.analyze", return_value=report):
                summary = capture_profile(None, Path("trusted-tool"), folder, CONFIG, Event(), phases.append)
            self.assertEqual(phases, ["CAPTURING", "FINALIZING"])
            self.assertEqual((summary["rows"], summary["processes"]), (3, 2))
            self.assertIsNone(summary["capture"]["coverage"])
            self.assertEqual([p.name for p in folder.iterdir()], ["profile.json"])
            self.assertFalse(json.loads((folder / "profile.json").read_bytes())["capture"]["trace_retained"])

    def test_root_and_uninstalled_rejected(self):
        fake = ModuleType("app_memory")
        fake.scoped_device = Mock(return_value=SimpleNamespace(adb_uid=0))
        fake.installed_packages = Mock(return_value=[])
        with patch.dict(sys.modules, {"app_memory": fake}), patch("perfetto_profile.record_trace") as record:
            with self.assertRaisesRegex(ValueError, "UID 2000"):
                capture_profile(None, None, None, CONFIG, Event(), Mock())
            fake.scoped_device.return_value = SimpleNamespace(adb_uid=2000, command=Mock(return_value="30"))
            with self.assertRaisesRegex(ValueError, "not installed"):
                capture_profile(None, None, None, CONFIG, Event(), Mock())
            record.assert_not_called()


class Header(dict):
    def __init__(self, name, **fields):
        super().__init__(fields)
        self.name = name


class ElfTests(unittest.TestCase):
    def test_embedded_symbols_and_cu(self):
        symbol = Header("demo", st_info={"type": "STT_FUNC"}, st_value=16, st_size=8, st_shndx=1)
        table = Header(".symtab", sh_type="SHT_SYMTAB")
        table.num_symbols = lambda: 1
        table.iter_symbols = lambda: iter([symbol])
        cu = Header("cu", version=5)
        cu.cu_offset = 16
        cu.get_top_DIE = lambda: SimpleNamespace(attributes={"DW_AT_name": SimpleNamespace(value=b"C:\\private\\demo.c")})
        cu.iter_DIEs = lambda: iter(())
        elf = Mock()
        elf.num_segments.return_value = 1
        elf.get_segment.return_value = dict(p_type="PT_LOAD", p_offset=0, p_filesz=4, p_memsz=8, p_flags=5)
        elf.header = {"e_type": "ET_DYN"}
        elf.has_dwarf_info.return_value = True
        elf.get_dwarf_info.return_value.iter_CUs.return_value = iter([cu])
        elf.get_dwarf_info.return_value.line_program_for_CU.return_value = None
        rows, truncated = details(elf, [table])
        self.assertFalse(truncated)
        self.assertEqual(len(rows), 3)
        self.assertIn("demo.c", rows[-1][1])
        self.assertNotIn("private", rows[-1][1])
        elf.get_dwarf_info.assert_called_once_with(relocate_dwarf_sections=False, follow_links=False)

    def test_compressed_dwarf_not_loaded(self):
        elf = Mock()
        elf.num_segments.return_value = 0
        elf.has_dwarf_info.return_value = True
        section = Header(".zdebug_info", sh_type="SHT_PROGBITS", sh_flags=0, sh_size=16)
        rows, truncated = details(elf, [section])
        self.assertTrue(truncated)
        self.assertIn("Skipped", rows[0][1])
        elf.get_dwarf_info.assert_not_called()

    def test_symbol_limit(self):
        elf = Mock()
        elf.num_segments.return_value = 0
        elf.has_dwarf_info.return_value = False
        table = Header(".dynsym", sh_type="SHT_DYNSYM")
        table.num_symbols = lambda: SYMBOLS + 1
        symbol = Header("sym", st_info={"type": "STT_FUNC"}, st_value=0, st_size=0, st_shndx=1)
        table.iter_symbols = lambda: iter([symbol] * (SYMBOLS + 1))
        rows, truncated = details(elf, [table])
        self.assertTrue(truncated)
        self.assertEqual(len(rows), SYMBOLS + 1)


if __name__ == "__main__":
    unittest.main()
