"""Exercise the synthetic session store using actual V2 archive writers."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from fixture_session import snapshot_path, write_fixture_snapshot
from owned_archive import export_snapshot, inspect_snapshot

BLOCK = 4096
BASE = "a" * 32
NEXT = "b" * 32
LAST = "c" * 32


class FixtureSessionTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)

    def save(self, name, payload, *, baseline=None, budget=None, requested=None):
        size = len(payload) if requested is None else requested
        regions = [dict(start="1000", end=format(4096 + size, "x"), size=size,
                        permissions="rw-p", backing="anonymous", sharing="private",
                        eligible=True, requested_bytes=size, captured_bytes=len(payload),
                        status="captured" if size == len(payload) else "partial",
                        reason=None if size == len(payload) else "timeout", payload_offset=0)]
        maps = f"1000-{4096 + size:x} rw-p 00000000 00:00 0"
        return write_fixture_snapshot(self.folder, name, {"id": name}, payload, regions, maps,
                                      baseline_id=baseline, max_archive_bytes=budget)

    def check_payload(self, name, expected):
        with snapshot_path(self.folder, name) as path:
            self.assertTrue(inspect_snapshot(path)["verified"])
            with ZipFile(path) as archive:
                self.assertEqual(archive.read("memory.bin"), expected)
            self.assertEqual(path.name, f"{name}.tftsnap")
            return path

    def test_growth_and_exact_restore(self):
        original = b"A" * BLOCK * 3
        self.assertEqual(self.save(BASE, original)["storage_mode"], "full")
        new = original + b"B" * BLOCK
        row = self.save(NEXT, new, baseline=BASE)
        self.assertEqual(row["storage_mode"], "delta")
        self.assertLess(row["archive_bytes"], row["full_archive_bytes"])
        restored = self.check_payload(NEXT, new)
        self.assertFalse(restored.exists())
        self.check_payload(BASE, original)

    def test_lab_reads_and_exports_legacy_delta(self):
        self.save(BASE, b"A" * BLOCK * 3)
        result = self.save(NEXT, b"A" * BLOCK * 3 + b"B" * BLOCK, baseline=BASE)
        self.assertEqual(result["storage_mode"], "delta")
        path = self.folder / f"{NEXT}.tftsnap"
        self.assertFalse(path.exists())
        self.assertTrue(inspect_snapshot(path)["verified"])
        portable = self.folder / "portable.zip"
        with portable.open("wb") as output:
            export_snapshot(path, None, output)
        self.assertTrue(inspect_snapshot(portable)["verified"])
        with ZipFile(portable) as archive:
            self.assertEqual(archive.read("memory.bin"), b"A" * BLOCK * 3 + b"B" * BLOCK)

    def test_shrink_keeps_missing_ranges(self):
        self.save(BASE, b"A" * BLOCK * 3)
        self.save(NEXT, b"A" * BLOCK, baseline=BASE, requested=BLOCK * 4)
        with snapshot_path(self.folder, NEXT) as path:
            result = inspect_snapshot(path)
            self.assertEqual(result["manifest"]["stats"]["captured_bytes"], BLOCK)
            self.assertEqual(result["missing_ranges"][0]["bytes"], BLOCK * 3)

    def test_full_fallback_when_every_block_changes(self):
        self.save(BASE, b"A" * BLOCK * 3)
        row = self.save(NEXT, b"B" * BLOCK * 3, baseline=BASE)
        self.assertEqual(row["storage_mode"], "full")
        self.check_payload(NEXT, b"B" * BLOCK * 3)

    def test_delta_fits_when_full_does_not(self):
        self.save(BASE, b"A" * BLOCK * 8)
        first = self.save(NEXT, b"A" * BLOCK * 8, baseline=BASE)
        row = self.save(LAST, b"A" * BLOCK * 8, baseline=BASE,
                        budget=first["archive_bytes"] + 128)
        self.assertEqual(row["storage_mode"], "delta")
        self.check_payload(LAST, b"A" * BLOCK * 8)

    def test_budget_rejection_preserves_existing_snapshots(self):
        self.save(BASE, b"A" * BLOCK * 3)
        with self.assertRaises(OSError):
            self.save(NEXT, b"B" * BLOCK * 3, baseline=BASE, budget=1)
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()), [f"{BASE}.tftsnap"])
        self.check_payload(BASE, b"A" * BLOCK * 3)

    def test_missing_baseline_and_duplicate_output(self):
        self.save(BASE, b"A" * BLOCK * 3)
        self.save(NEXT, b"A" * BLOCK * 3, baseline=BASE)
        with self.assertRaises(FileExistsError):
            self.save(NEXT, b"Z" * BLOCK)
        (self.folder / f"{BASE}.tftsnap").unlink()
        with self.assertRaises(ValueError):
            with snapshot_path(self.folder, NEXT):
                self.fail("Missing baseline should prevent restore")
        with snapshot_path(self.folder, LAST) as path:
            self.assertIsNone(path)


if __name__ == "__main__":
    unittest.main()
