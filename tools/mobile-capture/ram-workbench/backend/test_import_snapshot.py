import hashlib
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest

from import_snapshot import import_session, read_evidence
from owned_archive import inspect_snapshot
from owned_diff import diff_snapshots


def elf(payload, *, address=0x7000001000, size=4096, stored=None):
    ident = b"\x7fELF\x02\x01\x01" + bytes(9)
    header = struct.pack("<16sHHIQQQIHHHHHH", ident, 4, 183, 1, 0, 64, 0, 0, 64, 56, 2, 0, 0, 0)
    note = struct.pack("<IIQQQQQQ", 4, 0, 176, 0, 0, 0, 0, 4)
    load = struct.pack("<IIQQQQQQ", 1, 6, 176, address, 0, len(payload) if stored is None else stored, size, 4096)
    return header + note + load + payload


def pmdump(payload):
    magic = b"PMDUMP_FILE_WITH_HEADER"
    entry = struct.pack("<III5sI13sI1024s", 0x9000, 0xa000, 4096, b"rw-p", 0, b"00:00", 0, b"[heap]")
    return magic + struct.pack("<II", 1, 2 * len(magic) + 8 + len(entry)) + entry + magic + payload


class ImportSnapshotTests(unittest.TestCase):
    def test_pmdump_truncated_tail_keeps_only_available_bytes(self):
        with TemporaryDirectory() as scratch:
            root = Path(scratch)
            source = root / "memory.bin"
            raw = pmdump(b"\x00\xde\xad")
            source.write_bytes(raw)
            session = import_session(root / "output", [source])
            report, = session["snapshots"]
            archive = root / "output" / "v2" / session["id"] / f"{report['id']}.tftsnap"
            result = inspect_snapshot(archive, view=(0x9000, 1))
            self.assertEqual(session["state"], "PARTIAL")
            self.assertTrue(result["verified"])
            self.assertEqual(report["source"]["sha256"], hashlib.sha256(raw).hexdigest())
            self.assertFalse(report["process"]["inventory_complete"])
            self.assertEqual(result["view"]["hex"], "de ad")
            self.assertEqual(result["missing_ranges"], [
                {"start": "9003", "end": "a000", "bytes": 4093, "reason": "truncated_input"},
            ])

    def test_arm64_elf_partial_segments_diff_without_filling_holes(self):
        with TemporaryDirectory() as scratch:
            root = Path(scratch)
            before, after = root / "before.core", root / "after.core"
            before.write_bytes(elf(b"abc"))
            after.write_bytes(elf(b"ax"))
            session = import_session(root, [before, after])
            first, second = session["snapshots"]
            directory = root / "v2" / session["id"]
            first_path = directory / f"{first['id']}.tftsnap"
            second_path = directory / f"{second['id']}.tftsnap"
            inspected = inspect_snapshot(first_path, view=(0x7000001000, 0))
            self.assertEqual(inspected["missing_ranges"][0]["reason"], "omitted_by_source")
            self.assertEqual(first["stats"]["captured_bytes"], 3)
            self.assertIsNone(first["stats"]["total_mapped_byte_coverage"])
            self.assertEqual(inspected["view"]["hex"], "61 62 63")
            diff = diff_snapshots(first_path, second_path)
            self.assertEqual(diff["totals"], {"compared_bytes": 2, "changed_bytes": 1, "unknown_bytes": 4094})
            self.assertEqual(diff["buffers"][0]["changed_ranges"], [{"offset": 1, "bytes": 1}])

    def test_rejects_non_core_and_bad_segment_without_publishing_session(self):
        with TemporaryDirectory() as scratch:
            root = Path(scratch)
            before, after = root / "before.core", root / "after.core"
            before.write_bytes(elf(b"abc"))
            after.write_bytes(elf(b"abc", size=2))
            with self.assertRaisesRegex(ValueError, "Invalid ELF core load segment"):
                import_session(root, [before, after])
            self.assertEqual(list((root / "v2").iterdir()), [])
            malformed = bytearray(elf(b"abc"))
            malformed[16] = 2
            after.write_bytes(malformed)
            with self.assertRaisesRegex(ValueError, "Expected"):
                read_evidence(after)

    def test_rejects_pmdump_when_magic_footer_is_invalid(self):
        with TemporaryDirectory() as scratch:
            path = Path(scratch) / "bad.bin"
            raw = pmdump(b"xyz")
            path.write_bytes(raw[:-4] + b"Xxyz")
            with self.assertRaisesRegex(ValueError, "region table"):
                read_evidence(path)


if __name__ == "__main__":
    unittest.main()
