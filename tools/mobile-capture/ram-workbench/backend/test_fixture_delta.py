"""Offline synthetic archive tests; no Android or external process access."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from fixture_delta import BLOCK, META, MEMORY, DELTA, digest, load, pack, restore, publish


def fixture(path, payload, *, mapping_size=None, kind="owned_fixture", sequence=1):
    size = len(payload) if mapping_size is None else mapping_size
    metadata = dict(format="tft-ram-snapshot", format_version=2, kind=kind,
                    sequence=sequence, stats=dict(captured_bytes=len(payload), eligible_bytes=size))
    missing = [] if size == len(payload) else [dict(start=len(payload), end=size)]
    members = {"manifest.json": json.dumps(metadata).encode(), MEMORY: payload,
               "maps.txt": f"fixture-size {size}\n".encode(),
               "regions.json": json.dumps([dict(size=size, captured_bytes=len(payload))]).encode(),
               "missing_ranges.json": json.dumps(missing).encode(),
               "capture_stats.json": json.dumps(metadata["stats"]).encode()}
    members["integrity.json"] = json.dumps({name: digest(data) for name, data in members.items()}).encode()
    publish(path, members)


class FixtureDeltaTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.base = self.root / "base.tftsnap"
        self.current = self.root / "current.tftsnap"
        self.delta = self.root / "current.delta"
        self.restored = self.root / "restored.tftsnap"
        fixture(self.base, b"A" * BLOCK + b"B" * BLOCK)

    def round_trip(self, payload, *, mapping_size=None):
        fixture(self.current, payload, mapping_size=mapping_size, sequence=2)
        report = pack(self.base, self.current, self.delta)
        result = restore(self.base, self.delta, self.restored)
        self.assertEqual(result, dict(restored_bytes=len(payload), verified=True))
        self.assertEqual(load(self.current), load(self.restored))
        return report

    def test_growth_and_changed_block(self):
        result = self.round_trip(b"A" * BLOCK + b"C" * BLOCK + b"D" * BLOCK + b"end")
        self.assertEqual(result["stored_payload_bytes"], 2 * BLOCK + 3)
        self.assertEqual(result["reused_payload_bytes"], BLOCK)
        self.assertGreater(result["target_bytes"], result["baseline_bytes"])

    def test_shrink_inside_block(self):
        result = self.round_trip(b"A" * 31)
        self.assertEqual(result["stored_payload_bytes"], 0)
        self.assertEqual(result["target_bytes"], 31)

    def test_missing_bytes_not_restored_from_baseline(self):
        self.round_trip(b"A" * BLOCK, mapping_size=BLOCK * 3)
        result = load(self.restored)
        self.assertEqual(len(result[MEMORY]), BLOCK)
        self.assertTrue(json.loads(result["missing_ranges.json"]))

    def test_empty_payload(self):
        self.assertEqual(self.round_trip(b"")["target_bytes"], 0)

    def test_wrong_baseline_rejected(self):
        fixture(self.current, b"C" * BLOCK)
        pack(self.base, self.current, self.delta)
        wrong = self.root / "wrong.tftsnap"
        fixture(wrong, b"Z" * BLOCK)
        with self.assertRaises(ValueError):
            restore(wrong, self.delta, self.restored)
        self.assertFalse(self.restored.exists())

    def test_tampered_delta_rejected(self):
        fixture(self.current, b"C" * BLOCK)
        pack(self.base, self.current, self.delta)
        broken = self.root / "broken.delta"
        with ZipFile(self.delta) as source:
            members = {name: source.read(name) for name in source.namelist()}
        members["blocks/00000000.bin"] = b"X" * BLOCK
        publish(broken, members)
        with self.assertRaises(ValueError):
            restore(self.base, broken, self.restored)
        self.assertFalse(self.restored.exists())

    def test_reject_nonfixture_and_preserve_existing_output(self):
        fixture(self.current, b"C" * BLOCK, kind="process_full")
        with self.assertRaises(ValueError):
            pack(self.base, self.current, self.delta)
        self.current.unlink()
        fixture(self.current, b"C" * BLOCK)
        self.delta.write_bytes(b"keep")
        with self.assertRaises(FileExistsError):
            pack(self.base, self.current, self.delta)
        self.assertEqual(self.delta.read_bytes(), b"keep")
        self.assertEqual(list(self.root.glob(".fixture-delta-*")), [])

    def test_bad_block_inventory_rejected(self):
        fixture(self.current, b"C" * BLOCK)
        pack(self.base, self.current, self.delta)
        broken = self.root / "broken.delta"
        with ZipFile(self.delta) as source:
            members = {name: source.read(name) for name in source.namelist()}
        descriptor = json.loads(members[DELTA])
        descriptor["changed"] = [0, 0]
        members[DELTA] = json.dumps(descriptor).encode()
        publish(broken, members)
        with self.assertRaises(ValueError):
            restore(self.base, broken, self.restored)
        self.assertFalse(self.restored.exists())


if __name__ == "__main__":
    unittest.main()
