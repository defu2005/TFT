"""Full snapshot integration with a simulated device; never invokes ADB."""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
from threading import Event
import unittest
from unittest.mock import patch
import zipfile

import full_process_snapshot as full
from mobile_pilot import PilotError


IDENTITY = {"pid": 42, "name": "owned.fixture", "start_time_ticks": "1234"}
MAPS = ("1000-1010 rw-p 00000000 00:00 0 [heap]\n"
        "2000-2008 ---p 00000000 00:00 0 [anon:excluded]\n"
        "3000-3008 r--p 00001000 08:01 9007199254740993 /data/app/fixture.so\n")
REQUEST = {"kind": "process_full", **IDENTITY, "use_root": False,
           "id": "a" * 32, "time": "2026-11-29T21:00:00+07:00", "device": "fixture-device"}
DISK = shutil._ntuple_diskusage(1 << 40, 0, 1 << 40)


def helper_result(pid, ticks, address, length, data, segments=None, error=None):
    if segments is None:
        segments = [{"address": address, "requested_bytes": length, "bytes": len(data),
                     "file_offset": 0, "error": error, "errno": 1 if error == "EPERM" else 0}]
    return {
        "format_version": 1, "reader": "process_vm_readv", "pid": pid, "start_time_ticks": ticks,
        "address": address, "requested_bytes": length, "bytes": len(data), "missing_bytes": length - len(data),
        "status": "complete" if len(data) == length and not error else "partial" if data else "failed",
        "non_atomic": True, "identity_before": ticks, "identity_after": ticks, "identity_verified": True,
        "error": error, "errno": 1 if error == "EPERM" else 0, "segments": segments,
    }


class Device:
    def __init__(self, maps=MAPS, behavior=None):
        self.maps = maps
        self.maps_hook = None
        self.behavior = behavior
        self.calls, self.helper_calls = [], []
        self.remote_data = b""
        self.remote_exists = False
        self.map_reads = self.pulls = self.deployments = 0
        self.access_entries = 0
        self.restored = False
        self.restore_failure = False
        self.cleanup_failure = False
        self.fail_pull = None
        self.corrupt_pull = None
        self.max_temporary_bytes = 0
        self.root_requested = None

    def command(self, *args, timeout=25):
        self.calls.append((args, timeout))
        if args == ("shell", "uname", "-m"):
            return "aarch64"
        if args[:2] == ("shell", "cat"):
            self.map_reads += 1
            return self.maps_hook(self.map_reads) if self.maps_hook else self.maps
        if args[0] == "push":
            self.deployments += 1
            return ""
        if args[:2] == ("shell", "rm"):
            if len(args) == 5 and self.cleanup_failure:
                raise PilotError("Device cleanup unavailable after USB disconnect")
            self.remote_exists = False
            return ""
        if args[:2] in (("shell", "mkdir"), ("shell", "chmod"), ("shell", "rmdir")):
            return ""
        if args[0] == "shell" and str(args[1]).endswith("/reader"):
            if self.remote_exists:
                raise AssertionError("helper output was not removed before O_EXCL reuse")
            _, _, pid, ticks, address, length, _ = args
            self.helper_calls.append({"pid": pid, "ticks": ticks, "address": address, "length": length})
            if self.behavior:
                report, data = self.behavior(len(self.helper_calls), pid, ticks, address, length)
            else:
                data = bytes([64 + len(self.helper_calls)]) * length
                report = helper_result(pid, ticks, address, length, data)
            self.remote_data, self.remote_exists = data, True
            return json.dumps(report)
        if args[:2] == ("shell", "sha256sum"):
            return hashlib.sha256(self.remote_data).hexdigest() + "  " + str(args[2])
        if args[0] == "pull":
            self.pulls += 1
            if self.fail_pull == self.pulls:
                raise PilotError("USB disconnected during pull")
            path = Path(args[2])
            if path.exists():
                raise AssertionError("previous local chunk was not deleted")
            data = b"corrupted" if self.corrupt_pull == self.pulls else self.remote_data
            path.write_bytes(data)
            self.max_temporary_bytes = max(self.max_temporary_bytes, len(data))
            return ""
        raise AssertionError(args[:2])


@contextmanager
def access(device, require_root=False):
    device.access_entries += 1
    device.root_requested = require_root
    try:
        yield device, 0 if require_root else 2000
    finally:
        if device.restore_failure:
            raise PilotError("ADB restoration to shell was not confirmed")
        device.restored = True


class FullSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory(prefix="tft-full-snapshot-")
        self.root = Path(self.folder.name)
        self.destination = self.root / "capture"
        self.destination.mkdir()
        self.binary = self.root / "reader"
        self.binary.write_bytes(b"mock helper, never executed")

    def tearDown(self):
        self.folder.cleanup()

    def capture(self, device=None, *, request=None, identity=None, disk=None, progress=None, cancel=None):
        device = device or Device()
        with patch.object(full, "process_access", access), patch.object(
                full, "process_identity", side_effect=identity or (lambda *args: dict(IDENTITY))), patch.object(
                full.shutil, "disk_usage", side_effect=disk or (lambda *args: DISK)):
            report = full.capture_full_process_snapshot(device, self.binary, self.destination,
                                                        request or REQUEST, progress=progress, cancel=cancel)
        archive = self.destination / "snapshot.tftsnap"
        with zipfile.ZipFile(archive) as bundle:
            memory = bundle.read("memory.bin")
            manifest = json.loads(bundle.read("manifest.json"))
            names = bundle.namelist()
            self.assertEqual(bundle.getinfo("memory.bin").compress_type, zipfile.ZIP_STORED)
            self.assertGreaterEqual(bundle.getinfo("memory.bin").extract_version, 45)
        self.assertEqual(set(names), {"memory.bin", "manifest.json", "maps-before.txt", "maps-after.txt"})
        self.assertEqual(len(names), 4)
        self.assertEqual(report["archive_sha256"], hashlib.sha256(archive.read_bytes()).hexdigest())
        self.assertEqual(manifest["memory_sha256"], hashlib.sha256(memory).hexdigest())
        self.assertEqual(manifest["bytes"], len(memory))
        self.assertNotIn("archive_sha256", manifest)
        self.assertEqual(list(self.destination.iterdir()), [archive])
        return report, manifest, memory, device

    def test_all_readable_maps_pack_into_one_zip_with_original_metadata(self):
        updates = []
        report, manifest, memory, device = self.capture(progress=updates.append)
        self.assertEqual(memory, b"A" * 16 + b"B" * 8)
        self.assertEqual(report["status"], "complete")
        self.assertEqual(report["requested_bytes"], 24)
        self.assertEqual(report["excluded_bytes"], 8)
        self.assertEqual(report["total_regions"], 3)
        self.assertEqual(report["readable_regions"], 2)
        self.assertEqual(report["completed_regions"], 2)
        self.assertEqual(manifest["id"], REQUEST["id"])
        self.assertEqual(manifest["preview"], memory[:32].hex(" "))
        self.assertEqual(manifest["run_ms"], sum(chunk["run_ms"] for chunk in manifest["chunks"]))
        self.assertEqual(manifest["pull_ms"], sum(chunk["pull_ms"] for chunk in manifest["chunks"]))
        self.assertEqual(manifest["time"], REQUEST["time"])
        self.assertEqual(manifest["device"], REQUEST["device"])
        self.assertEqual(manifest["regions"][1]["status"], "excluded")
        self.assertEqual(manifest["regions"][1]["requested_bytes"], 0)
        self.assertEqual(manifest["regions"][2]["pathname"], "/data/app/fixture.so")
        self.assertEqual(manifest["regions"][2]["file_offset"], "0x1000")
        self.assertEqual(manifest["regions"][2]["inode"], "9007199254740993")
        self.assertEqual([row["mapping_index"] for row in manifest["segments"]], [1, 3])
        self.assertEqual([row["file_offset"] for row in manifest["segments"]], [0, 16])
        self.assertEqual(device.access_entries, 1)
        self.assertEqual(device.deployments, 1)
        self.assertTrue(device.restored)
        self.assertTrue(all(timeout == 120 for args, timeout in device.calls if args[0] == "pull"))
        self.assertEqual(updates[-1]["total_regions"], 2)

    def test_more_than_64_mib_is_planned_and_split_without_total_limit(self):
        length = 70 * 1024 * 1024 + 7
        maps = f"1000-{0x1000 + length:x} rw-p 0 00:00 0 [heap]\n"
        def sparse(index, pid, ticks, address, chunk_length):
            data = bytes([64 + index])
            return helper_result(pid, ticks, address, chunk_length, data, error="SHORT_READ"), data
        report, _, memory, device = self.capture(Device(maps, sparse))
        self.assertEqual(report["requested_bytes"], length)
        self.assertEqual(len(device.helper_calls), 5)
        self.assertEqual(sum(row["length"] for row in device.helper_calls), length)
        self.assertLessEqual(max(row["length"] for row in device.helper_calls), 16 * 1024 * 1024)
        self.assertEqual(memory, b"ABCDE")
        self.assertEqual(report["missing_bytes"], length - 5)
        self.assertEqual(report["status"], "partial")
        self.assertEqual(device.max_temporary_bytes, 1)

    def test_addresses_above_javascript_precision_remain_exact_hex(self):
        start = 0xA0000000001000
        maps = f"{start:x}-{start + 17:x} rw-p 0 00:00 0 [heap]\n"
        report, manifest, memory, device = self.capture(Device(maps))
        self.assertEqual(memory, b"A" * 17)
        self.assertEqual(manifest["regions"][0]["start"], hex(start))
        self.assertEqual(manifest["regions"][0]["end"], hex(start + 17))
        self.assertEqual(manifest["segments"][0]["address"], hex(start))
        self.assertEqual(device.helper_calls[0]["address"], hex(start))
        self.assertEqual(report["status"], "complete")

    def test_page_hole_does_not_invent_zero_bytes_and_later_map_is_read(self):
        def hole(index, pid, ticks, address, length):
            if index != 1:
                data = b"D" * length
                return helper_result(pid, ticks, address, length, data), data
            first = int(address, 16)
            segments = [{"address": address, "requested_bytes": 4, "bytes": 4, "file_offset": 0, "error": None},
                        {"address": hex(first + 4), "requested_bytes": 4, "bytes": 0, "file_offset": 4, "error": "EFAULT"},
                        {"address": hex(first + 8), "requested_bytes": 8, "bytes": 8, "file_offset": 4, "error": None}]
            data = b"A" * 4 + b"C" * 8
            return helper_result(pid, ticks, address, length, data, segments, "EFAULT"), data
        report, manifest, memory, _ = self.capture(Device(behavior=hole))
        self.assertEqual(memory, b"A" * 4 + b"C" * 8 + b"D" * 8)
        self.assertEqual(report["missing_bytes"], 4)
        self.assertEqual(report["status"], "partial")
        self.assertEqual([row["file_offset"] for row in manifest["segments"]], [0, 4, 4, 12])
        self.assertEqual(manifest["regions"][0]["captured_bytes"], 12)

    def test_global_denial_stops_and_describes_every_unread_range(self):
        def denied(index, pid, ticks, address, length):
            return helper_result(pid, ticks, address, length, b"", error="EPERM"), b""
        report, manifest, memory, device = self.capture(Device(behavior=denied))
        self.assertEqual(memory, b"")
        self.assertEqual(len(device.helper_calls), 1)
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["error"], "EPERM")
        self.assertEqual(report["missing_bytes"], 24)
        self.assertEqual(sum(row["requested_bytes"] for row in manifest["segments"]), 24)
        self.assertEqual(manifest["segments"][-1]["error"], "NOT_ATTEMPTED_AFTER_EPERM")

    def test_changed_mapping_is_not_archived_as_original_memory(self):
        device = Device("1000-1010 rw-p 0 00:00 0 [heap]\n")
        device.maps_hook = lambda call: device.maps if call < 3 else device.maps.replace("rw-p", "r--p")
        report, manifest, memory, _ = self.capture(device)
        self.assertEqual(memory, b"")
        self.assertFalse(report["mapping_verified"])
        self.assertEqual(manifest["segments"][0]["error"], "MAPPING_CHANGED")
        self.assertEqual(report["chunks"][0]["captured_bytes"], 16)
        self.assertEqual(device.pulls, 0)

    def test_new_mapping_at_finish_is_reported_outside_initial_scope(self):
        device = Device()
        device.maps_hook = lambda call: MAPS if call < 6 else MAPS + "4000-4010 rw-p 0 00:00 0 [anon:new]\n"
        report, _, memory, _ = self.capture(device)
        self.assertEqual(memory, b"A" * 16 + b"B" * 8)
        self.assertEqual(report["requested_bytes"], 24)
        self.assertEqual(report["missing_bytes"], 0)
        self.assertEqual(report["status"], "partial")
        self.assertEqual(report["error"], "MAPS_CHANGED")
        self.assertFalse(report["mapping_verified"])

    def test_pid_reuse_after_first_mapping_keeps_only_earlier_verified_bytes(self):
        calls = 0
        def identity(*args):
            nonlocal calls
            calls += 1
            return dict(IDENTITY) if calls <= 4 else {**IDENTITY, "start_time_ticks": "1235"}
        report, manifest, memory, device = self.capture(identity=identity)
        self.assertEqual(memory, b"A" * 16)
        self.assertEqual(len(device.helper_calls), 1)
        self.assertFalse(report["identity_verified"])
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["error"], "PROCESS_CHANGED")
        self.assertEqual(manifest["segments"][-1]["bytes"], 0)

    def test_corrupted_second_chunk_is_discarded_but_first_chunk_remains(self):
        device = Device()
        device.corrupt_pull = 2
        report, manifest, memory, _ = self.capture(device)
        self.assertEqual(memory, b"A" * 16)
        self.assertFalse(report["verified_file"])
        self.assertEqual(report["status"], "partial")
        self.assertEqual(report["error"], "TRANSFER_MISMATCH")
        self.assertEqual(manifest["segments"][-1]["bytes"], 0)
        self.assertFalse(manifest["chunks"][-1]["verified_file"])

    def test_usb_pull_failure_preserves_prior_chunks_and_returns_one_archive(self):
        device = Device()
        device.fail_pull = 2
        report, _, memory, _ = self.capture(device)
        self.assertEqual(memory, b"A" * 16)
        self.assertEqual(report["status"], "partial")
        self.assertEqual(report["error"], "CAPTURE_ERROR")
        self.assertIn("USB disconnected", report["error_detail"])
        self.assertTrue(device.restored)

    def test_root_restore_failure_keeps_archive_and_is_visible(self):
        device = Device()
        device.restore_failure = True
        report, _, memory, _ = self.capture(device, request={**REQUEST, "use_root": True})
        self.assertEqual(memory, b"A" * 16 + b"B" * 8)
        self.assertEqual(report["status"], "failed")
        self.assertFalse(report["access_restored"])
        self.assertEqual(report["error"], "ACCESS_CLEANUP_ERROR")
        self.assertIn("restoration", report["error_detail"])
        self.assertTrue(device.root_requested)

    def test_device_cleanup_failure_does_not_discard_verified_memory(self):
        device = Device()
        device.cleanup_failure = True
        report, _, memory, _ = self.capture(device)
        self.assertEqual(memory, b"A" * 16 + b"B" * 8)
        self.assertEqual(report["status"], "partial")
        self.assertIn("cleanup unavailable", report["error_detail"])
        self.assertTrue(device.restored)

    def test_cancel_after_one_chunk_records_remaining_ranges_and_finalizes(self):
        cancel = Event()
        def progress(value):
            if value["bytes"] >= 16:
                cancel.set()
        report, manifest, memory, device = self.capture(progress=progress, cancel=cancel)
        self.assertEqual(memory, b"A" * 16)
        self.assertEqual(report["status"], "cancelled")
        self.assertEqual(report["missing_bytes"], 8)
        self.assertEqual(len(device.helper_calls), 1)
        self.assertEqual(manifest["segments"][-1]["error"], "CANCELLED")
        self.assertTrue(device.restored)

    def test_preflight_disk_capacity_fails_before_any_memory_read(self):
        device = Device()
        free = full.DISK_RESERVE + 24 + 23
        with self.assertRaisesRegex(PilotError, "Không đủ chỗ"):
            self.capture(device, disk=lambda *args: shutil._ntuple_diskusage(free, 0, free))
        self.assertEqual(device.helper_calls, [])
        self.assertEqual(device.deployments, 0)
        self.assertTrue(device.restored)
        self.assertEqual(list(self.destination.iterdir()), [])

    def test_disk_space_loss_mid_capture_finishes_existing_verified_data(self):
        calls = 0
        def disk(*args):
            nonlocal calls
            calls += 1
            return DISK if calls <= 3 else shutil._ntuple_diskusage(full.DISK_RESERVE, 0, full.DISK_RESERVE)
        report, _, memory, device = self.capture(disk=disk)
        self.assertEqual(memory, b"A" * 16)
        self.assertEqual(len(device.helper_calls), 1)
        self.assertEqual(report["error"], "INSUFFICIENT_DISK")
        self.assertEqual(report["status"], "partial")

    def test_zip_write_failure_never_publishes_a_broken_archive(self):
        device = Device()
        original_write = zipfile._ZipWriteFile.write
        writes = 0
        def failing_write(stream, data):
            nonlocal writes
            if stream._zinfo.filename == "memory.bin":
                writes += 1
                if writes == 2:
                    raise OSError("simulated disk write failure")
            return original_write(stream, data)
        with patch.object(zipfile._ZipWriteFile, "write", failing_write):
            with self.assertRaisesRegex(OSError, "disk write failure"):
                self.capture(device)
        self.assertTrue(device.restored)
        self.assertEqual(list(self.destination.iterdir()), [])

    def test_metadata_budget_finishes_an_inspectable_partial_archive(self):
        length = 400 * 1024 * 1024
        maps = f"1000-{0x1000 + length:x} rw-p 0 00:00 0 [heap]\n"
        def sparse(index, pid, ticks, address, chunk_length):
            data = bytes([index])
            return helper_result(pid, ticks, address, chunk_length, data, error="SHORT_READ"), data
        with patch.object(full, "MAX_MANIFEST_BYTES", 16 * 1024), patch.object(full, "METADATA_MARGIN", 2048):
            report, manifest, memory, _ = self.capture(Device(maps, sparse))
        self.assertEqual(report["status"], "partial")
        self.assertEqual(report["error"], "METADATA_LIMIT")
        self.assertGreater(len(memory), 0)
        self.assertLess(len(memory), 25)
        self.assertEqual(sum(row["requested_bytes"] for row in manifest["segments"]), length)
        self.assertLessEqual(full.json_size(manifest), 16 * 1024)

    def test_chunk_file_is_streamed_in_bounded_blocks(self):
        original_open = Path.open
        sizes = []
        class BoundedRead:
            def __init__(self, stream): self.stream = stream
            def __enter__(self): self.stream.__enter__(); return self
            def __exit__(self, *args): return self.stream.__exit__(*args)
            def read(self, size=-1):
                sizes.append(size)
                if not 0 <= size <= 4:
                    raise AssertionError("unbounded temporary chunk read")
                return self.stream.read(size)
        def open_file(path, mode="r", *args, **kwargs):
            stream = original_open(path, mode, *args, **kwargs)
            return BoundedRead(stream) if path.name == ".process-chunk.bin" and mode == "rb" else stream
        with patch.object(full, "COPY_BYTES", 4), patch.object(Path, "open", open_file):
            report, _, memory, device = self.capture()
        self.assertEqual(report["status"], "complete")
        self.assertTrue(sizes)
        self.assertEqual(max(sizes), 4)
        self.assertEqual(device.max_temporary_bytes, 16)
        self.assertEqual(len(memory), 24)

    def test_invalid_full_request_does_not_enter_device_context(self):
        for change in ({"pid": True}, {"name": "bad\nname"}, {"start_time_ticks": "-1"},
                       {"use_root": "true"}, {"kind": "process"}):
            with self.subTest(change=change), patch.object(full, "process_access") as scoped:
                with self.assertRaises(ValueError):
                    full.capture_full_process_snapshot(Device(), self.binary, self.destination, {**REQUEST, **change})
                scoped.assert_not_called()


if __name__ == "__main__":
    unittest.main()
