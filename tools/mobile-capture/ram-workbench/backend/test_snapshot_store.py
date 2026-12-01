from contextlib import closing
from io import BytesIO
from pathlib import Path
from random import Random
import sqlite3
import subprocess
import sys
from time import monotonic, sleep
from tempfile import TemporaryDirectory
from threading import Event, Lock
import unittest
from unittest.mock import patch

from owned_archive import export_snapshot, inspect_snapshot, write_snapshot
from owned_diff import addressed_changes, diff_snapshots
from owned_jobs import OwnedJobs
from snapshot_store import CHUNK_BYTES, SnapshotStore, StorageCancelled, _codec


try:
    _codec()
except RuntimeError:
    HAS_ZSTD = False
else:
    HAS_ZSTD = True


@unittest.skipUnless(HAS_ZSTD, "Zstandard unavailable")
class SnapshotStoreTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.store = SnapshotStore(self.root / "storage")

    def test_growing_independent_snapshots_and_pruning(self):
        first = b"a" * CHUNK_BYTES
        second = first * 2 + b"b"
        base = self.store.save("baseline", BytesIO(first), b"{}", len(first))
        new = self.store.save("incremental", BytesIO(second), b"{}", len(second))
        self.assertEqual((base["new_chunks"], new["new_chunks"], new["reused_chunks"]), (1, 1, 2))
        self.assertEqual(self.store.status()["unique_bytes"], CHUNK_BYTES + 1)
        self.assertEqual(self.store.prune(["baseline"]), 0)
        reopened = SnapshotStore(self.store.root)
        restored = BytesIO()
        self.assertEqual(reopened.reconstruct("incremental", restored), new["payload_sha256"])
        self.assertEqual(restored.getvalue(), second)
        self.assertEqual(reopened.prune(["incremental"]), 2)
        self.assertEqual(reopened.status()["snapshots"], 0)

    def test_cancel_space_and_truncated_stream_roll_back(self):
        abort = Event()

        class CancellingSource(BytesIO):
            def read(self, size):
                block = super().read(size)
                abort.set()
                return block

        data = b"z" * CHUNK_BYTES
        with self.assertRaises(StorageCancelled):
            self.store.save("cancelled", CancellingSource(data), b"{}", len(data), cancel=abort)
        with self.assertRaises(OSError):
            self.store.save("budget", BytesIO(data), b"{}", len(data), max_written=2)
        with self.assertRaises(ValueError):
            self.store.save("truncated", BytesIO(data), b"{}", len(data) + 1)
        with patch("snapshot_store.shutil.disk_usage") as usage:
            usage.return_value.free = 0
            with self.assertRaises(OSError):
                self.store.save("no_space", BytesIO(data), b"{}", len(data))
        self.assertEqual(self.store.status()["snapshots"], 0)
        self.assertEqual(self.store.status()["compressed_bytes"], 0)

    def test_sqlite_full_keeps_previous_snapshot(self):
        self.store.save("baseline", BytesIO(b"stable"), b"{}", 6)
        original = self.store._connect

        def constrained():
            db = original()
            pages = db.execute("PRAGMA page_count").fetchone()[0]
            db.execute(f"PRAGMA max_page_count={pages}")
            return db

        data = Random(73).randbytes(CHUNK_BYTES)
        with patch.object(self.store, "_connect", side_effect=constrained):
            with self.assertRaises(sqlite3.OperationalError) as raised:
                self.store.save("disk_full", BytesIO(data), b"{}", len(data))
        self.assertEqual(raised.exception.sqlite_errorcode, sqlite3.SQLITE_FULL)
        self.assertFalse(self.store.contains("disk_full"))
        output = BytesIO()
        self.store.reconstruct("baseline", output)
        self.assertEqual(output.getvalue(), b"stable")

    def test_database_quota_rolls_back_growth_and_preserves_baseline(self):
        limit = 2 * CHUNK_BYTES
        store = SnapshotStore(self.root / "limited", max_database_bytes=limit)
        store.save("baseline", BytesIO(b"stable"), b"{}", 6)
        payload = Random(74).randbytes(3 * CHUNK_BYTES)
        with self.assertRaises(sqlite3.OperationalError) as raised:
            store.save("too_large", BytesIO(payload), b"{}", len(payload))
        self.assertEqual(raised.exception.sqlite_errorcode, sqlite3.SQLITE_FULL)
        self.assertFalse(store.contains("too_large"))
        status = store.status()
        self.assertEqual(status["database_limit_bytes"], limit)
        self.assertLessEqual(status["database_bytes"], limit)
        reopened = SnapshotStore(store.root, max_database_bytes=limit)
        restored = BytesIO()
        reopened.reconstruct("baseline", restored)
        self.assertEqual(restored.getvalue(), b"stable")

    def test_lower_quota_does_not_delete_or_block_reading_existing_snapshots(self):
        payload = Random(75).randbytes(2 * CHUNK_BYTES)
        self.store.save("baseline", BytesIO(payload), b"{}", len(payload))
        limited = SnapshotStore(self.store.root, max_database_bytes=CHUNK_BYTES)
        with self.assertRaises(OSError):
            limited.save("next", BytesIO(b"new"), b"{}", 3)
        self.assertFalse(limited.contains("next"))
        restored = BytesIO()
        limited.reconstruct("baseline", restored)
        self.assertEqual(restored.getvalue(), payload)

    def test_host_crash_preserves_previous_checkpoint(self):
        self.store.save("baseline", BytesIO(b"verified"), b"{}", 8)
        ready = self.root / "writer-ready"
        script = """
from pathlib import Path
from random import Random
import sys
import time

from snapshot_store import CHUNK_BYTES, SnapshotStore

class Interrupted:
    def read(self, size):
        if not self.started:
            self.started = True
            return b"x" * size
        Path(sys.argv[2]).touch()
        time.sleep(30)
    started = False

SnapshotStore(Path(sys.argv[1])).save("interrupted", Interrupted(), b"{}", 2 * CHUNK_BYTES)
"""
        writer = subprocess.Popen([sys.executable, "-B", "-c", script, str(self.store.root), str(ready)],
                                  cwd=Path(__file__).parent)
        try:
            deadline = monotonic() + 8
            while monotonic() < deadline and writer.poll() is None and not ready.exists():
                sleep(.05)
            self.assertIsNone(writer.poll())
            self.assertTrue(ready.is_file())
        finally:
            if writer.poll() is None:
                writer.kill()
            writer.wait(timeout=5)
        reopened = SnapshotStore(self.store.root)
        restored = BytesIO()
        reopened.reconstruct("baseline", restored)
        self.assertEqual(restored.getvalue(), b"verified")
        self.assertFalse(reopened.contains("interrupted"))
        self.assertEqual(reopened.status()["unique_bytes"], 8)

    def test_chunk_and_manifest_corruption_are_rejected(self):
        self.store.save("one", BytesIO(b"valid"), b"{}", 5)
        with closing(sqlite3.connect(self.store.path)) as db, db:
            db.execute("UPDATE chunks SET compressed=?", (b"invalid",))
        with self.assertRaisesRegex(ValueError, "Zstandard"):
            self.store.reconstruct("one", BytesIO())
        with self.assertRaisesRegex(ValueError, "Zstandard"):
            self.store.save("two", BytesIO(b"valid"), b"{}", 5)
        with closing(sqlite3.connect(self.store.path)) as db, db:
            db.execute("UPDATE snapshots SET manifest=?", (b'{"altered":true}',))
        with self.assertRaisesRegex(ValueError, "manifest"):
            self.store.reconstruct("one", BytesIO())

    def test_encrypted_store_requires_matching_key_and_round_trips(self):
        try:
            import cryptography
        except ImportError:
            self.skipTest("cryptography unavailable")
        key = b"I" * 32
        root = self.root / "encrypted"
        store = SnapshotStore(root, key=key)
        data = b"private raw test data"
        metadata = b"private metadata"
        store.save("baseline", BytesIO(data), metadata, len(data))
        for candidate in (None, b"W" * 32):
            with self.assertRaises(ValueError):
                SnapshotStore(root, key=candidate)
        with closing(sqlite3.connect(store.path)) as db:
            self.assertNotEqual(db.execute("SELECT manifest FROM snapshots").fetchone()[0], metadata)
        with SnapshotStore(root, key=key).open("baseline") as (restored_metadata, payload):
            self.assertEqual(restored_metadata, metadata)
            self.assertEqual(payload.read(len(data)), data)

    def test_checkpoint_and_retention_preserve_retained_snapshot(self):
        out = self.root / "output"
        jobs = OwnedJobs(out, None, None, Lock(), snapshot_store=self.store)
        for identity in ("older", "newer"):
            path = out / "session" / (identity + ".tftsnap")
            write_snapshot(path, dict(id=identity, session_id="session"),
                           b"", [], "", kind="owned_fixture", store=self.store)
        restored = jobs.get("session")
        self.assertEqual(restored["reason"], "host_interrupted")
        self.assertEqual([row["id"] for row in restored["snapshots"]], ["older", "newer"])
        self.assertEqual(self.store.retain_latest(1), ["session/older"])
        self.assertTrue(self.store.contains("session/older"))
        self.assertEqual(self.store.retain_latest(1, apply=True), ["session/older"])
        self.assertEqual([row["id"] for row in jobs.get("session")["snapshots"]], ["newer"])

    def test_addressed_mapping_changes_distinguish_replacement_and_resize(self):
        def row(addr, size, name="", access="rw-p"):
            return dict(start=addr, size=size, pathname=name, backing="anonymous", permissions=access, sharing="private")

        left = [row("1000", 4096), row("3000", 8192), row("5000", 4096, "[old]"), row("6000", 4096)]
        right = [row("1000", 8192, access="r--p"), row("3000", 4096), row("5000", 4096, "[new]"), row("7000", 4096)]
        complete = addressed_changes(left, right, {}, {}, True)
        self.assertEqual([event["status"] for event in complete], ["changed", "changed", "replaced", "removed", "added"])
        self.assertEqual(complete[0]["changes"], ["grown", "permissions"])
        self.assertEqual(complete[1]["changes"], ["shrunk"])
        self.assertEqual(len(addressed_changes(left, right, {}, {}, False)), 3)

    def test_sparse_coverage_survives_content_reuse(self):
        identity = dict(session_id="session", status="incomplete",
                        process=dict(pid=3, name="org.test", start_ticks=7, inventory_complete=True))
        folder = self.root / "session"
        wide, narrow = folder / "wide.tftsnap", folder / "narrow.tftsnap"
        packed = self.root / "packed.bin"
        packed.write_bytes(b"abXY")
        old_ranges = [dict(offset=0, payload_offset=0, bytes=2), dict(offset=6, payload_offset=2, bytes=2)]
        new_ranges = [dict(offset=0, payload_offset=0, bytes=2), dict(offset=10, payload_offset=2, bytes=2)]
        region = dict(start="1000", size=12, end="100c", requested_bytes=12, captured_bytes=4,
                      permissions="rw-p", backing="anonymous", sharing="private", pathname="[owned]",
                      status="partial", reason="mapping_fault", payload_offset=0, eligible=True, attempted=True)
        maps = "1000-100c rw-p 00000000 00:00 0 [owned]"
        write_snapshot(wide, identity, packed, [dict(region, captured_ranges=old_ranges)], maps,
                       kind="root_app_process", store=self.store)
        report = write_snapshot(narrow, identity, packed, [dict(region, captured_ranges=new_ranges)], maps,
                                kind="root_app_process", store=self.store)
        self.assertEqual(report["storage"]["reused_chunks"], 1)
        self.assertEqual(diff_snapshots(wide, narrow, store=self.store)["totals"],
                         dict(compared_bytes=2, changed_bytes=0, unknown_bytes=10))
        opened = inspect_snapshot(narrow, store=self.store, view=(0x100a, 0))
        self.assertEqual(opened["view"]["hex"], "58 59")
        self.assertEqual(opened["missing_ranges"],
                         [dict(start="1002", end="100a", bytes=8, reason="mapping_fault")])

    def test_archive_inspector_diff_and_portable_export(self):
        session = self.root / "session"
        session.mkdir()
        one, two = session / "one.tftsnap", session / "two.tftsnap"
        manifest = dict(session_id="session", process=dict(pid=2, name="org.test", start_ticks=9,
                                                          inventory_complete=True), status="incomplete")
        region = dict(start="1000", end="1008", size=8, requested_bytes=8, captured_bytes=4,
                      permissions="rw-p", backing="anonymous", sharing="private",
                      pathname="[sample]", status="partial", reason="mapping_fault",
                      payload_offset=0, eligible=True, attempted=True)
        maps = "1000-1008 rw-p 00000000 00:00 0 [sample]\n"
        write_snapshot(one, dict(manifest, id="one"), b"abCD", [region], maps, kind="root_app_process")
        report = write_snapshot(two, dict(manifest, id="two"), b"abEF", [region], maps,
                                kind="root_app_process", store=self.store)
        self.assertEqual(report["storage"]["logical_bytes"], 4)
        info = inspect_snapshot(two, store=self.store, view=(0x1000, 2))
        self.assertTrue(info["verified"])
        self.assertEqual(info["view"]["hex"], "45 46")
        self.assertEqual(info["missing_ranges"][0]["bytes"], 4)
        self.assertEqual(diff_snapshots(one, two, store=self.store)["totals"],
                         dict(compared_bytes=4, changed_bytes=2, unknown_bytes=4))
        exported = session / "export.tftsnap"
        with exported.open("xb") as stream:
            export_snapshot(two, self.store, stream)
        self.assertTrue(inspect_snapshot(exported)["verified"])
