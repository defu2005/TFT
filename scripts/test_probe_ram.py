"""Kiểm thử probe-ram.py. Không cần game: dùng ô c_int32 trong chính tiến trình test.

Chạy (Windows): python scripts/test_probe_ram.py -v
Trên hệ không phải Windows bộ test bị bỏ qua vì probe-ram.py dùng ctypes.windll.
"""

import ctypes
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

if sys.platform != "win32":
    raise unittest.SkipTest("probe-ram.py chỉ chạy trên Windows (ctypes.windll)")

_spec = importlib.util.spec_from_file_location(
    "probe_ram", os.path.join(os.path.dirname(os.path.abspath(__file__)), "probe-ram.py")
)
probe = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(probe)

PID = os.getpid()
CREATE_TIME = probe.process_create_time(PID)


def read_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def write_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f)


class BuildStateTests(unittest.TestCase):
    def setUp(self):
        self.handle = probe.open_process(PID)
        self.cells = (ctypes.c_int32 * 2)()
        self.addr = ctypes.addressof(self.cells)

    def tearDown(self):
        probe.kernel32.CloseHandle(self.handle)

    def config(self, **keys):
        return {"pid": PID, "process_create_time": CREATE_TIME, **keys}

    def test_single_address_in_range_is_read(self):
        self.cells[0] = 42
        state = probe.build_state(self.handle, self.config(gold_addr=hex(self.addr)), PID, CREATE_TIME)
        self.assertEqual(state["gold"], 42)
        self.assertNotIn("error", state)

    def test_out_of_range_is_null(self):
        self.cells[0] = 5000
        state = probe.build_state(self.handle, self.config(gold_addr=hex(self.addr)), PID, CREATE_TIME)
        self.assertIsNone(state["gold"])

    def test_two_addresses_agree_gives_value(self):
        self.cells[0] = 17
        self.cells[1] = 17
        cfg = self.config(gold_addrs=[hex(self.addr), hex(self.addr + 4)])
        state = probe.build_state(self.handle, cfg, PID, CREATE_TIME)
        self.assertEqual(state["gold"], 17)

    def test_two_addresses_disagree_gives_null(self):
        self.cells[0] = 17
        self.cells[1] = 18
        cfg = self.config(gold_addrs=[hex(self.addr), hex(self.addr + 4)])
        state = probe.build_state(self.handle, cfg, PID, CREATE_TIME)
        self.assertIsNone(state["gold"])

    def test_stale_process_reports_offsets_stale(self):
        cfg = {"pid": PID, "process_create_time": CREATE_TIME - 100, "gold_addr": hex(self.addr)}
        state = probe.build_state(self.handle, cfg, PID, CREATE_TIME)
        self.assertEqual(state["error"], "offsets-stale")
        self.assertIsNone(state["gold"])

    def test_no_offsets_reports_no_offsets(self):
        state = probe.build_state(self.handle, self.config(), PID, CREATE_TIME)
        self.assertEqual(state["error"], "no-offsets")


class ConfirmationAndReasonTests(unittest.TestCase):
    def setUp(self):
        self.handle = probe.open_process(PID)
        self.cells = (ctypes.c_int32 * 2)()
        self.addr = ctypes.addressof(self.cells)

    def tearDown(self):
        probe.kernel32.CloseHandle(self.handle)

    def cfg(self, **keys):
        return {"pid": PID, "process_create_time": CREATE_TIME, **keys}

    def test_unconfirmed_until_second_distinct_value(self):
        cfg = self.cfg(gold_addr=hex(self.addr))
        seen = {}
        self.cells[0] = 42
        s1 = probe.build_state(self.handle, cfg, PID, CREATE_TIME, seen)
        self.assertIsNone(s1["gold"])
        self.assertEqual(s1["reasons"]["gold"], "unconfirmed")
        s2 = probe.build_state(self.handle, cfg, PID, CREATE_TIME, seen)  # cùng một giá trị: vẫn chưa xác nhận
        self.assertIsNone(s2["gold"])
        self.cells[0] = 43
        s3 = probe.build_state(self.handle, cfg, PID, CREATE_TIME, seen)
        self.assertEqual(s3["gold"], 43)
        self.assertIsNone(s3["reasons"]["gold"])

    def test_out_of_range_reason(self):
        self.cells[0] = 5000
        state = probe.build_state(self.handle, self.cfg(gold_addr=hex(self.addr)), PID, CREATE_TIME, {})
        self.assertIsNone(state["gold"])
        self.assertEqual(state["reasons"]["gold"], "out-of-range")

    def test_disagree_and_no_offset_reasons(self):
        self.cells[0] = 17
        self.cells[1] = 18
        cfg = self.cfg(gold_addrs=[hex(self.addr), hex(self.addr + 4)])
        state = probe.build_state(self.handle, cfg, PID, CREATE_TIME)
        self.assertEqual(state["reasons"]["gold"], "disagree")
        self.assertEqual(state["reasons"]["hp"], "no-offset")

    def test_without_seen_value_is_emitted_at_once(self):
        self.cells[0] = 42
        state = probe.build_state(self.handle, self.cfg(gold_addr=hex(self.addr)), PID, CREATE_TIME)
        self.assertEqual(state["gold"], 42)


class RecordReadingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.offsets = os.path.join(self.tmp, "offsets.json")
        self.cands_file = os.path.join(self.tmp, "candidates.json")
        self.patch_cands = patch.object(probe, "CANDIDATES_FILE", self.cands_file)
        self.patch_cands.start()

    def tearDown(self):
        self.patch_cands.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_single_hit_writes_addr(self):
        with patch.object(probe, "scan_value", return_value=[0x1000]):
            probe.record_reading(None, PID, CREATE_TIME, self.offsets, {}, "gold", 9)
        offs = read_json(self.offsets)
        self.assertEqual(offs["gold_addr"], "0x1000")
        self.assertNotIn("gold_addrs", offs)

    def test_filter_with_few_hits_writes_addrs(self):
        cands = {"gold": {"enc": "int32", "addrs": [0x1000, 0x2000, 0x3000]}}
        with patch.object(probe, "scan_value", return_value=[0x1000, 0x2000]):
            probe.record_reading(None, PID, CREATE_TIME, self.offsets, cands, "gold", 9)
        offs = read_json(self.offsets)
        self.assertEqual(offs["gold_addrs"], ["0x1000", "0x2000"])
        self.assertNotIn("gold_addr", offs)

    def test_zero_match_refutes_saved_addr(self):
        write_json(self.offsets, {"pid": PID, "process_create_time": CREATE_TIME,
                                  "gold_addr": "0x1000", "hp_addr": "0x2000"})
        cands = {"gold": {"enc": "int32", "addrs": [0x1000]}}
        with patch.object(probe, "scan_value", return_value=[]):
            probe.record_reading(None, PID, CREATE_TIME, self.offsets, cands, "gold", 9)
        offs = read_json(self.offsets)
        self.assertNotIn("gold_addr", offs)
        self.assertEqual(offs["hp_addr"], "0x2000")

    def test_zero_first_scan_is_refused(self):
        with patch.object(probe, "scan_value", return_value=[0x1]) as scan:
            result = probe.record_reading(None, PID, CREATE_TIME, self.offsets, {}, "gold", 0)
        self.assertEqual(result, -1)
        scan.assert_not_called()

    def test_per_field_cap_persists_only_the_field_under_cap(self):
        big = list(range(0x1000, 0x1000 + 4 * 3, 4))  # 3 địa chỉ, vượt trần giả 2
        small = [0x9000]
        with patch.object(probe, "MAX_PERSIST_CANDIDATES", 2):
            with patch.object(probe, "scan_value", return_value=big):
                probe.record_reading(None, PID, CREATE_TIME, self.offsets, {}, "hp", 50)
            with patch.object(probe, "scan_value", return_value=small):
                probe.record_reading(None, PID, CREATE_TIME, self.offsets, {}, "gold", 9)
        saved = read_json(self.cands_file)["fields"]
        self.assertNotIn("hp", saved)
        self.assertEqual(saved["gold"]["addrs"], small)
        self.assertEqual(saved["gold"]["enc"], "int32")


class Float32Tests(unittest.TestCase):
    def setUp(self):
        self.handle = probe.open_process(PID)
        self.cells = (ctypes.c_float * 2)()
        self.addr = ctypes.addressof(self.cells)
        self.tmp = tempfile.mkdtemp()
        self.offsets = os.path.join(self.tmp, "offsets.json")
        self.cands_file = os.path.join(self.tmp, "candidates.json")
        self.patch_cands = patch.object(probe, "CANDIDATES_FILE", self.cands_file)
        self.patch_cands.start()

    def tearDown(self):
        self.patch_cands.stop()
        probe.kernel32.CloseHandle(self.handle)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_float32_whole_number_is_read(self):
        self.cells[0] = 42.0
        cfg = {"pid": PID, "process_create_time": CREATE_TIME, "gold_addr": hex(self.addr), "gold_enc": "float32"}
        state = probe.build_state(self.handle, cfg, PID, CREATE_TIME)
        self.assertEqual(state["gold"], 42)

    def test_float32_fraction_is_null(self):
        self.cells[0] = 42.5
        cfg = {"pid": PID, "process_create_time": CREATE_TIME, "gold_addr": hex(self.addr), "gold_enc": "float32"}
        state = probe.build_state(self.handle, cfg, PID, CREATE_TIME)
        self.assertIsNone(state["gold"])

    def test_record_reading_float_saves_enc(self):
        with patch.object(probe, "scan_value", return_value=[0x1000]) as scan:
            probe.record_reading(None, PID, CREATE_TIME, self.offsets, {}, "hp", 50, probe.FLOAT32)
        scan.assert_called_once_with(None, 50, probe.FLOAT32)
        offs = read_json(self.offsets)
        self.assertEqual(offs["hp_enc"], "float32")
        self.assertEqual(offs["hp_addr"], "0x1000")

    def test_changing_encoding_restarts_the_scan(self):
        cands = {"gold": {"enc": "int32", "addrs": probe.array("Q", [0x1000, 0x2000])}}
        with patch.object(probe, "scan_value", return_value=[0x3000]) as scan:
            result = probe.record_reading(None, PID, CREATE_TIME, self.offsets, cands, "gold", 9, probe.FLOAT32)
        scan.assert_called_once_with(None, 9, probe.FLOAT32)  # quét lại toàn bộ, không lọc ứng viên cũ
        self.assertEqual(result, 1)
        self.assertEqual(read_json(self.offsets)["gold_enc"], "float32")

    def test_parse_float_fields(self):
        self.assertEqual(probe.parse_float_fields(" hp, Level "), {"hp", "level"})
        self.assertEqual(probe.parse_float_fields(""), set())
        with self.assertRaises(ValueError):
            probe.parse_float_fields("foo")


class InteractiveExitCodeTests(unittest.TestCase):
    def test_unreadable_pid_prints_one_line_and_exits_1(self):
        script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "probe-ram.py")
        proc = subprocess.run(
            [sys.executable, script, "--interactive", "--pid", "999999"],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(proc.returncode, 1)
        lines = [ln for ln in (proc.stdout + proc.stderr).splitlines() if ln.strip()]
        self.assertEqual(len(lines), 1, lines)


class CheckTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.offsets = os.path.join(self.tmp, "offsets.json")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_self_process_without_offsets_is_ready(self):
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = probe.check(self.offsets, PID)
        self.assertEqual(code, 0, buf.getvalue())
        self.assertIn("vùng Committed RW", buf.getvalue())
        self.assertIn("Sẵn sàng để quét", buf.getvalue())

    def test_stale_offsets_fail_check(self):
        write_json(self.offsets, {"pid": PID, "process_create_time": CREATE_TIME - 100, "gold_addr": "0x1000"})
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = probe.check(self.offsets, PID)
        self.assertEqual(code, 1)
        self.assertIn("cần quét lại", buf.getvalue())

    def _run_check(self, cfg):
        import io
        from contextlib import redirect_stdout
        write_json(self.offsets, {"pid": PID, "process_create_time": CREATE_TIME, **cfg})
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = probe.check(self.offsets, PID)
        return code, buf.getvalue()

    def test_locked_field_in_range_passes_and_shows_value(self):
        cells = (ctypes.c_int32 * 1)()
        cells[0] = 42
        code, out = self._run_check({"gold_addr": hex(ctypes.addressof(cells))})
        self.assertEqual(code, 0, out)
        self.assertIn("gold: khóa 1 địa chỉ, kiểu int32", out)
        self.assertIn("= 42", out)

    def test_locked_field_out_of_range_fails(self):
        cells = (ctypes.c_int32 * 1)()
        cells[0] = 5000
        code, out = self._run_check({"gold_addr": hex(ctypes.addressof(cells))})
        self.assertEqual(code, 1, out)
        self.assertIn("ngoài khoảng", out)

    def test_disagreeing_addrs_fail(self):
        cells = (ctypes.c_int32 * 2)()
        cells[0] = 17
        cells[1] = 18
        base = ctypes.addressof(cells)
        code, out = self._run_check({"gold_addrs": [hex(base), hex(base + 4)]})
        self.assertEqual(code, 1, out)
        self.assertIn("không đồng ý", out)

    def test_bad_pid_prints_one_line_and_exits_1(self):
        script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "probe-ram.py")
        proc = subprocess.run(
            [sys.executable, script, "--check", "--pid", "999999", "--offsets", self.offsets],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(proc.returncode, 1)
        lines = [ln for ln in (proc.stdout + proc.stderr).splitlines() if ln.strip()]
        self.assertEqual(len(lines), 1, lines)


class SelfProcessScanTests(unittest.TestCase):
    def test_scan_finds_known_cell(self):
        cell = ctypes.c_int32(734_561)
        handle = probe.open_process(PID)
        try:
            found = list(probe.scan_value(handle, 734_561))
            self.assertIn(ctypes.addressof(cell), found)
            again = list(probe.scan_value(handle, 734_561, candidate_addrs=found))
            self.assertIn(ctypes.addressof(cell), again)
        finally:
            probe.kernel32.CloseHandle(handle)


class SelfProcessFloatScanTests(unittest.TestCase):
    def test_float32_scan_and_filter_find_known_cell(self):
        cell = ctypes.c_float(734_561.0)
        handle = probe.open_process(PID)
        try:
            found = list(probe.scan_value(handle, 734_561, probe.FLOAT32))
            self.assertIn(ctypes.addressof(cell), found)
            again = list(probe.scan_value(handle, 734_561, probe.FLOAT32, candidate_addrs=found))
            self.assertIn(ctypes.addressof(cell), again)
        finally:
            probe.kernel32.CloseHandle(handle)


if __name__ == "__main__":
    unittest.main()
