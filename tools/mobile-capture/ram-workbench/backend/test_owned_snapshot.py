"""Regression tests for the owned fixture; simulated transport is labeled."""
from contextlib import contextmanager
import errno
from hashlib import sha256
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Lock, Thread
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zipfile import ZipFile

from owned_archive import inspect_snapshot, snapshot_stats, write_snapshot
from fixture_session import write_fixture_snapshot
from owned_diff import diff_snapshots
from owned_jobs import CaptureBusy, OwnedJobs, configuration
from owned_reader import decode_stream, device_catalog, read_stream
from server import Handler

NONCE = "0" * 32
ACTIVE = {"PREPARING", "CAPTURING", "FINALIZING", "WAITING"}


def frames(nonce=NONCE, sequence=1, blocks=8, finish=True):
    # Simulated transport, with five full map inventory entries.
    parts = [
        f"OWNED {nonce} 123 4096 2000",
        "M 1000-2000 ---p 00000000 00:00 0",
        "M 2000-3000 rw-p 00000000 00:00 0",
        "M 3000-4000 r--p 00000000 00:00 0",
        "M 4000-6000 ---p 00000000 00:00 0",
        "M 6000-9000 r-xp 00000000 01:02 1 /lab/probe",
        "MAPS_END",
    ]
    for index in range(blocks):
        parts.append(f"D {index * 1024} " + ("{:02x}".format(0x40 + sequence + index // 4) * 1024))
    if finish:
        parts.append("DONE")
    return ("\n".join(parts) + "\n").encode()


class ArchiveTests(unittest.TestCase):
    def test_device_catalog_exposes_only_device_transports(self):
        text = ("usb-one device model:Redmi_K40G device:ares transport_id:8\n"
                "usb-two device usb:2-1 device:ares transport_id:9\n"
                "socket:5555 device device:ares transport_id:10\n"
                "wireless._adb-tls-connect._tcp device device:ares transport_id:11\n"
                "offline unauthorized device:ares transport_id:12\n"
                "other device device:different transport_id:13\n")
        with patch("owned_reader.Pilot") as host:
            host.return_value.command.return_value = text
            rows = device_catalog(SimpleNamespace(adb="adb", model="ares"))
        self.assertEqual(rows, [{"id": 8, "model": "ares", "label": "Redmi K40G"},
                                {"id": 9, "model": "ares", "label": "ares"}])

    def test_adb_crlf_stream(self):
        identity, data, rows, _, reason, verified = decode_stream(
            frames().replace(b"\n", b"\r\n"), NONCE, 1, "completed")
        self.assertTrue(identity["inventory_complete"])
        self.assertEqual(len(rows), 5)
        self.assertEqual(data, b"A" * 4096 + b"B" * 4096)
        self.assertEqual(reason, "completed")
        self.assertTrue(verified)
        stats = snapshot_stats(rows, len(data))
        for group in ("permissions", "backing", "sharing", "status"):
            self.assertEqual(sum(stats[f"bytes_by_{group}"].values()), stats["mapped_bytes"])

    def test_complete_inventory_excludes_guard_and_nonfixture(self):
        identity, data, rows, maps, reason, verified = decode_stream(frames(), NONCE, 1, "completed")
        self.assertTrue(identity["inventory_complete"])
        self.assertEqual(len(maps.splitlines()), len(rows))
        self.assertEqual([r["status"] for r in rows], ["not_eligible", "captured", "captured", "not_eligible", "not_eligible"])
        self.assertEqual(rows[3]["reason"], "no_read_permission")
        self.assertEqual(rows[4]["backing"], "file")
        self.assertEqual(data, b"A" * 4096 + b"B" * 4096)
        self.assertEqual(reason, "completed")
        self.assertTrue(verified)

    def test_partial_and_missing_ranges_exclude_unfinished_frame(self):
        raw = frames(blocks=5, finish=False) + b"D 5120 ffff"
        _, data, rows, maps, reason, _ = decode_stream(raw, NONCE, 1, "timeout")
        self.assertEqual(len(data), 5120)
        self.assertEqual(rows[2]["status"], "partial")
        with TemporaryDirectory() as temp:
            path = Path(temp) / "snapshot.tftsnap"
            write_snapshot(path, {"status": "incomplete", "termination_reason": reason}, data, rows, maps)
            result = inspect_snapshot(path)
            self.assertTrue(result["verified"])
            self.assertEqual(result["missing_ranges"], [{"start": "3400", "end": "4000", "bytes": 3072, "reason": "timeout"}])
            self.assertEqual(result["manifest"]["stats"]["captured_bytes"], 5120)
            # Replace bytes without updating the integrity manifest.
            tampered = path.with_name("changed.tftsnap")
            with ZipFile(path) as source, ZipFile(tampered, "w") as target:
                for name in source.namelist():
                    target.writestr(name, b"X" * len(data) if name == "memory.bin" else source.read(name))
            self.assertFalse(inspect_snapshot(tampered)["verified"])

    def test_archive_budget_checks_exact_size_and_preserves_existing_archive(self):
        _, data, rows, maps, reason, _ = decode_stream(frames(), NONCE, 1, "completed")
        manifest = {"status": "complete", "termination_reason": reason}
        with TemporaryDirectory() as temp:
            path = Path(temp) / "existing.tftsnap"
            write_snapshot(path, manifest, data, rows, maps)
            size = path.stat().st_size
            original = path.read_bytes()
            rejected = path.with_name("rejected.tftsnap")
            with self.assertRaises(OSError) as failure:
                write_snapshot(rejected, manifest, data, rows, maps, max_archive_bytes=size - 1)
            self.assertEqual(failure.exception.errno, errno.ENOSPC)
            self.assertFalse(rejected.exists())
            self.assertFalse(rejected.with_suffix(".tmp").exists())
            self.assertEqual(path.read_bytes(), original)
            accepted = path.with_name("accepted.tftsnap")
            write_snapshot(accepted, manifest, data, rows, maps, max_archive_bytes=size)
            self.assertEqual(accepted.stat().st_size, size)
            self.assertTrue(inspect_snapshot(accepted)["verified"])

    def test_archive_reserve_before_and_after_write(self):
        _, data, rows, maps, _, _ = decode_stream(frames(), NONCE, 1, "completed")
        with TemporaryDirectory() as temp:
            path = Path(temp) / "snapshot.tftsnap"
            for spaces in ([0], [10**9, 0]):
                with self.subTest(spaces=spaces):
                    with patch("owned_archive.shutil.disk_usage",
                               side_effect=[SimpleNamespace(free=value) for value in spaces]):
                        with self.assertRaises(OSError) as failure:
                            write_snapshot(path, {}, data, rows, maps, disk_reserve=1024)
                    self.assertEqual(failure.exception.errno, errno.ENOSPC)
                    self.assertFalse(path.exists())
                    self.assertFalse(path.with_suffix(".tmp").exists())

    def test_existing_pending_file_is_not_removed(self):
        _, data, rows, maps, _, _ = decode_stream(frames(), NONCE, 1, "completed")
        with TemporaryDirectory() as temp:
            path = Path(temp) / "snapshot.tftsnap"
            pending = path.with_suffix(".tmp")
            pending.write_bytes(b"other writer")
            with self.assertRaises(FileExistsError):
                write_snapshot(path, {}, data, rows, maps)
            self.assertEqual(pending.read_bytes(), b"other writer")
            self.assertFalse(path.exists())

    def test_region_error_keeps_later_buffer_and_packed_offsets(self):
        lines = frames().splitlines()
        start = lines.index(b"MAPS_END") + 1
        for prefix_blocks in (0, 2):
            with self.subTest(prefix_blocks=prefix_blocks), TemporaryDirectory() as temp:
                offset = prefix_blocks * 1024
                raw = b"\n".join(lines[:start + prefix_blocks] +
                                 [f"E {offset} permission_denied".encode()] +
                                 lines[start + 4:]) + b"\n"
                identity, data, rows, maps, reason, verified = decode_stream(raw, NONCE, 1, "completed")
                self.assertEqual((data, reason, verified),
                                 (b"A" * offset + b"B" * 4096, "region_read_errors", True))
                self.assertEqual(rows[1]["status"], "partial" if offset else "permission_denied")
                self.assertEqual(rows[1]["reason"], "permission_denied")
                self.assertEqual(rows[2]["payload_offset"], offset)
                self.assertEqual(rows[2]["status"], "captured")
                path = Path(temp) / "fault.tftsnap"
                write_snapshot(path, {"status": "incomplete", "termination_reason": reason}, data, rows, maps)
                result = inspect_snapshot(path, view=(0x3000, 0))
                self.assertTrue(result["verified"])
                self.assertEqual(result["missing_ranges"], [{
                    "start": format(0x2000 + offset, "x"), "end": "3000",
                    "bytes": 4096 - offset, "reason": "permission_denied"}])
                self.assertEqual(bytes.fromhex(result["view"]["hex"]), b"B" * 256)

    def test_invalid_region_error_does_not_skip_bytes(self):
        raw = frames(blocks=1, finish=False) + b"E 2048 permission_denied\n"
        _, data, rows, _, reason, _ = decode_stream(raw, NONCE, 1, "completed")
        self.assertEqual((data, reason), (b"A" * 1024, "read_failed"))
        self.assertEqual(rows[1]["reason"], "read_failed")

    @unittest.skipUnless(sys.platform.startswith("linux") and shutil.which("cc"), "requires Linux and a C compiler")
    def test_native_first_region_revoked_after_inventory(self):
        with TemporaryDirectory() as temp:
            binary = Path(temp) / "probe"
            source = Path(__file__).with_name("permission_probe.c")
            subprocess.run(["cc", "-O2", "-Wall", "-Wextra", "-Werror",
                            "-DTFT_OWNED_TEST_REVOKE_FIRST", str(source), "-o", str(binary)],
                           check=True, timeout=30)
            raw = subprocess.check_output([str(binary), "--stream-owned", NONCE, "1", "5000"], timeout=10)
        identity, data, rows, maps, reason, verified = decode_stream(raw, NONCE, 1, "completed")
        size = identity["page_size"]
        eligible = [row for row in rows if row["eligible"]]
        self.assertEqual((data, reason, verified), (b"B" * size, "region_read_errors", True))
        self.assertEqual([row["status"] for row in eligible], ["permission_denied", "captured"])
        self.assertEqual([row["payload_offset"] for row in eligible], [None, 0])
        self.assertEqual(len(rows), len(maps.splitlines()))

    def test_changed_mapping_is_rejected(self):
        _, data, _, _, reason, _ = decode_stream(frames().replace(b"3000-4000 r--p", b"3000-4000 rw-p"),
                                                  NONCE, 1, "completed")
        self.assertEqual((data, reason), (b"", "mapping_changed"))

    def test_wrong_process_nonce_is_rejected(self):
        _, data, _, _, reason, _ = decode_stream(frames(), "1" * 32, 1, "completed")
        self.assertEqual((data, reason), (b"", "read_failed"))

    def test_frame_mismatch_keeps_only_verified_prefix(self):
        for offset in (0, 2048):
            with self.subTest(offset=offset):
                raw = frames().replace(f"D {offset} 41".encode(), f"D {offset} 42".encode())
                _, data, regions, _, reason, verified = decode_stream(raw, NONCE, 1, "completed")
                self.assertEqual((data, reason, verified), (b"A" * offset, "read_failed", bool(offset)))
                self.assertEqual(sum(row["captured_bytes"] for row in regions), offset)

    def test_open_v1_snapshot(self):
        memory = b"abc"
        manifest = dict(format="tft-ram-snapshot", format_version=1, kind="process_full", bytes=len(memory),
                        memory_sha256=sha256(memory).hexdigest(), regions=[{"index": 0}],
                        segments=[dict(bytes=3, file_offset=0, mapping_index=0, address="1000",
                                       requested_bytes=5, error="EFAULT")])
        with TemporaryDirectory() as temp:
            path = Path(temp) / "legacy.tftsnap"
            with ZipFile(path, "w") as archive:
                archive.writestr("manifest.json", json.dumps(manifest))
                archive.writestr("memory.bin", memory)
                archive.writestr("maps-before.txt", "test")
                archive.writestr("maps-after.txt", "test")
            result = inspect_snapshot(path)
        self.assertTrue(result["verified"])
        self.assertEqual(result["regions"][0]["preview"], "61 62 63")
        self.assertEqual(result["missing_ranges"][0]["start"], "1003")

    @unittest.skipUnless(os.environ.get("TFT_TEST_PROBE"), "set TFT_TEST_PROBE to the native fixture executable")
    def test_real_native_own_memory(self):
        raw = subprocess.check_output([os.environ["TFT_TEST_PROBE"], "--stream-owned", NONCE, "3", "1000"])
        identity, data, rows, maps, reason, verified = decode_stream(raw, NONCE, 3, "completed")
        size = identity["page_size"]
        self.assertEqual(data, b"C" * size + b"D" * size)
        self.assertEqual(len(rows), len(maps.splitlines()))
        self.assertEqual(sum(row["captured_bytes"] for row in rows), 2 * size)
        self.assertTrue(any(row["reason"] == "no_read_permission" and row["size"] >= size for row in rows))
        self.assertTrue(verified)
        self.assertEqual(reason, "completed")

    def test_stop_subprocess_and_keep_complete_transport_frames(self):
        # A host child acts as ADB and reports one frame before stalling.
        for mode in ("timeout", "cancelled"):
            with self.subTest(mode=mode), TemporaryDirectory() as temp:
                script = Path(temp) / "slow.py"
                signal = Path(temp) / "ready"
                raw = frames(blocks=1, finish=False)
                script.write_text(f"import pathlib, sys, time\n"
                                  f"sys.stdout.buffer.write({raw!r}); sys.stdout.flush()\n"
                                  f"pathlib.Path({str(signal)!r}).touch(); time.sleep(20)\n", encoding="utf-8")
                device = SimpleNamespace(adb=sys.executable, selector=(str(script),))
                cancel = Event()

                def cancel_after_frame():
                    until = time.monotonic() + 1
                    while not signal.exists() and time.monotonic() < until:
                        time.sleep(.01)
                    if mode == "cancelled":
                        cancel.set()

                thread = Thread(target=cancel_after_frame)
                thread.start()
                result, reason = read_stream(device, "/fixture", NONCE, 1, time.monotonic() + 1, cancel)
                thread.join()
                self.assertEqual((result, reason), (raw, mode))


class DiffTests(unittest.TestCase):
    def snapshot(self, folder, name, raw, sequence, reason):
        nonce = sha256(name.encode()).hexdigest()[:32]
        raw = raw.replace(NONCE.encode(), nonce.encode(), 1)
        identity, data, rows, maps, reason, _ = decode_stream(raw, nonce, sequence, reason)
        path = folder / f"{name}.tftsnap"
        write_snapshot(path, {"id": name, "process": identity}, data, rows, maps)
        return path

    def test_relocated_buffers_and_partial_snapshot(self):
        raw = frames(sequence=2, blocks=5, finish=False)
        for before, after in [(b"6000-9000", b"e000-11000"), (b"4000-6000", b"c000-e000"),
                              (b"3000-4000", b"b000-c000"), (b"2000-3000", b"a000-b000"),
                              (b"1000-2000", b"9000-a000"), (b"4096 2000", b"4096 a000")]:
            raw = raw.replace(before, after)
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            old = self.snapshot(folder, "old", frames(), 1, "completed")
            new = self.snapshot(folder, "new", raw, 2, "timeout")
            change = diff_snapshots(old, new)
        self.assertEqual(change["totals"], dict(compared_bytes=5120, changed_bytes=5120, unknown_bytes=3072))
        self.assertEqual(change["mapping_changes"], [])
        self.assertEqual({row["right_start"] for row in change["buffers"]}, {"a000", "b000"})
        self.assertEqual(change["unpaired_mappings"], {"left": 1, "right": 1})

    def test_mapping_add_remove_and_permission_change(self):
        old_raw = frames().replace(b"MAPS_END", b"M a000-b000 r--p 00000000 01:02 2 /old\nMAPS_END")
        new_raw = frames().replace(b"r-xp 00000000 01:02 1", b"r--p 00000000 01:02 1")
        new_raw = new_raw.replace(b"MAPS_END", b"M a000-b000 r--p 00000000 01:02 2 /new\nMAPS_END")
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            old = self.snapshot(folder, "old", old_raw, 1, "completed")
            new = self.snapshot(folder, "new", new_raw, 1, "completed")
            change = diff_snapshots(old, new)
        self.assertEqual({row["status"] for row in change["mapping_changes"]}, {"added", "removed", "changed"})
        self.assertEqual(change["totals"]["changed_bytes"], 0)


@contextmanager
def simulated_prepare(*args, **kwargs):
    yield None, "/fixture"


def simulated_read(pilot, remote, nonce, sequence, deadline, cancel, progress=None):
    return frames(nonce, sequence), "completed"


class JobTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        prep = patch("owned_jobs.prepare", simulated_prepare)
        prep.start()
        self.addCleanup(prep.stop)
        read = patch("owned_jobs.read_stream", side_effect=simulated_read)
        self.read = read.start()
        self.addCleanup(read.stop)
        self.jobs = OwnedJobs(self.root / "v2", SimpleNamespace(model="ares"), None, Lock())
        self.addCleanup(self.jobs.close)

    def wait(self, predicate):
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline:
            job = self.jobs.get()
            if job and predicate(job):
                return job
            time.sleep(.01)
        self.fail(f"Job did not reach expected state: {self.jobs.get()}")

    def test_session_and_persistence(self):
        config = dict(mode="continuous", max_capture_seconds=.1, duration_seconds=.35, interval_seconds=.1)
        job = self.jobs.start(config)
        with self.assertRaises(CaptureBusy):
            self.jobs.start(config)
        job = self.wait(lambda row: row["state"] not in ACTIVE)
        self.assertEqual(job["state"], "COMPLETED")
        self.assertEqual([row["sequence"] for row in job["snapshots"]], [1, 2, 3, 4])
        recovered = OwnedJobs(self.jobs.output, self.jobs.pilot, None, Lock()).get(job["id"])
        self.assertEqual(recovered, job)

    def test_region_failure_does_not_abort_continuous_session(self):
        def partial(pilot, remote, nonce, sequence, deadline, cancel, progress=None):
            lines = frames(nonce, sequence).splitlines()
            start = lines.index(b"MAPS_END") + 1
            return b"\n".join(lines[:start] + [b"E 0 read_failed"] + lines[start + 4:]) + b"\n", "completed"
        self.read.side_effect = partial
        self.jobs.start(dict(mode="continuous", max_capture_seconds=.1, duration_seconds=.35, interval_seconds=.1))
        job = self.wait(lambda row: row["state"] not in ACTIVE)
        self.assertEqual(job["state"], "PARTIAL")
        self.assertEqual([row["sequence"] for row in job["snapshots"]], [1, 2, 3, 4])
        for row in job["snapshots"]:
            self.assertEqual(row["termination_reason"], "region_read_errors")
            self.assertEqual(row["stats"]["captured_bytes"], 4096)

    def test_stopping_session_keeps_archive(self):
        config = dict(mode="continuous", max_capture_seconds=.4, duration_seconds=1, interval_seconds=.5)
        job = self.jobs.start(config)
        self.wait(lambda row: row["snapshots"])
        self.assertTrue(self.jobs.cancel(job["id"]))
        job = self.wait(lambda row: row["state"] not in ACTIVE)
        self.assertEqual(job["state"], "CANCELLED")
        self.assertEqual(len(job["snapshots"]), 1)

    def test_cancel_during_capture_keeps_received_frames(self):
        def cancelled(_, __, nonce, sequence, deadline, cancel, progress):
            raw = frames(nonce, sequence, 1, False)
            progress(raw)
            cancel.wait(.5)
            return raw, "cancelled"
        self.read.side_effect = cancelled
        job = self.jobs.start(dict(mode="single", max_capture_seconds=1))
        reading = self.wait(lambda row: row["state"] == "CAPTURING" and row["progress"])
        self.assertEqual(reading["progress"]["captured_bytes"], 1024)
        self.assertEqual(reading["progress"]["eligible_missing_bytes"], 7168)
        self.jobs.cancel(job["id"])
        job = self.wait(lambda row: row["state"] not in ACTIVE)
        self.assertEqual(job["state"], "CANCELLED")
        self.assertEqual(job["snapshots"][0]["stats"]["captured_bytes"], 1024)

    def test_timeout_partial_and_storage_limit(self):
        self.read.side_effect = lambda _, __, nonce, sequence, *_args: (frames(nonce, sequence, 1, False), "timeout")
        config = dict(mode="single", max_capture_seconds=.1)
        first = self.jobs.start(config)
        result = self.wait(lambda row: row["state"] not in ACTIVE)
        self.assertEqual(result["state"], "PARTIAL")
        snapshot = result["snapshots"][0]
        archive = self.jobs.output / first["id"] / f"{snapshot['id']}.tftsnap"
        self.assertTrue(inspect_snapshot(archive)["verified"])
        with patch("owned_jobs.shutil.disk_usage", return_value=SimpleNamespace(free=0)):
            self.jobs.start(config)
            result = self.wait(lambda row: row["state"] not in ACTIVE)
        self.assertEqual(result["reason"], "storage_limit")
        self.assertFalse(result["snapshots"])

    def test_session_budget_preserves_first_snapshot_when_next_does_not_fit(self):
        config = dict(mode="single", max_capture_seconds=.2)
        self.jobs.start(config)
        first = self.wait(lambda row: row["state"] not in ACTIVE)
        size = first["snapshots"][0]["archive_bytes"]
        with patch("owned_jobs.SESSION_LIMIT", size + size // 2):
            self.jobs.start(dict(mode="continuous", max_capture_seconds=.2,
                                 duration_seconds=.5, interval_seconds=.25))
            result = self.wait(lambda row: row["state"] not in ACTIVE)
        self.assertEqual(result["state"], "PARTIAL")
        self.assertEqual(result["reason"], "storage_limit")
        self.assertEqual(len(result["snapshots"]), 1)
        self.assertEqual(result["skipped"], [{"sequence": 2, "reason": "storage_limit"}])
        folder = self.jobs.output / result["id"]
        archives = list(folder.glob("*.tftsnap"))
        self.assertEqual(len(archives), 1)
        self.assertTrue(inspect_snapshot(archives[0])["verified"])
        self.assertEqual(list(folder.glob("*.tmp")), [])
        self.assertEqual(self.jobs.get(result["id"])["reason"], "storage_limit")

    def test_history_budget_prevents_new_session_when_full(self):
        config = dict(mode="single", max_capture_seconds=.2)
        self.jobs.start(config)
        first = self.wait(lambda row: row["state"] not in ACTIVE)
        self.assertEqual(first["state"], "COMPLETED")
        archive = self.jobs.output / first["id"] / (first["snapshots"][0]["id"] + ".tftsnap")
        original = archive.read_bytes()
        self.jobs.history_limit = len(original)
        self.jobs.start(config)
        result = self.wait(lambda row: row["state"] not in ACTIVE)
        self.assertEqual(result["state"], "FAILED")
        self.assertEqual(result["reason"], "storage_limit")
        self.assertEqual(result["snapshots"], [])
        self.assertEqual(result["storage"]["history_archive_bytes"], len(original))
        self.assertEqual(result["storage"]["remaining_archive_bytes"], 0)
        self.assertEqual(archive.read_bytes(), original)
        self.assertTrue(inspect_snapshot(archive)["verified"])

    def test_slow_snapshot_skips_and_never_overlaps(self):
        def slow(*args):
            if args[3] == 1:
                time.sleep(.22)
            return simulated_read(*args)
        self.read.side_effect = slow
        self.jobs.start(dict(mode="continuous", max_capture_seconds=.4, duration_seconds=.45, interval_seconds=.18))
        result = self.wait(lambda row: row["state"] not in ACTIVE)
        self.assertEqual(result["skipped"], [{"sequence": 2, "reason": "previous_capture_overran"}])
        self.assertEqual([r["sequence"] for r in result["snapshots"]], [1, 3])
        self.assertEqual(result["state"], "PARTIAL")

    def test_transport_loss_keeps_received_data(self):
        self.read.side_effect = lambda _, __, nonce, sequence, *_args: (frames(nonce, sequence, 5, False), "read_failed")
        self.jobs.start(dict(mode="single", max_capture_seconds=.1))
        result = self.wait(lambda row: row["state"] not in ACTIVE)
        self.assertEqual(result["state"], "PARTIAL")
        self.assertEqual(result["snapshots"][0]["stats"]["captured_bytes"], 5120)

    def test_configuration_rejects_pid_and_invalid_duration(self):
        with self.assertRaises(ValueError):
            configuration(dict(mode="single", max_capture_seconds=1, pid=123))
        with self.assertRaises(ValueError):
            configuration(dict(mode="single", max_capture_seconds=float("nan")))

    def test_incremental_configuration(self):
        config = dict(mode="continuous", max_capture_seconds=1, duration_seconds=2,
                      interval_seconds=1, storage_mode="incremental")
        self.assertEqual(configuration(config)["storage_mode"], "incremental")
        with self.assertRaises(ValueError):
            configuration(dict(mode="single", max_capture_seconds=1, storage_mode="incremental"))
        with self.assertRaises(ValueError):
            configuration(dict(config, storage_mode="unknown"))

    def test_incremental_continuous_session_persists_delta(self):
        # Simulate a fixture with stable payload across two captures. The normal
        # native fixture deliberately changes every byte as its sequence advances.
        self.read.side_effect = lambda _, __, nonce, sequence, *_args: (frames(nonce, 1), "completed")
        def stable_decode(raw, nonce, sequence, reason):
            return decode_stream(raw, nonce, 1, reason)
        config = dict(mode="continuous", max_capture_seconds=.2, duration_seconds=.5,
                      interval_seconds=.25, storage_mode="incremental")
        with patch("owned_jobs.decode_stream", side_effect=stable_decode):
            self.jobs.start(config)
            result = self.wait(lambda row: row["state"] not in ACTIVE)
        self.assertEqual(result["state"], "COMPLETED")
        first, second = result["snapshots"]
        self.assertEqual(first["storage_mode"], "full")
        self.assertEqual(second["storage_mode"], "delta")
        self.assertEqual(second["baseline_id"], first["id"])
        self.assertLess(second["archive_bytes"], second["full_archive_bytes"])
        self.assertEqual(result["storage"]["history_archive_bytes"],
                         first["archive_bytes"] + second["archive_bytes"])
        recovered = OwnedJobs(self.jobs.output, self.jobs.pilot, None, Lock()).get(result["id"])
        self.assertEqual(recovered, result)

    def test_incremental_http_inspect_download_and_diff(self):
        folder = self.jobs.output / ("a" * 32)
        folder.mkdir()
        base_id, delta_id = "b" * 32, "c" * 32
        identity, payload, regions, maps, reason, verified = decode_stream(frames(), NONCE, 1, "completed")
        manifest = dict(process=identity, status="complete", termination_reason=reason)
        first = write_fixture_snapshot(folder, base_id, dict(manifest, id=base_id),
                                       payload, regions, maps)
        second = write_fixture_snapshot(folder, delta_id, dict(manifest, id=delta_id),
                                        payload, regions, maps, baseline_id=base_id)
        self.assertEqual(first["storage_mode"], "full")
        self.assertEqual(second["storage_mode"], "delta")
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        server.host = f"127.0.0.1:{server.server_port}"
        server.owned = self.jobs
        thread = Thread(target=server.serve_forever)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        base = f"http://{server.host}/api/owned/{folder.name}"
        with urlopen(f"{base}/snapshots/{delta_id}", timeout=2) as response:
            self.assertTrue(json.load(response)["verified"])
        with urlopen(f"{base}/snapshots/{delta_id}?address=2000&offset=0", timeout=2) as response:
            self.assertEqual(len(bytes.fromhex(json.load(response)["view"]["hex"])), 256)
        with urlopen(f"{base}/snapshots/{delta_id}/download", timeout=2) as response:
            self.assertEqual(response.read(4), b"PK\x03\x04")
        with urlopen(f"{base}/diff/{base_id}/{delta_id}", timeout=2) as response:
            self.assertEqual(json.load(response)["totals"]["changed_bytes"], 0)
        self.assertEqual(len(list(folder.glob("*.tftsnap"))), 1)
        self.assertEqual(len(list(folder.glob("*.delta"))), 1)

    def test_http_start_download_inspect_and_origin_check(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        server.host = f"127.0.0.1:{server.server_port}"
        server.owned = self.jobs
        thread = Thread(target=server.serve_forever)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        base = f"http://{server.host}/api/owned"
        body = b'{"mode":"single","max_capture_seconds":1}'
        with self.assertRaises(HTTPError) as denied:
            urlopen(Request(base, data=body, headers={"Content-Type": "application/json"}), timeout=2)
        self.assertEqual(denied.exception.code, 403)
        denied.exception.close()
        request = Request(base, data=body, headers={"Content-Type": "application/json", "Origin": f"http://{server.host}"})
        with urlopen(request, timeout=2) as response:
            self.assertEqual(response.status, 202)
        job = self.wait(lambda row: row["state"] not in ACTIVE)
        with urlopen(f"{base}/{job['id']}/session", timeout=2) as response:
            self.assertEqual(json.load(response)["state"], "COMPLETED")
        path = f"{base}/{job['id']}/snapshots/{job['snapshots'][0]['id']}"
        with urlopen(path, timeout=2) as response:
            self.assertTrue(json.load(response)["verified"])
        with urlopen(path + "?address=2000&offset=4000", timeout=2) as response:
            view = json.load(response)["view"]
            self.assertEqual(len(bytes.fromhex(view["hex"])), 96)
            self.assertEqual(view["start"], "2fa0")
        with urlopen(path + "/download", timeout=2) as response:
            self.assertEqual(response.read(4), b"PK\x03\x04")


if __name__ == "__main__":
    unittest.main()
