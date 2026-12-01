from concurrent.futures import ThreadPoolExecutor, TimeoutError
import errno
from hashlib import sha256
import json
import os
import subprocess
import time
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Lock
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile
from zlib import crc32
from mobile_pilot import PilotError

from debug_reader import decode_debug
from owned_archive import COPY_CHUNK, inspect_snapshot, snapshot_stats, write_snapshot
from owned_diff import diff_snapshots
from owned_jobs import OwnedJobs, configuration
from root_app_reader import RootAppReader, apk_pins, installed_apks, package_pins


PACKAGE = "org.example.reader"
DIGEST = "a" * 64
REQUEST = dict(target="root_app_process", mode="single", device_id=11, package=PACKAGE,
               pids=[42], start_ticks={"42": 17}, authorized=True, max_capture_seconds=.25)


class RootAppReaderTests(unittest.TestCase):
    def test_full_frames_validate_offset_crc_and_keep_only_complete_prefix(self):
        nonce = "f" * 32
        header = (f"EXTERNAL {nonce} 42 17\nM 1000-1004 rw-p 0 00:00 0 [a]\n"
                  "M 2000-2002 rw-p 0 00:00 0 [b]\nMAPS_END\nA 0\n").encode()
        first = f"F 0 0 {crc32(b'hi'):08x} 6869\n".encode()
        for suffix, expected in (
                (b"F 0 2 00000000 6869\n", "read_failed"),
                (f"F 0 0 {crc32(b'hi'):08x} 6869\n".encode(), "read_failed"),
                (b"F 0 2", "timeout"),
                (b"E 0 read_failed\nA 1\nE 1 permission_denied\n", "permission_denied")):
            with self.subTest(suffix=suffix):
                sink = BytesIO()
                identity, _, regions, _, reason, _ = decode_debug(
                    BytesIO(header + first + suffix), nonce,
                    "timeout" if expected == "timeout" else "permission_denied" if expected == "permission_denied" else "completed",
                    package=PACKAGE, pid=42, ticks=17, payload_file=sink)
                self.assertTrue(identity["inventory_complete"])
                self.assertEqual(sink.getvalue(), b"hi")
                self.assertEqual(reason, expected)
                self.assertEqual([row["status"] for row in regions],
                                 ["partial", "permission_denied" if expected in ("region_read_errors", "permission_denied") else "not_attempted"])
                self.assertTrue(all(row["eligible"] for row in regions))

    def test_v3_hash_and_diff_across_chunk_boundary(self):
        with TemporaryDirectory() as temporary:
            folder = Path(temporary)
            size = COPY_CHUNK + 8
            region = dict(start="1000", end=f"{4096+size:x}", size=size, pathname="[known]",
                          permissions="rw-p", backing="anonymous", sharing="private", eligible=True,
                          captured_bytes=size, requested_bytes=size, payload_offset=0, status="captured", reason=None)
            manifest = dict(session_id="session", status="complete",
                            process=dict(name=PACKAGE, pid=42, start_ticks=17, inventory_complete=True))
            maps = f'1000-{region["end"]} rw-p 0 00:00 0 [known]\n'
            payload = folder / "payload"
            payload.write_bytes(b"a" * size)
            left, right = folder / "left.tftsnap", folder / "right.tftsnap"
            write_snapshot(left, manifest, payload, [region], maps, kind="root_app_process")
            with payload.open("r+b") as stream:
                stream.seek(COPY_CHUNK - 1)
                stream.write(b"xy")
            write_snapshot(right, manifest, payload, [region], maps, kind="root_app_process")
            info = inspect_snapshot(right, view=(4096, COPY_CHUNK - 1))
            self.assertTrue(info["verified"])
            self.assertEqual(info["manifest"]["format_version"], 3)
            self.assertTrue(info["view"]["hex"].startswith("78 79"))
            report = diff_snapshots(left, right)
            self.assertEqual(report["totals"]["changed_bytes"], 2)
            self.assertEqual(report["buffers"][0]["changed_ranges"], [{"offset": COPY_CHUNK - 1, "bytes": 2}])
            damaged = folder / "damaged.tftsnap"
            with ZipFile(right) as source, ZipFile(damaged, "w") as target:
                for name in source.namelist():
                    data = b"z" * size if name == "memory.bin" else source.read(name)
                    target.writestr(name, data)
            self.assertFalse(inspect_snapshot(damaged)["verified"])
            with self.assertRaisesRegex(ValueError, "verified"):
                diff_snapshots(left, damaged)
            rejected = folder / "rejected.tftsnap"
            with self.assertRaisesRegex(OSError, "remaining session storage"):
                write_snapshot(rejected, manifest, payload, [region], maps, kind="root_app_process",
                               max_archive_bytes=size - 1)
            self.assertFalse(rejected.exists())
            self.assertFalse(rejected.with_suffix(".tmp").exists())

    def test_v3_rejects_self_consistent_hashes_with_fabricated_missing_range(self):
        with TemporaryDirectory() as temporary:
            folder = Path(temporary)
            payload = folder / "payload"
            payload.write_bytes(b"ab")
            region = dict(start="1000", end="1004", size=4, pathname="[sample]", permissions="rw-p",
                          backing="anonymous", sharing="private", eligible=True, attempted=True,
                          captured_bytes=2, requested_bytes=4, payload_offset=0, status="partial",
                          reason="mapping_fault")
            manifest = dict(status="incomplete", process=dict(inventory_complete=True))
            original, altered = folder / "original.zip", folder / "altered.zip"
            write_snapshot(original, manifest, payload, [region], "", kind="root_app_process")
            with ZipFile(original) as source, ZipFile(altered, "w") as target:
                hashes = json.loads(source.read("integrity.json"))
                for name in hashes:
                    data = source.read(name)
                    if name == "missing_ranges.json":
                        missing = json.loads(data)
                        missing[0]["start"] = "1001"
                        data = json.dumps(missing).encode()
                        hashes[name] = sha256(data).hexdigest()
                    target.writestr(name, data)
                target.writestr("integrity.json", json.dumps(hashes))
            with self.assertRaisesRegex(ValueError, "byte accounting"):
                inspect_snapshot(altered)

    def test_revocation_cancels_only_the_matching_active_capture(self):
        with TemporaryDirectory() as folder:
            registry = Mock()
            jobs = OwnedJobs(Path(folder), Mock(), None, Lock(), root_app_registry=registry)
            config = dict(REQUEST)
            jobs.job = dict(state="WAITING", configuration=config)
            device = Mock()
            registry.action.side_effect = lambda *_: jobs.cancel_event.is_set()
            self.assertFalse(jobs.revoke_root_app(device, 99, PACKAGE, "raw-revoke"))
            self.assertFalse(jobs.revoke_root_app(device, 11, "org.example.other", "raw-revoke"))
            self.assertTrue(jobs.revoke_root_app(device, 11, PACKAGE, "raw-revoke"))

    def test_capture_start_waits_for_inflight_revocation(self):
        with TemporaryDirectory() as folder, ThreadPoolExecutor(max_workers=2) as executor:
            registry = Mock()
            device_lock = Lock()
            jobs = OwnedJobs(Path(folder), Mock(), None, device_lock,
                             root_app_digest=DIGEST, root_app_registry=registry)
            revoke_entered = Event()
            finish_revoke = Event()
            start_entered = Event()

            def revoke(*_):
                revoke_entered.set()
                if not finish_revoke.wait(5):
                    raise AssertionError("Revocation was not released.")
                registry.reader_pins.side_effect = ValueError("capture authorization revoked")

            def start():
                start_entered.set()
                return jobs.start(REQUEST)

            registry.action.side_effect = revoke
            registry.reader_pins.side_effect = AssertionError("Capture checked raw access before revocation finished.")
            revoke_task = executor.submit(jobs.revoke_root_app, Mock(), 11, PACKAGE, "raw-revoke")
            try:
                self.assertTrue(revoke_entered.wait(5))
                start_task = executor.submit(start)
                self.assertTrue(start_entered.wait(5))
                with self.assertRaises(TimeoutError):
                    start_task.result(timeout=.15)
                registry.reader_pins.assert_not_called()
            finally:
                finish_revoke.set()
            revoke_task.result(timeout=5)
            with self.assertRaisesRegex(ValueError, "capture authorization revoked"):
                start_task.result(timeout=5)
            self.assertIsNone(jobs.job)
            self.assertFalse(device_lock.locked())

    def test_sparse_fixture_keeps_holes_unknown_in_hex_and_diff(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            manifest = dict(session_id="same", status="incomplete",
                            process=dict(name=PACKAGE, pid=42, start_ticks=17, inventory_complete=True))
            region = dict(start="1000", end="1008", size=8, pathname="[sample]", permissions="rw-p",
                          backing="anonymous", sharing="private", eligible=True, attempted=True,
                          captured_bytes=4, requested_bytes=8, payload_offset=0, status="partial",
                          reason="mapping_fault")
            maps = "1000-1008 rw-p 0 00:00 0 [sample]"
            ranges = [{"offset": 0, "payload_offset": 0, "bytes": 2},
                      {"offset": 6, "payload_offset": 2, "bytes": 2}]
            payload = root / "memory.bin"
            original, comparison, legacy = [root / name for name in ("one.zip", "two.zip", "legacy.zip")]
            payload.write_bytes(b"abXY")
            write_snapshot(original, manifest, payload, [dict(region, captured_ranges=ranges)], maps,
                           kind="root_app_process")
            opened = inspect_snapshot(original, view=(0x1006, 0))
            self.assertTrue(opened["verified"])
            self.assertEqual(opened["manifest"]["format_version"], 4)
            self.assertEqual(opened["view"]["hex"], "58 59")
            self.assertEqual(opened["missing_ranges"],
                             [dict(start="1002", end="1006", bytes=4, reason="mapping_fault")])
            with self.assertRaisesRegex(ValueError, "outside captured data"):
                inspect_snapshot(original, view=(0x1000, 2))
            with self.assertRaisesRegex(ValueError, "outside captured data"):
                inspect_snapshot(original, view=(0x1002, 0))

            payload.write_bytes(b"abXZ")
            write_snapshot(comparison, manifest, payload, [dict(region, captured_ranges=ranges)], maps,
                           kind="root_app_process")
            sparse = diff_snapshots(original, comparison)
            self.assertEqual(sparse["totals"], dict(compared_bytes=4, changed_bytes=1, unknown_bytes=4))
            self.assertEqual(sparse["buffers"][0]["changed_ranges"], [dict(offset=7, bytes=1)])

            payload.write_bytes(b"abCD")
            write_snapshot(legacy, manifest, payload, [region], maps, kind="root_app_process")
            self.assertEqual(inspect_snapshot(legacy)["manifest"]["format_version"], 3)
            self.assertEqual(diff_snapshots(legacy, original)["totals"],
                             dict(compared_bytes=2, changed_bytes=0, unknown_bytes=6))
            wrong_identity = dict(manifest, process=dict(manifest["process"], start_ticks=18))
            write_snapshot(legacy, wrong_identity, payload, [region], maps, kind="root_app_process")
            with self.assertRaisesRegex(ValueError, "same root application process"):
                diff_snapshots(legacy, original)

            overlapping = [ranges[0], {"offset": 1, "payload_offset": 2, "bytes": 2}]
            with self.assertRaisesRegex(ValueError, "payload range"):
                write_snapshot(root / "invalid.zip", manifest, payload,
                               [dict(region, captured_ranges=overlapping)], maps, kind="root_app_process")

    def test_startup_removes_only_inactive_full_capture_staging(self):
        with TemporaryDirectory() as temporary:
            output = Path(temporary)
            folder = output / ("a" * 32)
            folder.mkdir()
            archive = folder / "published.tftsnap"
            archive.write_bytes(b"published")
            old = folder / ".full-oldstage"
            active = folder / ".full-active00"
            for staging in (old, active):
                staging.mkdir()
                (staging / "wire").write_bytes(b"private")
            stale = time.time() - 7200
            os.utime(old / "wire", (stale, stale))
            os.utime(old, (stale, stale))
            os.utime(active, (stale, stale))
            OwnedJobs(output, Mock(), None, Lock())
            self.assertFalse(old.exists())
            self.assertTrue((active / "wire").is_file())
            self.assertEqual(archive.read_bytes(), b"published")

    def test_non_readable_mapping_is_attempted_and_later_mapping_is_still_captured(self):
        nonce = "e" * 32
        raw = (f"EXTERNAL {nonce} 42 17\n"
               "M 1000-1004 rw-p 0 00:00 0 [a]\n"
               "M 2000-2004 ---p 0 00:00 0 [protected]\n"
               "M 3000-3004 rw-p 0 00:00 0 [b]\n"
               "MAPS_END\nA 0\nD 0 61626364\nA 1\nE 1 mapping_fault\n"
               "A 2\nD 2 65666768\nDONE\n").encode()
        identity, payload, regions, _, reason, _ = decode_debug(
            raw, nonce, "completed", package=PACKAGE, pid=42, ticks=17, attempt_all_mappings=True)
        self.assertTrue(identity["inventory_complete"])
        self.assertEqual(payload, b"abcdefgh")
        self.assertEqual(reason, "region_read_errors")
        self.assertEqual([row["eligible"] for row in regions], [True, True, True])
        self.assertEqual([row["readable_flag"] for row in regions], [True, False, True])
        self.assertEqual([row["status"] for row in regions], ["captured", "mapping_fault", "captured"])

    def test_mapping_accounting_distinguishes_partial_denial_from_unattempted_tail(self):
        nonce = "e" * 32
        raw = (f"EXTERNAL {nonce} 42 17\n"
               "M 1000-1004 rw-p 0 00:00 0 [prefix]\n"
               "M 2000-2004 ---p 0 00:00 0 [denied]\n"
               "M 3000-3004 rw-p 0 00:00 0 [tail]\n"
               "MAPS_END\nA 0\nD 0 6162\nD 0 6364\nA 1\nD 1 6566\nE 1 permission_denied\n").encode()
        _, payload, regions, _, reason, _ = decode_debug(
            raw, nonce, "permission_denied", package=PACKAGE, pid=42, ticks=17, attempt_all_mappings=True)
        self.assertEqual(payload, b"abcdef")
        self.assertEqual(reason, "permission_denied")
        self.assertEqual([row["attempted"] for row in regions], [True, True, False])
        self.assertEqual([row["status"] for row in regions], ["captured", "partial", "not_attempted"])
        stats = snapshot_stats(regions, len(payload), inventory_complete=True)
        self.assertEqual(stats["attempted_mappings"], 2)
        self.assertEqual(stats["denied_mappings"], 1)
        self.assertEqual(stats["total_mapped_byte_coverage"], 0.5)

    def test_pins_and_explicit_capture_confirmation(self):
        self.assertEqual(package_pins([f"{PACKAGE}={DIGEST}"]), {PACKAGE: DIGEST})
        for pins in ([f"{PACKAGE}=xyz"], [f"{PACKAGE}={DIGEST}"] * 2):
            with self.assertRaises(ValueError):
                package_pins(pins)
        for update in (dict(authorized=1), dict(start_ticks={"99": 17}), dict(start_ticks={"42": "17"})):
            with self.assertRaises(ValueError):
                configuration(dict(REQUEST, **update))
        value = DIGEST + ",split_config.arm64.apk:" + "b" * 64
        paths = installed_apks("package:/data/app/sample/base.apk\npackage:/data/app/sample/split_config.arm64.apk",
                              apk_pins(package_pins([f"{PACKAGE}={value}"])[PACKAGE]))
        self.assertEqual([path.name for path in paths], ["base.apk", "split_config.arm64.apk"])
        with self.assertRaisesRegex(PilotError, "không khớp"):
            installed_apks("package:/data/app/sample/base.apk", apk_pins(value))

    def test_split_inventory_uses_a_single_line_digest_for_shell_identity_check(self):
        device = Mock(adb_uid=0)
        paths = "package:/data/app/sample/base.apk\npackage:/data/app/sample/split_config.en.apk"
        device.command.side_effect = [
            "aarch64", "u:r:su:s0", f"package:{PACKAGE} uid:10123",
            f"package:{PACKAGE} uid:10123", paths, "root-app-reader-v3",
        ]
        pins = {PACKAGE: f"{DIGEST},split_config.en.apk:{'b' * 64}"}
        with patch("root_app_reader.scoped_device", return_value=device):
            reader = RootAppReader(None, 11, PACKAGE, pins, DIGEST)
        self.assertIn(sha256(paths.encode("ascii")).hexdigest(), reader.command)
        self.assertTrue(all("\n" not in arg for arg in reader.command))

    def test_kernel_denial_and_unsupported_are_distinct_from_uid_zero(self):
        device = Mock()
        device.adb_uid = 0
        device.selector = ("-t", "11")
        row = f"package:{PACKAGE} uid:10100"
        device.command.side_effect = ["aarch64", "u:r:su:s0", row, row,
                                      "package:/data/app/example/base.apk", "root-app-reader-v3"]
        with patch("root_app_reader.scoped_device", return_value=device):
            reader = RootAppReader(None, 11, PACKAGE, {PACKAGE: DIGEST}, DIGEST)
        for code, expected, output in (
                (77, (None, "permission_denied"), b""),
                (78, (None, "unsupported"), b""),
                (74, (17, "read_failed"), b""),
                (75, (None, "process_changed"), b""),
                (0, (17, "readable"), b"readable 2 8192 4096")):
            device.command.side_effect = None
            device.command.return_value = "17"
            with patch("root_app_reader.subprocess.run",
                       return_value=SimpleNamespace(returncode=code, stdout=output)):
                self.assertEqual(reader.probe(42), expected)
        with patch("root_app_reader.subprocess.run") as probe:
            self.assertEqual(reader.probe(42, 19), (None, "process_changed"))
            probe.assert_not_called()
        with patch("root_app_reader.subprocess.run", side_effect=subprocess.TimeoutExpired("adb", 6)):
            self.assertEqual(reader.probe(42), (17, "timeout"))

    def test_single_multiple_and_continuous_share_scheduler(self):
        for mode, pids in (("single", [42]), ("single", [42, 43]), ("continuous", [42, 43])):
            with self.subTest(mode=mode, pids=pids), TemporaryDirectory() as temporary:
                folder = Path(temporary)
                reader = Mock(device=SimpleNamespace(model="ares"), uid=10100, context="u:r:su:s0",
                              apk_digest=DIGEST, failures={})
                # Both probes succeed; PID 43 is denied during capture instead.
                reader.probe.return_value = (17, "readable")
                def capture(pid, ticks, nonce, *_):
                    if pid == 43:
                        return b"", "permission_denied"
                    return ((f"EXTERNAL {nonce} {pid} {ticks}\nM 1000-1004 rw-p 0 0:0 0 [heap]\n"
                             "MAPS_END\nA 0\nD 0 6869\n").encode(), "timeout")
                reader.capture.side_effect = capture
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
                expected_count = 3 if mode == "continuous" else len(pids)
                self.assertEqual(len(result["snapshots"]), expected_count)
                self.assertEqual(reader.capture.call_count, expected_count)
                if mode == "continuous":
                    self.assertEqual([(row["sequence"], row["process"]["pid"]) for row in result["snapshots"]],
                                     [(1, 42), (1, 43), (2, 42)])
                    self.assertTrue(any(row.get("pid") == 43 and row["reason"] == "permission_denied"
                                        for row in result["skipped"]))
                for row in result["snapshots"]:
                    archived = inspect_snapshot(folder / id / (row["id"] + ".tftsnap"))
                    self.assertTrue(archived["verified"])
                    self.assertEqual(row["process"]["execution_uid"], 0)
                    self.assertEqual(row["termination_reason"],
                                     "timeout" if row["process"]["pid"] == 42 else "permission_denied")

    def test_terminal_probe_never_calls_capture_or_waits_remaining_slots(self):
        for reason in ("permission_denied", "unsupported"):
            with self.subTest(reason=reason), TemporaryDirectory() as temporary:
                reader = Mock(device=SimpleNamespace(model="ares"), uid=10100, context="u:r:su:s0",
                              apk_digest=DIGEST, failures={})
                # Even an inconsistent probe carrying ticks must fail closed.
                reader.probe.return_value = (17, reason)
                jobs = OwnedJobs(Path(temporary), reader.device, None, Lock(), root_app_digest=DIGEST,
                                 root_app_pins={PACKAGE: DIGEST})
                try:
                    with patch("owned_jobs.RootAppReader", return_value=reader):
                        job_id = jobs.start(dict(REQUEST, mode="continuous", duration_seconds=30,
                                                 interval_seconds=10))["id"]
                        jobs.worker.join(4)
                        self.assertFalse(jobs.worker.is_alive())
                    result = jobs.get(job_id)
                    self.assertEqual((result["state"], result["reason"]), ("FAILED", reason))
                    self.assertEqual(len(result["snapshots"]), 1)
                    self.assertEqual(result["snapshots"][0]["stats"]["captured_bytes"], 0)
                    reader.capture.assert_not_called()
                    reader.capture_to.assert_not_called()
                finally:
                    jobs.close()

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
