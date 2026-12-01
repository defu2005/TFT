"""Account for committed archives in the local synthetic fixture history."""
from pathlib import Path
import re
import stat

MIB = 1024 * 1024
DEFAULT_LIMIT = 1024 * MIB
SESSION = re.compile(r"[a-f0-9]{32}")
DELTA = re.compile(r"[a-f0-9]{32}\.[a-f0-9]{32}\.delta")


def history_bytes(root):
    total = 0
    for folder in Path(root).iterdir():
        if not SESSION.fullmatch(folder.name):
            continue
        try:
            if not stat.S_ISDIR(folder.lstat().st_mode):
                continue
            for archive in folder.iterdir():
                if archive.suffix != ".tftsnap" and not DELTA.fullmatch(archive.name):
                    continue
                try:
                    info = archive.lstat()
                except FileNotFoundError:
                    continue
                if stat.S_ISREG(info.st_mode):
                    total += info.st_size
        except FileNotFoundError:
            continue
    return total


def archive_budget(root, session_remaining, history_limit=DEFAULT_LIMIT):
    """Return remaining bytes; zero history_limit disables just the history cap."""
    if type(history_limit) is not int or history_limit < 0:
        raise ValueError("History limit must be a nonnegative integer")
    used = history_bytes(root)
    remaining = min(session_remaining, history_limit - used) if history_limit else session_remaining
    return dict(history_archive_bytes=used, history_limit_bytes=history_limit or None,
                remaining_archive_bytes=max(0, remaining))
