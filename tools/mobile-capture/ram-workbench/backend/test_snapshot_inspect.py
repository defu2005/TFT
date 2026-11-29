"""Synthetic, host-only .tftsnap tests. No real memory, ADB or external packages."""
from contextlib import redirect_stdout
import copy
import hashlib
import io
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
import warnings
import zipfile

import snapshot_inspect as inspect


HIGH_ADDRESS = 0x20000000000003


def fixture(specifications=None):
    """Build a manifest and packed payload from small synthetic virtual ranges."""
    specifications = specifications or [{"start": HIGH_ADDRESS, "blocks": [(4, b"ABCD", None), (4, b"EFGH", None)]}]
    regions, segments, packed = [], [], bytearray()
    for index, specification in enumerate(specifications, 1):
        start = specification["start"]
        readable = specification.get("readable", True)
        blocks = specification.get("blocks", [])
        size = sum(length for length, _, _ in blocks) if readable else specification["size"]
        captured = sum(len(data) for _, data, _ in blocks) if readable else 0
        reason = next((reason for _, _, reason in blocks if reason), None) if readable else "NOT_READABLE"
        region = {"index": index, "start": hex(start), "end": hex(start + size), "bytes": size,
                  "permissions": "rw-p" if readable else "---p", "pathname": "[anon:synthetic]", "file_offset": "0x0",
                  "device": "00:00", "inode": "0", "mapping_id": hashlib.sha256(str(index).encode()).hexdigest(),
                  "readable": readable, "requested_bytes": size if readable else 0, "captured_bytes": captured,
                  "missing_bytes": size - captured if readable else 0, "mapping_verified": True, "error": reason,
                  "status": "excluded" if not readable else "complete" if captured == size else "partial" if captured else "failed"}
        regions.append(region)
        for length, data, error in blocks:
            segments.append({"mapping_index": index, "address": hex(start), "requested_bytes": length,
                             "bytes": len(data), "file_offset": len(packed), "error": error, "errno": 0})
            start += length
            packed.extend(data)
    requested = sum(region["requested_bytes"] for region in regions)
    manifest = {"format": "tft-ram-snapshot", "format_version": 1, "kind": "process_full", "memory_file": "memory.bin",
                "scope": "all_readable_mappings_at_start", "process": {"pid": 42, "name": "synthetic", "start_time_ticks": "9007199254740999"},
                "non_atomic": True, "requested_bytes": requested, "bytes": len(packed), "missing_bytes": requested - len(packed),
                "excluded_bytes": sum(region["bytes"] for region in regions if not region["readable"]),
                "status": "complete" if len(packed) == requested else "partial" if packed else "failed",
                "identity_verified": True, "mapping_verified": True, "verified_file": True, "error": None,
                "memory_sha256": hashlib.sha256(packed).hexdigest(), "regions": regions, "segments": segments, "chunks": []}
    return manifest, bytes(packed)


def write_archive(path, manifest, memory, *, raw_manifest=None, compression=zipfile.ZIP_STORED, extras=()):
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_STORED, allowZip64=True) as archive:
        if compression == zipfile.ZIP_STORED:
            with archive.open("memory.bin", "w", force_zip64=True) as stream:
                stream.write(memory)
        else:
            archive.writestr("memory.bin", memory, compress_type=compression)
        archive.writestr("maps-before.txt", "synthetic maps; no device data\n")
        archive.writestr("maps-after.txt", "synthetic maps; no device data\n")
        archive.writestr("manifest.json", raw_manifest if raw_manifest is not None else json.dumps(manifest))
        for name, data in extras:
            archive.writestr(name, data)


class InspectorTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="tft-offline-inspector-")
        self.path = Path(self.directory.name) / "synthetic.tftsnap"

    def tearDown(self):
        self.directory.cleanup()

    def archive(self, specifications=None, **options):
        manifest, memory = fixture(specifications)
        write_archive(self.path, manifest, memory, **options)
        return inspect.SnapshotArchive(self.path)

    def assert_invalid(self, manifest, memory, message=None, **options):
        write_archive(self.path, manifest, memory, **options)
        with self.assertRaises(inspect.InspectError) as caught:
            inspect.SnapshotArchive(self.path)
        self.assertEqual(caught.exception.code, "INVALID_ARCHIVE")
        if message:
            self.assertIn(message, str(caught.exception))

    def test_summary_distinguishes_capture_flags_and_offline_integrity(self):
        with self.archive() as archive:
            result = archive.summary()
            self.assertTrue(result["ok"])
            self.assertEqual(result["bytes"], 8)
            self.assertEqual(result["regions"], 1)
            self.assertEqual(result["segments"], 2)
            self.assertEqual(result["contiguous_memory_runs"], 1)
            self.assertIsNone(result["memory_sha256_verified"])
            verified = archive.summary(verify=True)
            self.assertTrue(verified["memory_sha256_verified"])
            self.assertTrue(verified["memory_crc32_verified"])
            self.assertEqual(verified["process"]["start_time_ticks"], "9007199254740999")

    def test_zip64_end_record_without_saturated_ordinary_fields(self):
        # Force genuine ZIP64 end records in a tiny fixture instead of storing GB.
        with patch.object(zipfile, "ZIP64_LIMIT", 1):
            with self.archive() as archive:
                self.assertTrue(archive.summary(verify=True)["ok"])
        self.assertIn(b"PK\x06\x06", self.path.read_bytes())

    def test_address_read_preserves_all_64_bits_and_joins_adjacent_segments(self):
        with self.archive() as archive:
            result = archive.read(HIGH_ADDRESS + 2, 4)
            self.assertEqual(result["address"], hex(HIGH_ADDRESS + 2))
            self.assertEqual(result["data_hex"], b"CDEF".hex())
            self.assertEqual(result["bytes"], 4)
            self.assertIsNone(result["memory_sha256_verified"])

    def test_find_joins_truly_adjacent_mappings_and_stream_boundaries(self):
        specifications = [{"start": HIGH_ADDRESS, "blocks": [(3, b"ABC", None)]},
                          {"start": HIGH_ADDRESS + 3, "blocks": [(5, b"DEFGH", None)]}]
        with patch.object(inspect, "STREAM_BYTES", 2), self.archive(specifications) as archive:
            result = archive.find(b"BCDEFG")
            self.assertEqual(result["hits"], [{"address": hex(HIGH_ADDRESS + 1), "file_offset": 1}])
            self.assertTrue(result["search_complete"])
            self.assertEqual(result["scanned_bytes"], 8)

    def test_find_does_not_bridge_partial_segment_holes(self):
        specifications = [{"start": HIGH_ADDRESS, "blocks": [(4, b"AB", "EFAULT"), (2, b"CD", None)]}]
        with self.archive(specifications) as archive:
            self.assertEqual(archive.find(b"BC")["hits"], [])
            self.assertEqual(archive.find(b"CD")["hits"], [{"address": hex(HIGH_ADDRESS + 4), "file_offset": 2}])
            result = archive.read(HIGH_ADDRESS + 1, 4)
            self.assertFalse(result["ok"])
            self.assertEqual(result["error"]["code"], "MISSING_MEMORY")
            self.assertEqual(result["available_bytes"], 2)
            self.assertEqual(result["missing_bytes"], 2)
            self.assertEqual(result["missing"], [{"address": hex(HIGH_ADDRESS + 2), "end": hex(HIGH_ADDRESS + 4), "bytes": 2, "reason": "EFAULT"}])
            self.assertNotIn("data_hex", result)

    def test_find_does_not_bridge_unmapped_or_excluded_ranges(self):
        for middle in ([], [{"start": HIGH_ADDRESS + 2, "readable": False, "size": 2}]):
            with self.subTest(excluded=bool(middle)):
                specs = [{"start": HIGH_ADDRESS, "blocks": [(2, b"AB", None)]}, *middle,
                         {"start": HIGH_ADDRESS + 4, "blocks": [(2, b"CD", None)]}]
                with self.archive(specs) as archive:
                    self.assertEqual(archive.find(b"BC")["hits"], [])
                    result = archive.read(HIGH_ADDRESS, 6)
                    self.assertEqual(result["missing"][0]["reason"], "EXCLUDED_MAPPING" if middle else "UNMAPPED_ADDRESS")
                    self.assertEqual(result["missing"][0]["address"], hex(HIGH_ADDRESS + 2))

    def test_find_reports_overlapping_hits_once_and_obeys_limit(self):
        specs = [{"start": HIGH_ADDRESS, "blocks": [(7, b"AAAAAAA", None)]}]
        with patch.object(inspect, "STREAM_BYTES", 2), self.archive(specs) as archive:
            self.assertEqual([hit["address"] for hit in archive.find(b"AAA")["hits"]],
                             [hex(HIGH_ADDRESS + offset) for offset in range(5)])
            result = archive.find(b"A", limit=2)
            self.assertEqual(result["hit_count"], 2)
            self.assertTrue(result["stopped_at_limit"])
            self.assertFalse(result["search_complete"])

    def test_large_pattern_spanning_multiple_blocks_is_found(self):
        data = b"a" + b"0123456789" * 8 + b"z"
        specs = [{"start": HIGH_ADDRESS, "blocks": [(len(data), data, None)]}]
        with patch.object(inspect, "STREAM_BYTES", 3), self.archive(specs) as archive:
            self.assertEqual(archive.find(data[1:-1])["hits"], [{"address": hex(HIGH_ADDRESS + 1), "file_offset": 1}])

    def test_bounded_streaming_for_find_verify_and_address_read(self):
        with self.archive() as archive:
            original = archive._stream
            sizes = []

            class BoundedReader:
                def seek(self, *args):
                    return original.seek(*args)

                def read(self, length=-1):
                    self_length = length
                    sizes.append(self_length)
                    if not 0 < length <= 3:
                        raise AssertionError(f"Unbounded read: {length}")
                    return original.read(length)

                def close(self):
                    return original.close()

            archive._stream = BoundedReader()
            with patch.object(inspect, "STREAM_BYTES", 3):
                self.assertTrue(archive.summary(verify=True)["ok"])
                self.assertEqual(archive.find(b"CDEF")["hit_count"], 1)
                self.assertEqual(archive.read(HIGH_ADDRESS + 1, 5)["data_hex"], b"BCDEF".hex())
            self.assertTrue(sizes)

    def test_read_missing_list_is_bounded_without_losing_totals(self):
        blocks = [(1, b"", "EFAULT") if index % 2 else (1, b"X", None) for index in range(10)]
        with patch.object(inspect, "MAX_MISSING_RANGES", 2), self.archive([{"start": HIGH_ADDRESS, "blocks": blocks}]) as archive:
            result = archive.read(HIGH_ADDRESS, 10)
            self.assertEqual(len(result["missing"]), 2)
            self.assertEqual(result["missing_range_count"], 5)
            self.assertEqual(result["missing_bytes"], 5)
            self.assertTrue(result["missing_truncated"])

    def test_read_outside_all_regions_reports_source_addresses(self):
        with self.archive() as archive:
            for start in (0, HIGH_ADDRESS + 100, inspect.MAX_ADDRESS):
                result = archive.read(start, 1)
                self.assertEqual(result["missing"][0]["address"], hex(start))
                self.assertEqual(result["missing"][0]["reason"], "UNMAPPED_ADDRESS")

    def test_small_virtual_windows_match_an_independent_sparse_byte_map(self):
        specs = [{"start": 0x1002, "blocks": [(4, b"AB", "EFAULT"), (2, b"CD", None)]},
                 {"start": 0x1008, "blocks": [(2, b"EF", None)]},
                 {"start": 0x100a, "readable": False, "size": 2},
                 {"start": 0x100e, "blocks": [(2, b"GH", None)]}]
        available = {0x1002: 65, 0x1003: 66, 0x1006: 67, 0x1007: 68,
                     0x1008: 69, 0x1009: 70, 0x100e: 71, 0x100f: 72}
        with self.archive(specs) as archive:
            for start in range(0x1000, 0x1011):
                for length in range(1, 8):
                    result = archive.read(start, length)
                    present = [value for position, value in sorted(available.items()) if start <= position < start + length]
                    if len(present) == length:
                        self.assertTrue(result["ok"])
                        self.assertEqual(result["data_hex"], bytes(present).hex())
                    else:
                        self.assertFalse(result["ok"])
                        self.assertEqual(result["missing_bytes"], length - len(present))
                        self.assertEqual(sum(part["bytes"] for part in result["missing"]), length - len(present))

    def test_all_holes_and_zero_memory_are_valid_partial_capture_metadata(self):
        specs = [{"start": HIGH_ADDRESS, "blocks": [(8, b"", "EPERM")]}]
        with self.archive(specs) as archive:
            self.assertEqual(archive.summary()["capture_status"], "failed")
            self.assertTrue(archive.summary(verify=True)["ok"])
            self.assertEqual(archive.find(b"A")["hit_count"], 0)
            self.assertEqual(archive.read(HIGH_ADDRESS, 8)["missing_bytes"], 8)

    def test_incomplete_capture_flags_do_not_hide_earlier_good_bytes(self):
        for status in ("partial", "failed", "cancelled"):
            with self.subTest(status=status):
                manifest, memory = fixture()
                manifest.update(status=status, verified_file=False, mapping_verified=False, identity_verified=False, error="PROCESS_CHANGED")
                write_archive(self.path, manifest, memory)
                with inspect.SnapshotArchive(self.path) as archive:
                    self.assertTrue(archive.summary(verify=True)["memory_sha256_verified"])
                    self.assertFalse(archive.summary()["capture_transfer_verified"])
                    self.assertEqual(archive.read(HIGH_ADDRESS, 8)["data_hex"], memory.hex())

    def test_declared_sha_mismatch_and_mutated_memory_are_detected(self):
        manifest, memory = fixture()
        manifest["memory_sha256"] = "0" * 64
        write_archive(self.path, manifest, memory)
        with inspect.SnapshotArchive(self.path) as archive:
            result = archive.summary(verify=True)
            self.assertFalse(result["ok"])
            self.assertFalse(result["memory_sha256_verified"])
            self.assertTrue(result["memory_crc32_verified"])
        manifest, memory = fixture()
        write_archive(self.path, manifest, memory)
        with inspect.SnapshotArchive(self.path) as archive:
            offset = archive._memory_offset
        with self.path.open("r+b") as stream:
            stream.seek(offset)
            stream.write(b"!")
        with inspect.SnapshotArchive(self.path) as archive:
            result = archive.summary(verify=True)
            self.assertFalse(result["memory_sha256_verified"])
            self.assertFalse(result["memory_crc32_verified"])

    def test_invalid_segment_ranges_offsets_and_totals_are_rejected(self):
        mutations = [lambda report: report["segments"][1].update(file_offset=0),
                     lambda report: report["segments"][1].update(address=hex(HIGH_ADDRESS + 3)),
                     lambda report: report["segments"][1].update(address=hex(HIGH_ADDRESS + 5)),
                     lambda report: report["segments"][0].update(bytes=5),
                     lambda report: report["segments"][0].update(requested_bytes=True),
                     lambda report: report["segments"][0].update(mapping_index=999),
                     lambda report: report["segments"].pop(),
                     lambda report: report["regions"][0].update(captured_bytes=7),
                     lambda report: report.update(bytes=7),
                     lambda report: report.update(excluded_bytes=1)]
        for mutation in mutations:
            manifest, memory = fixture()
            mutation(manifest)
            with self.subTest(mutation=mutation):
                self.assert_invalid(manifest, memory)

    def test_invalid_manifest_types_status_identity_and_hole_reasons_are_rejected(self):
        mutations = [lambda report: report.update(format_version=True),
                     lambda report: report.update(memory_file="../../memory.bin"),
                     lambda report: report.update(non_atomic=False),
                     lambda report: report.update(identity_verified="true"),
                     lambda report: report.update(memory_sha256="invalid"),
                     lambda report: report["process"].update(start_time_ticks=9007199254740999),
                     lambda report: report["regions"][0].update(end="0x10000000000000000"),
                     lambda report: report["regions"][0].update(readable=False),
                     lambda report: report["regions"][0].update(inode="-1")]
        for mutation in mutations:
            manifest, memory = fixture()
            mutation(manifest)
            self.assert_invalid(manifest, memory)
        manifest, memory = fixture([{"start": HIGH_ADDRESS, "blocks": [(4, b"A", "EFAULT")]}])
        manifest["segments"][0]["error"] = None
        self.assert_invalid(manifest, memory, "explicit reason")
        manifest, memory = fixture()
        manifest["mapping_verified"] = False
        self.assert_invalid(manifest, memory, "complete capture")

    def test_duplicate_regions_and_cross_mapping_segments_are_rejected(self):
        manifest, memory = fixture([{"start": HIGH_ADDRESS, "blocks": [(2, b"AB", None)]},
                                    {"start": HIGH_ADDRESS + 2, "blocks": [(2, b"CD", None)]}])
        wrong = copy.deepcopy(manifest)
        wrong["regions"][1]["index"] = 1
        self.assert_invalid(wrong, memory, "Duplicate mapping")
        wrong = copy.deepcopy(manifest)
        wrong["segments"][0]["requested_bytes"] = 3
        self.assert_invalid(wrong, memory)

    def test_duplicate_traversal_symlink_and_compressed_members_are_rejected(self):
        manifest, memory = fixture()
        for name in ("../escaped.bin", "/absolute.bin", "folder\\memory.bin", "memory.bin"):
            with self.subTest(name=name), warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                self.assert_invalid(manifest, memory, extras=[(name, b"X")])
        self.assertFalse((self.path.parent.parent / "escaped.bin").exists())
        self.assert_invalid(manifest, memory, "ZIP_STORED", compression=zipfile.ZIP_DEFLATED)
        write_archive(self.path, manifest, memory)
        content = bytearray(self.path.read_bytes())
        central = content.index(b"PK\x01\x02")
        struct.pack_into("<L", content, central + 38, (0o120777 << 16))
        self.path.write_bytes(content)
        with self.assertRaises(inspect.InspectError):
            inspect.SnapshotArchive(self.path)

    def test_oversized_and_invalid_json_metadata_are_rejected(self):
        manifest, memory = fixture()
        with patch.object(inspect, "MAX_MANIFEST_BYTES", 16):
            self.assert_invalid(manifest, memory, "Manifest exceeds")
        for raw in (b"{", b'{"format":1,"format":2}', b'{"x":NaN}', b"[0]", b"\xff"):
            with self.subTest(raw=raw):
                self.assert_invalid(manifest, memory, raw_manifest=raw)
        with patch.object(inspect, "MAX_RECORDS", 1):
            self.assert_invalid(manifest, memory, "segments")

    def test_json_object_and_nesting_bombs_are_rejected_before_decoding(self):
        manifest, memory = fixture()
        raw = b'{"extra":' + b'[' * 65 + b'0' + b']' * 65 + b'}'
        with patch.object(inspect.json, "loads", side_effect=AssertionError("Unsafe JSON decoded")):
            self.assert_invalid(manifest, memory, "nesting", raw_manifest=raw)
        raw = b'{"extra":[' + b'{},' * 100 + b'{}]}'
        with patch.object(inspect, "MAX_JSON_CONTAINERS", 20), patch.object(
                inspect.json, "loads", side_effect=AssertionError("Unsafe JSON decoded")):
            self.assert_invalid(manifest, memory, "container", raw_manifest=raw)

    def test_directory_allocation_limits_and_truncation_are_checked_before_zipfile(self):
        manifest, memory = fixture()
        write_archive(self.path, manifest, memory)
        original = self.path.read_bytes()
        for offset, value in ((10, inspect.MAX_ENTRIES + 1), (12, inspect.MAX_DIRECTORY_BYTES + 1)):
            content = bytearray(original)
            end = content.rfind(b"PK\x05\x06")
            if offset == 10:
                struct.pack_into("<HH", content, end + 8, value, value)
            else:
                struct.pack_into("<L", content, end + offset, value)
            self.path.write_bytes(content)
            with patch.object(inspect.zipfile, "ZipFile", side_effect=AssertionError("Unbounded directory parsed")):
                with self.assertRaises(inspect.InspectError):
                    inspect.SnapshotArchive(self.path)
        self.path.write_bytes(original[:-12])
        with self.assertRaises(inspect.InspectError):
            inspect.SnapshotArchive(self.path)

    def test_find_and_read_api_limits_are_enforced(self):
        with self.archive() as archive:
            for pattern, limit in ((b"", 1), (b"X" * (inspect.MAX_PATTERN_BYTES + 1), 1), (b"A", 0), (b"A", inspect.MAX_HITS + 1)):
                with self.assertRaises(inspect.InspectError):
                    archive.find(pattern, limit)
            for start, length in ((-1, 1), (0, 0), (0, inspect.MAX_READ_BYTES + 1), (inspect.MAX_ADDRESS, 2), (True, 1)):
                with self.assertRaises(inspect.InspectError):
                    archive.read(start, length)

    def cli(self, *arguments):
        output = io.StringIO()
        with redirect_stdout(output):
            status = inspect.main([str(self.path), *arguments])
        return status, json.loads(output.getvalue())

    def test_cli_commands_produce_machine_readable_json_and_exit_status(self):
        manifest, memory = fixture()
        write_archive(self.path, manifest, memory)
        status, result = self.cli("summary", "--verify")
        self.assertEqual(status, 0)
        self.assertTrue(result["memory_sha256_verified"])
        for arguments in (("find", "--text", "CDE"), ("find", "--hex", "43 44 45", "--limit", "20")):
            status, result = self.cli(*arguments)
            self.assertEqual(status, 0)
            self.assertEqual(result["hits"][0]["address"], hex(HIGH_ADDRESS + 2))
        status, result = self.cli("read", "--address", hex(HIGH_ADDRESS + 2), "--length", "4")
        self.assertEqual(status, 0)
        self.assertEqual(result["data_hex"], b"CDEF".hex())
        status, result = self.cli("read", "--address", "0x0", "--length", "4")
        self.assertEqual(status, 1)
        self.assertEqual(result["error"]["code"], "MISSING_MEMORY")

    def test_cli_errors_are_json_and_arguments_fail_before_archive_access(self):
        for arguments in (("find", "--hex", "zz"), ("find", "--text", ""), ("find", "--text", "A", "--limit", "1001"),
                          ("find", "--hex", "A"), ("find", "--hex", "41", "--text", "A"),
                          ("read", "--address", "0xno", "--length", "4"),
                          ("read", "--address", "0xffffffffffffffff", "--length", "2"),
                          ("read", "--address", "0x0", "--length", "lots"), ("unknown",)):
            with self.subTest(arguments=arguments):
                status, result = self.cli(*arguments)
                self.assertEqual(status, 2)
                self.assertEqual(result["error"]["code"], "INVALID_ARGUMENT")
        status, result = self.cli("summary")
        self.assertEqual(status, 1)
        self.assertEqual(result["error"]["code"], "READ_ERROR")


if __name__ == "__main__":
    unittest.main()
