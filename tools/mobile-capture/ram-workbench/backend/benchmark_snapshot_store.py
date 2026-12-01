"""Benchmark the store with independently regenerated, growing synthetic payloads."""

import argparse
import json
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from time import perf_counter, process_time

from snapshot_store import CHUNK_BYTES, SnapshotStore


class Pattern:
    def __init__(self, size, generation, pool):
        self.size = size
        self.generation = generation
        self.pool = pool
        self.offset = 0

    def read(self, count):
        if self.offset == self.size:
            return b""
        if count != CHUNK_BYTES:
            raise ValueError("Benchmark source expects 1 MiB reads.")
        ordinal = self.offset // CHUNK_BYTES
        self.offset += count
        index = 60 + self.generation if ordinal == 35 else ordinal % 60
        return self.pool[index]


class ByteVerifier:
    def __init__(self, reference):
        self.reference = reference

    def write(self, block):
        if self.reference.read(len(block)) != block:
            raise ValueError("Restored payload disagrees with the reference.")
        return len(block)


def peak_working_set():
    try:
        import resource
    except ImportError:
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("length", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
                (name, ctypes.c_size_t) for name in ("peak_working_set", "working_set", "peak_paged", "paged",
                                                    "peak_nonpaged", "nonpaged", "pagefile", "peak_pagefile")]

        stats = Counters()
        stats.length = ctypes.sizeof(stats)
        kernel = ctypes.windll.kernel32
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        handle = wintypes.HANDLE(kernel.GetCurrentProcess())
        if not ctypes.windll.psapi.GetProcessMemoryInfo(handle, ctypes.byref(stats), stats.length):
            raise OSError("Could not measure process working set.")
        return stats.peak_working_set

    import sys
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak if sys.platform == "darwin" else peak * 1024


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True, help="Private scratch parent outside Git.")
    args = parser.parse_args()
    repository = Path(__file__).resolve().parents[4]
    if args.directory.resolve().is_relative_to(repository):
        parser.error("Use a scratch directory outside Git.")

    rng = Random(42)
    pool = [rng.randbytes(CHUNK_BYTES // 2) * 2 for _ in range(64)]
    with TemporaryDirectory(dir=args.directory) as directory:
        store = SnapshotStore(Path(directory) / "store")
        for generation, gib in enumerate((1, 4, 8, 16)):
            size = gib * 1024**3
            wall, cpu = perf_counter(), process_time()
            result = store.save(str(gib), Pattern(size, generation, pool), b"{}", size)
            save_seconds, save_cpu = perf_counter() - wall, process_time() - cpu
            wall, cpu = perf_counter(), process_time()
            reference = Pattern(size, generation, pool)
            digest = store.reconstruct(str(gib), ByteVerifier(reference))
            if digest != result["payload_sha256"] or reference.offset != size:
                raise ValueError("Incomplete or corrupted benchmark snapshot.")
            print(json.dumps(dict(gib=gib, save_seconds=save_seconds, save_cpu_seconds=save_cpu,
                                  restore_seconds=perf_counter() - wall, restore_cpu_seconds=process_time() - cpu,
                                  peak_rss=peak_working_set(), store=store.status(), **result)), flush=True)


if __name__ == "__main__":
    main()
