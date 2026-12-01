"""Validate the dynamic fixture transcript and its stored snapshots."""

import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from owned_archive import export_snapshot, inspect_snapshot, write_snapshot
from snapshot_store import SnapshotStore


def decode(output):
    lines = iter(output.decode("ascii").splitlines())
    previous = [None] * 6
    expected = [("wxxwxx", "A--D--"), ("wwxrwx", "AB-DE-"), ("w-xx-x", "A-----")]
    frames = []
    for index, (layout, pattern) in enumerate(expected, 1):
        stage, size, flags = next(lines).split()
        page = int(size)
        if int(stage) != index or not 0 < page <= 65536 or flags != layout:
            raise ValueError("Unexpected dynamic fixture mapping layout.")
        captured = []
        for offset, byte in enumerate(pattern):
            frame = next(lines)
            data = previous[offset] if frame == "=" else None if frame == "-" else bytes.fromhex(frame)
            reference = None if byte == "-" else byte.encode() * page
            if data != reference or (frame == "=" and data is None):
                raise ValueError("Dynamic fixture memory disagrees with the reference.")
            captured.append(data)
        previous = captured
        frames.append((page, layout, captured))
    if next(lines, None) is not None:
        raise ValueError("Unexpected trailing fixture bytes.")
    return frames


@unittest.skipUnless(os.environ.get("RAMLAB_DYNAMIC_FIXTURE"), "native dynamic fixture executable unavailable")
class DynamicFixtureTests(unittest.TestCase):
    def test_grow_shrink_and_restore_real_fixture_pages(self):
        executable = os.environ["RAMLAB_DYNAMIC_FIXTURE"]
        full = subprocess.check_output([executable], timeout=10)
        incremental = subprocess.check_output([executable, "--delta"], timeout=10)
        self.assertLess(len(incremental), len(full))
        frames = decode(full)
        self.assertEqual(frames, decode(incremental))
        verify_history(self, frames)


def verify_history(test, frames):
    with TemporaryDirectory() as folder:
        root = Path(folder)
        store = SnapshotStore(root / "store")
        for sequence, (page, layout, captured) in enumerate(frames, 1):
            regions, maps, payload = [], [], bytearray()
            for offset, (mode, data) in enumerate(zip(layout, captured)):
                if mode == "-":
                    continue
                start = (offset + 1) * page
                access = {"w": "rw-p", "r": "r--p", "x": "---p"}[mode]
                regions.append(dict(start=f"{start:x}", end=f"{start+page:x}", size=page, permissions=access,
                                    backing="anonymous", sharing="private", pathname="[lab-arena]", eligible=True,
                                    status="captured" if data else "mapping_fault",
                                    reason=None if data else "mapping_fault", requested_bytes=page,
                                    captured_bytes=len(data) if data else 0, payload_offset=len(payload) if data else None))
                payload.extend(data or b"")
                maps.append(f"{start:x}-{start+page:x} {access} 00000000 00:00 0 [lab-arena]")
            path = root / "session" / f"{sequence}.tftsnap"
            report = write_snapshot(path, dict(sequence=sequence, status="incomplete"),
                                    bytes(payload), regions, "\n".join(maps), store=store)
            test.assertEqual(report["storage"]["logical_bytes"], page * (2, 4, 1)[sequence - 1])
            info = inspect_snapshot(path, store=store)
            test.assertTrue(info["verified"])
            test.assertEqual(sum(row["bytes"] for row in info["missing_ranges"]), page * layout.count("x"))
            exported = root / "portable.tftsnap"
            with exported.open("wb") as output:
                export_snapshot(path, store, output)
            with ZipFile(exported) as archive:
                test.assertEqual(archive.read("memory.bin"), payload)
