"""Host-only checks for bounded process snapshots. No ADB or device is used."""
from contextlib import contextmanager
import copy
import ctypes
import errno
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import process_snapshot as snapshot
from mobile_pilot import PilotError
from process_maps import mapping_rows


BACKEND = Path(__file__).resolve().parent
MAPS = "1000-3000 rw-p 00000000 00:00 0 [anon:snapshot-test]\n"
IDENTITY = {"pid": 4242, "name": "snapshot-fixture", "start_time_ticks": "1234"}


def request_for(maps=MAPS):
    row = mapping_rows(maps)[-1]
    return {"kind": "process", **IDENTITY, **{key: row[key] for key in ("mapping_id", "start", "end")},
            "offset": 3, "length": 9, "use_root": False}


def result_for(request, data=b"A\0BCDEFGH", error=None):
    address = hex(int(request["start"], 16) + request["offset"])
    length = request["length"]
    return {
        "format_version": 1, "reader": "process_vm_readv", "pid": request["pid"],
        "start_time_ticks": request["start_time_ticks"], "address": address,
        "requested_bytes": length, "bytes": len(data), "missing_bytes": length - len(data),
        "status": "complete" if len(data) == length and not error else "partial" if data else "failed",
        "non_atomic": True, "identity_before": request["start_time_ticks"],
        "identity_after": request["start_time_ticks"], "identity_verified": True,
        "error": error, "errno": 1 if error == "EPERM" else 0,
        "segments": [{"address": address, "requested_bytes": length, "bytes": len(data),
                      "file_offset": 0, "error": error, "errno": 1 if error == "EPERM" else 0}],
    }


class FakePilot:
    def __init__(self, report, data=b"A\0BCDEFGH", maps=MAPS, after_maps=None, transfer=None):
        self.report, self.data, self.maps = report, data, maps
        self.after_maps = maps if after_maps is None else after_maps
        self.transfer = data if transfer is None else transfer
        self.calls, self.map_reads = [], 0
        self.root_requested, self.restored = None, False

    def command(self, *args):
        self.calls.append(args)
        if args == ("shell", "uname", "-m"):
            return "aarch64"
        if args[:2] == ("shell", "cat"):
            self.map_reads += 1
            return self.maps if self.map_reads == 1 else self.after_maps
        if args[0] == "pull":
            Path(args[2]).write_bytes(self.transfer)
            return ""
        if args[:2] == ("shell", "sha256sum"):
            return hashlib.sha256(self.data).hexdigest() + "  " + str(args[2])
        if args[0] == "shell" and str(args[1]).endswith("/reader"):
            return json.dumps(self.report)
        if args[0] == "push" or args[:2] in (("shell", "mkdir"), ("shell", "chmod"),
                                              ("shell", "rm"), ("shell", "rmdir")):
            return ""
        raise AssertionError(f"unexpected mocked command: {args[:2]}")


@contextmanager
def fake_access(pilot, require_root=False):
    pilot.root_requested = require_root
    try:
        yield pilot, 0 if require_root else 2000
    finally:
        pilot.restored = True


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory(prefix="tft-snapshot-adapter-")
        self.destination = Path(self.folder.name)
        self.binary = self.destination / "fixture-reader"
        self.binary.write_bytes(b"mocked binary; never executed")
        self.request = request_for()

    def tearDown(self):
        self.folder.cleanup()

    def capture(self, pilot, request=None, identities=None):
        with patch.object(snapshot, "process_access", fake_access), patch.object(
                snapshot, "process_identity", side_effect=identities or [dict(IDENTITY), dict(IDENTITY)]):
            return snapshot.capture_process_snapshot(pilot, self.binary, self.destination, request or self.request)

    def test_complete_snapshot_preserves_binary_and_metadata(self):
        pilot = FakePilot(result_for(self.request))
        report = self.capture(pilot)
        self.assertEqual(report["status"], "complete")
        self.assertEqual((self.destination / "snapshot.bin").read_bytes(), b"A\0BCDEFGH")
        self.assertTrue(report["verified_file"])
        self.assertTrue(report["identity_verified"])
        self.assertTrue(report["mapping_verified"])
        self.assertTrue(report["non_atomic"])
        self.assertEqual(report["bytes"], 9)
        self.assertEqual(report["missing_bytes"], 0)
        self.assertFalse(pilot.root_requested)
        self.assertTrue(pilot.restored)
        self.assertTrue(any(call[:2] == ("shell", "rmdir") for call in pilot.calls))

    def test_root_is_only_requested_by_explicit_boolean(self):
        request = {**self.request, "use_root": True}
        pilot = FakePilot(result_for(request))
        report = self.capture(pilot, request)
        self.assertTrue(pilot.root_requested)
        self.assertEqual(report["uid"], 0)
        self.assertTrue(pilot.restored)

    def test_denial_is_preserved_even_when_empty_file_hash_is_valid(self):
        pilot = FakePilot(result_for(self.request, b"", "EPERM"), b"")
        report = self.capture(pilot)
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["error"], "EPERM")
        self.assertTrue(report["verified_file"])
        self.assertEqual(report["missing_bytes"], self.request["length"])
        self.assertEqual((self.destination / "snapshot.bin").stat().st_size, 0)

    def test_partial_snapshot_keeps_packed_offsets(self):
        pilot = FakePilot(result_for(self.request, b"ABCD", "SHORT_READ"), b"ABCD")
        report = self.capture(pilot)
        self.assertEqual(report["status"], "partial")
        self.assertEqual(report["bytes"], 4)
        self.assertEqual(report["missing_bytes"], 5)
        self.assertEqual(report["segments"][0]["file_offset"], 0)
        self.assertTrue(report["verified_file"])

    def test_stale_process_is_rejected_before_deployment(self):
        pilot = FakePilot(result_for(self.request))
        with self.assertRaisesRegex(ValueError, "Phiên process"):
            self.capture(pilot, identities=[{**IDENTITY, "start_time_ticks": "1235"}])
        self.assertFalse(any(call[0] == "push" for call in pilot.calls))
        self.assertTrue(pilot.restored)

    def test_changed_identity_after_capture_preserves_failed_evidence(self):
        pilot = FakePilot(result_for(self.request))
        report = self.capture(pilot, identities=[dict(IDENTITY), {**IDENTITY, "start_time_ticks": "1235"}])
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["error"], "PROCESS_CHANGED")
        self.assertFalse(report["identity_verified"])
        self.assertEqual(pilot.map_reads, 1)
        self.assertTrue((self.destination / "snapshot.bin").is_file())

    def test_changed_mapping_after_capture_preserves_failed_evidence(self):
        pilot = FakePilot(result_for(self.request), after_maps=MAPS.replace("rw-p", "r--p"))
        report = self.capture(pilot)
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["error"], "MAPPING_CHANGED")
        self.assertFalse(report["mapping_verified"])
        self.assertEqual(report["bytes"], 9)

    def test_unrelated_mapping_does_not_invalidate_selected_range(self):
        earlier = "0-1000 r--p 00000000 00:00 0 [anon:unrelated]\n"
        pilot = FakePilot(result_for(self.request), after_maps=earlier + MAPS)
        self.assertEqual(self.capture(pilot)["status"], "complete")

    def test_corrupted_transfer_is_retained_and_marked_failed(self):
        pilot = FakePilot(result_for(self.request), transfer=b"bad")
        report = self.capture(pilot)
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["error"], "TRANSFER_MISMATCH")
        self.assertFalse(report["verified_file"])
        self.assertEqual(report["bytes"], 9)
        self.assertEqual(report["file_bytes"], 3)

    def test_invalid_segment_layout_cleans_up_and_restores_access(self):
        bad = result_for(self.request)
        bad["segments"][0]["file_offset"] = 4
        pilot = FakePilot(bad)
        with self.assertRaises(PilotError):
            self.capture(pilot)
        self.assertTrue(pilot.restored)
        self.assertTrue(any(call[:2] == ("shell", "rmdir") for call in pilot.calls))
        self.assertFalse((self.destination / "snapshot.bin").exists())

    def test_nonreadable_mapping_is_rejected_before_helper(self):
        maps = MAPS.replace("rw-p", "---p")
        request = request_for(maps)
        pilot = FakePilot(result_for(request), maps=maps)
        with self.assertRaisesRegex(ValueError, "không có cờ đọc"):
            self.capture(pilot, request)
        self.assertFalse(any(call[0] == "push" for call in pilot.calls))

    def test_invalid_ranges_do_not_contact_device(self):
        invalid = [
            {"pid": True}, {"pid": 0}, {"pid": 4194305}, {"name": "bad\nname"},
            {"start_time_ticks": "-1"}, {"start_time_ticks": "01"},
            {"start_time_ticks": str(1 << 64)}, {"mapping_id": "not-a-hash"},
            {"start": "1000"}, {"start": "0x3000"}, {"end": "0x10000000000000000"},
            {"offset": -1}, {"offset": True}, {"offset": 8192},
            {"length": 0}, {"length": snapshot.MAX_BYTES + 1}, {"length": 8192},
            {"use_root": "true"},
        ]
        for change in invalid:
            with self.subTest(change=change):
                pilot = FakePilot(result_for(self.request))
                with patch.object(snapshot, "process_access") as access:
                    with self.assertRaises(ValueError):
                        snapshot.capture_process_snapshot(pilot, self.binary, self.destination, {**self.request, **change})
                    access.assert_not_called()
                self.assertEqual(pilot.calls, [])

    def test_zero_start_tick_is_valid(self):
        self.assertEqual(snapshot.validate_request({**self.request, "start_time_ticks": "0"})["start_time_ticks"], "0")

    def test_inconsistent_helper_reports_are_rejected(self):
        base = result_for(self.request)
        malformed = []
        for change in ({"format_version": True}, {"error": {"unexpected": "object"}}):
            malformed.append({**base, **change})
        segment_error = copy.deepcopy(base)
        segment_error["segments"][0]["error"] = "EFAULT"
        malformed.append(segment_error)
        stale_partial = result_for(self.request, b"ABCD", "SHORT_READ")
        stale_partial.update(identity_after="1235", identity_verified=False)
        malformed.append(stale_partial)
        for report in malformed:
            with self.subTest(report=report):
                with self.assertRaises(PilotError):
                    snapshot.helper_report(json.dumps(report), snapshot.validate_request(self.request))


HARNESS = r'''
#define main snapshot_main
#include "process_snapshot.c"
#undef main
#include <linux/capability.h>
#include <signal.h>
#include <sys/mman.h>
#include <sys/prctl.h>
#include <sys/syscall.h>
#include <sys/wait.h>

struct fixture_info { uintptr_t address; size_t page; };

int main(int argc, char **argv)
{
    if (argc != 3) return 90;
    int channel[2];
    if (pipe(channel)) return 91;
    pid_t child = fork();
    if (child < 0) return 92;
    if (!child) {
        close(channel[0]);
        size_t page = (size_t)sysconf(_SC_PAGESIZE);
        unsigned char *memory = mmap(NULL, 3 * page, PROT_READ | PROT_WRITE,
                                     MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
        if (memory == MAP_FAILED) _exit(93);
        memset(memory, 'A', page);
        memset(memory + page, 'B', page);
        memset(memory + 2 * page, 'C', page);
        if (prctl(PR_SET_NAME, "fixture ) name", 0, 0, 0)) _exit(94);
        if (!strcmp(argv[1], "partial") && mprotect(memory + page, page, PROT_NONE)) _exit(95);
        if (!strcmp(argv[1], "denied") && prctl(PR_SET_DUMPABLE, 0)) _exit(96);
        struct fixture_info info = {(uintptr_t)memory, page};
        if (write(channel[1], &info, sizeof(info)) != sizeof(info)) _exit(97);
        close(channel[1]);
        for (;;) pause();
    }
    close(channel[1]);
    struct fixture_info info;
    ssize_t got = read(channel[0], &info, sizeof(info));
    close(channel[0]);
    if (got != sizeof(info)) {
        kill(child, SIGKILL);
        waitpid(child, NULL, 0);
        return 98;
    }
    /* Drop privileges only in this test process, so nondumpable means denied
       even when the test runner started with CAP_SYS_PTRACE. */
    if (!strcmp(argv[1], "denied")) {
        struct __user_cap_header_struct header = {_LINUX_CAPABILITY_VERSION_3, 0};
        struct __user_cap_data_struct capabilities[2] = {{0}};
        if (syscall(SYS_capset, &header, capabilities) != 0) {
            kill(child, SIGKILL);
            waitpid(child, NULL, 0);
            return 99;
        }
    }
    uint64_t ticks;
    if (start_time(child, &ticks)) {
        kill(child, SIGKILL);
        waitpid(child, NULL, 0);
        return 100;
    }
    if (!strcmp(argv[1], "stale")) ticks++;
    size_t length = !strcmp(argv[1], "partial") ? 3 * info.page - 26 : 2 * info.page + 7;
    char pid_text[32], ticks_text[32], address_text[32], length_text[32];
    snprintf(pid_text, sizeof(pid_text), "%ld", (long)child);
    snprintf(ticks_text, sizeof(ticks_text), "%" PRIu64, ticks);
    snprintf(address_text, sizeof(address_text), "0x%" PRIxPTR, info.address + 13);
    snprintf(length_text, sizeof(length_text), "%zu", length);
    char *arguments[] = {argv[0], pid_text, ticks_text, address_text, length_text, argv[2], NULL};
    int result = snapshot_main(6, arguments);
    kill(child, SIGKILL);
    while (waitpid(child, NULL, 0) < 0 && errno == EINTR) {}
    return result;
}
'''


SIMULATED_READER = r'''
/* Deterministic syscall substitute for packing/error logic only.
   This does not call a real cross-process memory API. */
#define process_vm_readv simulated_readv
#define main snapshot_main
#include "process_snapshot.c"
#undef main
#undef process_vm_readv
#include <sys/mman.h>

static unsigned char *fixture_memory;
static size_t fixture_page;
static const char *scenario;
static unsigned int attempts;

ssize_t simulated_readv(pid_t pid, const struct iovec *local, unsigned long local_count,
                       const struct iovec *remote, unsigned long remote_count, unsigned long flags)
{
    attempts++;
    uintptr_t address = (uintptr_t)remote[0].iov_base;
    size_t offset = address - (uintptr_t)fixture_memory;
    if (pid != getpid() || local_count != 1 || remote_count != 1 || flags ||
        offset >= 3 * fixture_page || local[0].iov_len != remote[0].iov_len ||
        remote[0].iov_len > fixture_page - address % fixture_page) {
        errno = EINVAL;
        return -1;
    }
    if (!strcmp(scenario, "denied")) {
        errno = EPERM;
        return -1;
    }
    if (!strcmp(scenario, "eintr") && attempts == 1) {
        errno = EINTR;
        return -1;
    }
    if (!strcmp(scenario, "partial") && offset >= fixture_page && offset < 2 * fixture_page) {
        errno = EFAULT;
        return -1;
    }
    size_t amount = remote[0].iov_len;
    if (!strcmp(scenario, "short") && attempts == 1)
        amount /= 2;
    memcpy(local[0].iov_base, remote[0].iov_base, amount);
    return (ssize_t)amount;
}

int main(int argc, char **argv)
{
    if (argc != 3) return 90;
    scenario = argv[1];
    fixture_page = (size_t)sysconf(_SC_PAGESIZE);
    fixture_memory = mmap(NULL, 3 * fixture_page, PROT_READ | PROT_WRITE,
                          MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (fixture_memory == MAP_FAILED) return 91;
    memset(fixture_memory, 'A', fixture_page);
    memset(fixture_memory + fixture_page, 'B', fixture_page);
    memset(fixture_memory + 2 * fixture_page, 'C', fixture_page);
    uint64_t ticks;
    if (start_time(getpid(), &ticks)) return 92;
    char pid_text[32], ticks_text[32], address_text[32], length_text[32];
    snprintf(pid_text, sizeof(pid_text), "%ld", (long)getpid());
    snprintf(ticks_text, sizeof(ticks_text), "%" PRIu64, ticks);
    snprintf(address_text, sizeof(address_text), "0x%" PRIxPTR, (uintptr_t)fixture_memory + 13);
    snprintf(length_text, sizeof(length_text), "%zu", 2 * fixture_page + 7);
    char *arguments[] = {argv[0], pid_text, ticks_text, address_text, length_text, argv[2], NULL};
    int result = snapshot_main(6, arguments);
    munmap(fixture_memory, 3 * fixture_page);
    unsigned int expected = !strcmp(scenario, "denied") ? 1 : !strcmp(scenario, "eintr") ? 4 : 3;
    return attempts != expected ? 93 : result;
}
'''


def native_self_read_error():
    """Independently detect hosts that deny this syscall even for self memory."""
    class IOVec(ctypes.Structure):
        _fields_ = [("iov_base", ctypes.c_void_p), ("iov_len", ctypes.c_size_t)]
    library = ctypes.CDLL(None, use_errno=True)
    if not hasattr(library, "process_vm_readv"):
        return errno.ENOSYS
    reader = library.process_vm_readv
    reader.argtypes = [ctypes.c_int, ctypes.POINTER(IOVec), ctypes.c_ulong,
                       ctypes.POINTER(IOVec), ctypes.c_ulong, ctypes.c_ulong]
    reader.restype = ctypes.c_ssize_t
    source = ctypes.create_string_buffer(b"owned-test-fixture")
    destination = ctypes.create_string_buffer(len(source))
    local, remote = IOVec(ctypes.addressof(destination), len(destination)), IOVec(ctypes.addressof(source), len(source))
    count = reader(os.getpid(), ctypes.byref(local), 1, ctypes.byref(remote), 1, 0)
    if count < 0:
        return ctypes.get_errno()
    if count != len(source) or source.raw != destination.raw:
        raise AssertionError("independent self-read probe returned an invalid result")
    return 0


@unittest.skipUnless(sys.platform.startswith("linux"), "process_vm_readv host tests require Linux")
class NativeReaderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        compiler = shutil.which(os.environ.get("CC", "cc"))
        if not compiler:
            raise unittest.SkipTest("C compiler is required for native reader checks")
        cls.folder = tempfile.TemporaryDirectory(prefix="tft-native-snapshot-")
        cls.directory = Path(cls.folder.name)
        cls.binary = cls.directory / "process-snapshot"
        cls.harness = cls.directory / "process-snapshot-fixture"
        cls.simulated = cls.directory / "process-snapshot-simulated"
        source = cls.directory / "fixture.c"
        source.write_text(HARNESS, encoding="utf-8")
        simulated_source = cls.directory / "simulated.c"
        simulated_source.write_text(SIMULATED_READER, encoding="utf-8")
        for input_file, output_file in ((BACKEND / "process_snapshot.c", cls.binary), (source, cls.harness),
                                       (simulated_source, cls.simulated)):
            subprocess.run([compiler, "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror",
                            "-I", str(BACKEND), str(input_file), "-o", str(output_file)],
                           check=True, capture_output=True, text=True)
        cls.self_read_error = native_self_read_error()

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def run_fixture(self, mode, simulated=False):
        with tempfile.TemporaryDirectory(dir=self.directory) as output:
            path = Path(output) / "snapshot.bin"
            result = subprocess.run([str(self.simulated if simulated else self.harness), mode, str(path)],
                                    check=True, capture_output=True, text=True, timeout=20)
            return json.loads(result.stdout), path.read_bytes()

    def require_native_read(self):
        if self.self_read_error in (errno.EPERM, errno.EACCES, errno.ENOSYS):
            self.skipTest(f"host rejects independent process_vm_readv self-read: {errno.errorcode[self.self_read_error]}")
        self.assertEqual(self.self_read_error, 0)

    def test_real_read_of_own_child_with_unaligned_start_and_end(self):
        self.require_native_read()
        report, data = self.run_fixture("complete")
        page = os.sysconf("SC_PAGESIZE")
        self.assertEqual(data, b"A" * (page - 13) + b"B" * page + b"C" * 20)
        self.assertEqual(report["status"], "complete")
        self.assertTrue(report["identity_verified"])
        self.assertEqual(report["missing_bytes"], 0)
        self.assertEqual(len(report["segments"]), 1)

    def test_real_hole_keeps_later_readable_page_and_packed_offsets(self):
        self.require_native_read()
        report, data = self.run_fixture("partial")
        page = os.sysconf("SC_PAGESIZE")
        self.assertEqual(data, b"A" * (page - 13) + b"C" * (page - 13))
        self.assertEqual(report["status"], "partial")
        self.assertEqual(report["missing_bytes"], page)
        self.assertEqual([row["bytes"] for row in report["segments"]], [page - 13, 0, page - 13])
        self.assertEqual([row["file_offset"] for row in report["segments"]], [0, page - 13, page - 13])
        self.assertEqual(report["segments"][1]["error"], "EFAULT")

    def test_simulated_syscall_complete_data_and_page_boundaries(self):
        report, data = self.run_fixture("complete", simulated=True)
        page = os.sysconf("SC_PAGESIZE")
        self.assertEqual(data, b"A" * (page - 13) + b"B" * page + b"C" * 20)
        self.assertEqual(report["status"], "complete")
        self.assertEqual(len(report["segments"]), 1)

    def test_simulated_syscall_hole_preserves_following_page(self):
        report, data = self.run_fixture("partial", simulated=True)
        page = os.sysconf("SC_PAGESIZE")
        self.assertEqual(data, b"A" * (page - 13) + b"C" * 20)
        self.assertEqual(report["status"], "partial")
        self.assertEqual(report["missing_bytes"], page)
        self.assertEqual([row["file_offset"] for row in report["segments"]], [0, page - 13, page - 13])
        self.assertEqual(report["segments"][1]["error"], "EFAULT")

    def test_simulated_syscall_eintr_retries_the_same_bytes(self):
        report, data = self.run_fixture("eintr", simulated=True)
        page = os.sysconf("SC_PAGESIZE")
        self.assertEqual(data, b"A" * (page - 13) + b"B" * page + b"C" * 20)
        self.assertEqual(report["status"], "complete")

    def test_simulated_syscall_short_read_records_exact_gap(self):
        report, data = self.run_fixture("short", simulated=True)
        page = os.sysconf("SC_PAGESIZE")
        first_bytes = (page - 13) // 2
        self.assertEqual(data, b"A" * first_bytes + b"B" * page + b"C" * 20)
        self.assertEqual(report["status"], "partial")
        self.assertEqual(report["missing_bytes"], page - 13 - first_bytes)
        self.assertEqual(report["segments"][0]["error"], "SHORT_READ")
        self.assertEqual(report["segments"][1]["file_offset"], first_bytes)

    def test_simulated_syscall_permission_error_stops_after_first_attempt(self):
        report, data = self.run_fixture("denied", simulated=True)
        self.assertEqual(data, b"")
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["segments"][0]["requested_bytes"], report["requested_bytes"])

    def test_kernel_denial_stops_without_fabricating_bytes(self):
        report, data = self.run_fixture("denied")
        self.assertEqual(data, b"")
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["error"], "EPERM")
        self.assertEqual(report["missing_bytes"], report["requested_bytes"])
        self.assertEqual(len(report["segments"]), 1)

    def test_stale_start_time_prevents_read(self):
        report, data = self.run_fixture("stale")
        self.assertEqual(data, b"")
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["error"], "IDENTITY_MISMATCH")
        self.assertFalse(report["identity_verified"])

    def test_invalid_ranges_and_overflow_do_not_create_file(self):
        invalid = [("1", "0", "0xffffffffffffffff", "2"),
                   ("1", "0", "0xffffffffffffffff", "1"),
                   ("1", "0", "0x1000", str(snapshot.MAX_BYTES + 1)),
                   ("1", "0", "0x1000", "0"), ("1", "0", "0x1000", "-1"),
                   ("1", "-1", "0x1000", "1"), ("0", "0", "0x1000", "1")]
        for arguments in invalid:
            with self.subTest(arguments=arguments), tempfile.TemporaryDirectory(dir=self.directory) as folder:
                path = Path(folder) / "snapshot.bin"
                result = subprocess.run([str(self.binary), *arguments, str(path)], capture_output=True, timeout=5)
                self.assertEqual(result.returncode, 2)
                self.assertFalse(path.exists())

    def test_existing_output_is_not_overwritten(self):
        with tempfile.TemporaryDirectory(dir=self.directory) as folder:
            path = Path(folder) / "snapshot.bin"
            path.write_bytes(b"previous capture")
            result = subprocess.run([str(self.binary), "1", "0", "0x1000", "1", str(path)],
                                    capture_output=True, timeout=5)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(path.read_bytes(), b"previous capture")


if __name__ == "__main__":
    unittest.main()
