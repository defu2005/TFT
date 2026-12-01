"""Store and resolve incremental snapshots of synthetic V2 fixtures only."""
from contextlib import contextmanager
import errno
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory

from fixture_delta import pack, restore

ID = re.compile(r"[a-f0-9]{32}")
DELTA_NAME = re.compile(r"([a-f0-9]{32})\.([a-f0-9]{32})\.delta")
SPACE_ERRORS = {errno.ENOSPC, errno.EDQUOT, errno.EFBIG}


def require_id(value):
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise ValueError("Invalid fixture snapshot ID")
    return value


def regular_file(path):
    return path.is_file() and not path.is_symlink()


def write_fixture_snapshot(folder, snapshot_id, manifest, payload, regions, maps, *,
                           baseline_id=None, max_archive_bytes=None, disk_reserve=0):
    """Keep a full archive or a smaller delta referencing a verified full archive."""
    from owned_archive import write_snapshot

    folder = Path(folder)
    require_id(snapshot_id)
    full = folder / f"{snapshot_id}.tftsnap"
    if full.exists() or any(folder.glob(f"{snapshot_id}.*.delta")):
        raise FileExistsError("Fixture snapshot already exists")
    if baseline_id is None:
        report = write_snapshot(full, manifest, payload, regions, maps,
                                max_archive_bytes=max_archive_bytes, disk_reserve=disk_reserve)
        size = full.stat().st_size
        return dict(report, archive_bytes=size, full_archive_bytes=size, storage_mode="full")

    require_id(baseline_id)
    base = folder / f"{baseline_id}.tftsnap"
    if not regular_file(base):
        raise ValueError("Fixture baseline is missing")
    with TemporaryDirectory(dir=folder, prefix=".fixture-stage-") as temp:
        stage = Path(temp)
        candidate = stage / full.name
        report = write_snapshot(candidate, manifest, payload, regions, maps, disk_reserve=disk_reserve)
        full_size = candidate.stat().st_size
        delta = stage / f"{snapshot_id}.{baseline_id}.delta"
        # The staged full archive remains available if delta would not save space.
        # Allow headroom for the delta ZIP directory and its block headers.
        if shutil.disk_usage(folder).free >= disk_reserve + full_size + 65536:
            try:
                pack(base, candidate, delta)
            except OSError as exc:
                if exc.errno not in SPACE_ERRORS | {errno.EPERM, errno.EACCES, errno.EXDEV, errno.ENOTSUP}:
                    raise
            if delta.is_file():
                size = delta.stat().st_size
                if (size < full_size and (max_archive_bytes is None or size <= max_archive_bytes)
                        and shutil.disk_usage(folder).free >= disk_reserve):
                    delta.replace(folder / delta.name)
                    return dict(report, archive_bytes=size, full_archive_bytes=full_size,
                                storage_mode="delta", baseline_id=baseline_id)
            delta.unlink(missing_ok=True)
        if max_archive_bytes is not None and full_size > max_archive_bytes:
            raise OSError(errno.ENOSPC, "No fixture archive fits the remaining budget")
        if shutil.disk_usage(folder).free < disk_reserve:
            raise OSError(errno.ENOSPC, "Insufficient free space for fixture archive reserve")
        candidate.replace(full)
        return dict(report, archive_bytes=full_size, full_archive_bytes=full_size, storage_mode="full")


@contextmanager
def snapshot_path(folder, snapshot_id):
    """Yield a conventional archive; restore delta into disposable private storage."""
    folder = Path(folder)
    require_id(snapshot_id)
    full = folder / f"{snapshot_id}.tftsnap"
    deltas = [p for p in folder.glob(f"{snapshot_id}.*.delta")
              if DELTA_NAME.fullmatch(p.name) and regular_file(p)]
    if regular_file(full):
        if deltas:
            raise ValueError("Ambiguous fixture archive")
        yield full
        return
    if not deltas:
        yield None
        return
    if len(deltas) != 1:
        raise ValueError("Ambiguous fixture delta")
    delta = deltas[0]
    baseline_id = DELTA_NAME.fullmatch(delta.name).group(2)
    base = folder / f"{baseline_id}.tftsnap"
    if not regular_file(base):
        raise ValueError("Fixture baseline is missing")
    with TemporaryDirectory(prefix="fixture-restore-") as temp:
        restored = Path(temp) / full.name
        restore(base, delta, restored)
        yield restored
