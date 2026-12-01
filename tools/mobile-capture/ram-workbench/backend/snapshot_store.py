"""Transactional, content-addressed storage for packed snapshot payloads."""

from contextlib import closing, contextmanager
import errno
import json
from hashlib import sha256
from io import SEEK_CUR, SEEK_END, SEEK_SET
import os
from pathlib import Path
import shutil
import sqlite3
import time

try:
    from compression import zstd
except ImportError:
    zstd = None

CHUNK_BYTES = 1024 * 1024
SCHEMA_VERSION = 4
MAX_MANIFEST = 64 * CHUNK_BYTES
MIN_FREE_BYTES = 128 * CHUNK_BYTES
DEFAULT_TIMEOUT = 600


class StorageCancelled(OSError):
    """The store transaction was rolled back before publication."""


def _codec():
    if zstd is not None:
        def decompress(data, size):
            decoder = zstd.ZstdDecompressor(options={zstd.DecompressionParameter.window_log_max: 26})
            result = decoder.decompress(data, max_length=size + 1)
            if not decoder.eof or decoder.unused_data:
                raise ValueError("Invalid Zstandard chunk framing.")
            return result
        return (lambda data: zstd.compress(data, level=3)), decompress, zstd.ZstdError

    try:
        import zstandard
    except ImportError as exc:
        raise RuntimeError("Incremental storage needs Python 3.14+ or the zstandard package.") from exc
    def compress(data):
        return zstandard.ZstdCompressor(level=3, write_content_size=False).compress(data)

    def decompress(data, size):
        if zstandard.get_frame_parameters(data).window_size > MAX_MANIFEST:
            raise ValueError("Zstandard window exceeds the snapshot memory limit.")
        declared = zstandard.frame_content_size(data)
        if declared not in (zstandard.CONTENTSIZE_UNKNOWN, -1, size):
            raise ValueError("Invalid Zstandard chunk size.")
        return zstandard.ZstdDecompressor().decompress(data, max_output_size=size + 1, allow_extra_data=False)
    return compress, decompress, zstandard.ZstdError


def _check(cancel, deadline):
    if cancel is not None and cancel.is_set():
        raise StorageCancelled(errno.ECANCELED, "Snapshot storage cancelled.")
    if time.monotonic() >= deadline:
        raise TimeoutError("Snapshot storage deadline exceeded.")


class SnapshotStore:
    def __init__(self, root, *, reserve_bytes=MIN_FREE_BYTES, key=None, max_database_bytes=None):
        if max_database_bytes is not None and (
                type(max_database_bytes) is not int or not CHUNK_BYTES <= max_database_bytes < 2**53):
            raise ValueError("Incremental database limit must be at least 1 MiB and below 2**53 bytes.")
        self.max_database_bytes = max_database_bytes
        self.root = Path(root)
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.root.is_symlink() or (os.name == "posix" and
                                     (self.root.stat().st_uid != os.getuid() or self.root.stat().st_mode & 0o077)):
            raise ValueError("Incremental storage requires a private directory owned by the server user.")
        self.path = self.root / "snapshots.sqlite3"
        if self.path.is_symlink():
            raise ValueError("Incremental storage database cannot be a symbolic link.")
        self.reserve_bytes = reserve_bytes
        self.cipher = None
        if key is not None:
            if not isinstance(key, bytes) or len(key) != 32:
                raise ValueError("Storage encryption requires a 32-byte key.")
            try:
                from cryptography.hazmat.primitives.ciphers.aead import AESGCM
            except ImportError as exc:
                raise RuntimeError("Encrypted incremental storage needs the cryptography package.") from exc
            self.cipher = AESGCM(key)
        self.compress, self.decompress, self.codec_error = _codec()
        with closing(self._connect()) as db, db:
            mode = db.execute("PRAGMA journal_mode=DELETE").fetchone()[0]
            if mode != "delete":
                raise ValueError("Could not enable a durable rollback journal.")
            db.execute("BEGIN IMMEDIATE")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 1, 2, 3, SCHEMA_VERSION):
                raise ValueError("Unsupported incremental storage schema.")
            if version == 0:
                db.execute("""CREATE TABLE chunks (
                              digest BLOB PRIMARY KEY, size INTEGER NOT NULL,
                              compressed BLOB NOT NULL) WITHOUT ROWID""")
                db.execute("""CREATE TABLE snapshots (
                              id TEXT PRIMARY KEY, created_ns INTEGER NOT NULL, manifest BLOB NOT NULL,
                              manifest_digest BLOB NOT NULL, size INTEGER NOT NULL, digest BLOB NOT NULL, summary BLOB,
                              manifest_size INTEGER) WITHOUT ROWID""")
                db.execute("""CREATE TABLE refs (
                              snapshot TEXT NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
                              ordinal INTEGER NOT NULL, digest BLOB NOT NULL REFERENCES chunks(digest),
                              PRIMARY KEY(snapshot, ordinal)) WITHOUT ROWID""")
                db.execute("CREATE INDEX refs_by_digest ON refs(digest)")
            elif version == 1:
                db.execute("ALTER TABLE snapshots ADD COLUMN summary BLOB")
            if 0 < version < 4:
                db.execute("ALTER TABLE snapshots ADD COLUMN manifest_size INTEGER")
            if version < 3:
                db.execute("CREATE TABLE settings (name TEXT PRIMARY KEY, value BLOB NOT NULL) WITHOUT ROWID")
            record = db.execute("SELECT value FROM settings WHERE name='encryption'").fetchone()
            marker = b"ram-lab encrypted snapshot store"
            if record:
                if self.cipher is None or self._unseal(record[0], marker) != marker:
                    raise ValueError("A matching key is required for this snapshot store.")
            elif self.cipher is not None:
                if db.execute("SELECT 1 FROM snapshots LIMIT 1").fetchone():
                    raise ValueError("Create a separate empty store to enable encryption.")
                db.execute("INSERT INTO settings VALUES ('encryption', ?)", (self._seal(marker, marker),))
            if version != SCHEMA_VERSION:
                db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")

    def _seal(self, data, identity):
        if self.cipher is None:
            return data
        nonce = os.urandom(12)
        return nonce + self.cipher.encrypt(nonce, data, identity)

    def _unseal(self, data, identity):
        if self.cipher is None:
            return data
        from cryptography.exceptions import InvalidTag

        try:
            return self.cipher.decrypt(data[:12], data[12:], identity)
        except (InvalidTag, ValueError) as exc:
            raise ValueError("Snapshot storage authentication failed. Check the encryption key and integrity.") from exc

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=3)
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA synchronous=EXTRA")
        db.execute("PRAGMA secure_delete=ON")
        return db

    def _manifest(self, identity, data, digest, size):
        metadata = self._unseal(data, b"manifest:" + identity.encode("utf-8"))
        if size is not None:
            if not 0 <= size <= MAX_MANIFEST:
                raise ValueError("Invalid snapshot metadata size.")
            try:
                metadata = self.decompress(metadata, size)
            except self.codec_error as exc:
                raise ValueError("Invalid Zstandard snapshot manifest.") from exc
            if len(metadata) != size:
                raise ValueError("Snapshot manifest byte count mismatch.")
        if sha256(metadata).digest() != digest:
            raise ValueError("Snapshot manifest SHA-256 mismatch.")
        return metadata

    def _apply_database_quota(self, db):
        """Bound the main database file, including indexes and free pages, on each writer."""
        if self.max_database_bytes is None:
            return
        page_size = db.execute("PRAGMA page_size").fetchone()[0]
        page_limit = self.max_database_bytes // page_size
        page_count = db.execute("PRAGMA page_count").fetchone()[0]
        if page_count > page_limit:
            raise OSError(errno.EFBIG, "Incremental database exceeds the configured size limit.")
        actual_limit = db.execute(f"PRAGMA max_page_count={page_limit}").fetchone()[0]
        if actual_limit > page_limit:
            raise OSError(errno.EFBIG, "Could not enforce the incremental database size limit.")

    def save(self, snapshot_id, source, manifest, size, *, max_written=None, cancel=None, timeout=DEFAULT_TIMEOUT):
        """Commit a complete manifest and ordered chunk references in one transaction."""
        if type(size) is not int or not 0 <= size < 2**63:
            raise ValueError("Invalid snapshot size.")
        if not isinstance(manifest, bytes) or len(manifest) > MAX_MANIFEST:
            raise ValueError("Invalid snapshot metadata size.")
        deadline = time.monotonic() + timeout
        manifest_digest = sha256(manifest).digest()
        metadata = self._seal(self.compress(manifest), b"manifest:" + snapshot_id.encode("utf-8"))
        new_bytes = reused_bytes = new_chunks = reused_chunks = 0
        validated = set()
        digest = sha256()
        _check(cancel, deadline)
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            self._apply_database_quota(db)
            if shutil.disk_usage(self.root).free - len(metadata) < self.reserve_bytes:
                raise OSError(errno.ENOSPC, "Incremental storage reserve reached.")
            db.execute("INSERT INTO snapshots (id, created_ns, manifest, manifest_digest, size, digest, manifest_size) VALUES (?, ?, ?, ?, ?, ?, ?)",
                       (snapshot_id, time.time_ns(), metadata, manifest_digest, size, b"", len(manifest)))
            for ordinal, offset in enumerate(range(0, size, CHUNK_BYTES)):
                _check(cancel, deadline)
                amount = min(CHUNK_BYTES, size - offset)
                block = source.read(amount)
                if len(block) != amount:
                    raise ValueError("Snapshot source ended before its declared size.")
                digest.update(block)
                chunk_digest = sha256(block).digest()
                existing = db.execute("SELECT size FROM chunks WHERE digest=?", (chunk_digest,)).fetchone()
                if existing is None:
                    compressed = self._seal(self.compress(block), b"chunk:" + chunk_digest)
                    new_bytes += len(compressed)
                    new_chunks += 1
                    written = new_bytes + len(metadata)
                    if max_written is not None and written > max_written:
                        raise OSError(errno.EFBIG, "Incremental snapshot exceeded the storage budget.")
                    if shutil.disk_usage(self.root).free - len(compressed) < self.reserve_bytes:
                        raise OSError(errno.ENOSPC, "Incremental storage reserve reached.")
                    db.execute("INSERT INTO chunks VALUES (?, ?, ?)", (chunk_digest, amount, compressed))
                elif existing[0] != amount:
                    raise ValueError("Stored chunk size disagrees with its identity.")
                else:
                    if chunk_digest not in validated:
                        self.read_chunk(db, chunk_digest, amount)
                    reused_bytes += amount
                    reused_chunks += 1
                validated.add(chunk_digest)
                db.execute("INSERT INTO refs VALUES (?, ?, ?)", (snapshot_id, ordinal, chunk_digest))
            if source.read(1):
                raise ValueError("Snapshot source grew during storage.")
            if max_written is not None and len(metadata) + new_bytes > max_written:
                raise OSError(errno.EFBIG, "Incremental snapshot exceeded the storage budget.")
            _check(cancel, deadline)
            report = dict(logical_bytes=size, stored_chunk_bytes=new_bytes, reused_bytes=reused_bytes,
                          new_chunks=new_chunks, reused_chunks=reused_chunks, payload_sha256=digest.hexdigest(),
                          metadata_bytes=len(metadata), logical_metadata_bytes=len(manifest))
            db.execute("UPDATE snapshots SET digest=?, summary=? WHERE id=?",
                       (digest.digest(), json.dumps(report), snapshot_id))
            if shutil.disk_usage(self.root).free < self.reserve_bytes:
                raise OSError(errno.ENOSPC, "Incremental storage reserve reached before commit.")
            _check(cancel, deadline)
        return report

    def read_chunk(self, db, digest, size):
        row = db.execute("""SELECT size, CASE WHEN length(compressed) <= ? THEN compressed END
                              FROM chunks WHERE digest=?""", (CHUNK_BYTES + 65536, digest)).fetchone()
        if row is None or row[0] != size or not row[1]:
            raise ValueError("Missing or invalid snapshot chunk.")
        try:
            block = self.decompress(self._unseal(row[1], b"chunk:" + digest), size)
        except self.codec_error as exc:
            raise ValueError("Invalid Zstandard chunk.") from exc
        if len(block) != size or sha256(block).digest() != digest:
            raise ValueError("Snapshot chunk SHA-256 or byte count mismatch.")
        return block

    def contains(self, snapshot_id):
        with closing(self._connect()) as db:
            return db.execute("SELECT 1 FROM snapshots WHERE id=?", (snapshot_id,)).fetchone() is not None

    def history(self, limit=100):
        with closing(self._connect()) as db:
            rows = db.execute("""SELECT id, created_ns, size, summary FROM snapshots
                                 ORDER BY created_ns DESC, id DESC LIMIT ?""", (limit,))
            return [dict(id=identity, created_ns=created, logical_bytes=size,
                         **{key: value for key, value in json.loads(summary or "{}").items() if key != "logical_bytes"})
                    for identity, created, size, summary in rows]

    def checkpoint(self, session_id):
        lower = session_id + "/"
        upper = session_id + "0"
        with closing(self._connect()) as db:
            rows = db.execute("""SELECT id, manifest, manifest_digest, summary, manifest_size FROM snapshots
                                 WHERE id >= ? AND id < ? ORDER BY created_ns, id""", (lower, upper))
            reports = []
            for identity, data, digest, summary, size in rows:
                report = json.loads(json.loads(self._manifest(identity, data, digest, size))["manifest.json"])
                if summary:
                    report["storage"] = json.loads(summary)
                    report["archive_bytes"] = report["storage"]["stored_chunk_bytes"] + report["storage"]["metadata_bytes"]
                reports.append(report)
            return reports

    def status(self):
        with closing(self._connect()) as db:
            db.execute("BEGIN")
            count, logical = db.execute("SELECT count(*), coalesce(sum(size),0) FROM snapshots").fetchone()
            unique, compressed = db.execute(
                "SELECT coalesce(sum(size),0), coalesce(sum(length(compressed)),0) FROM chunks").fetchone()
        return dict(snapshots=count, logical_bytes=logical, unique_bytes=unique, compressed_bytes=compressed,
                    encrypted=self.cipher is not None, database_bytes=self.path.stat().st_size,
                    database_limit_bytes=self.max_database_bytes, reserve_bytes=self.reserve_bytes,
                    free_bytes=shutil.disk_usage(self.root).free)

    def prune(self, snapshot_ids, *, cancel=None, timeout=DEFAULT_TIMEOUT):
        """Remove explicitly selected manifests and then collect unreachable chunks atomically."""
        deadline = time.monotonic() + timeout
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            for snapshot_id in snapshot_ids:
                _check(cancel, deadline)
                db.execute("DELETE FROM snapshots WHERE id=?", (snapshot_id,))
            deleted = db.execute("""DELETE FROM chunks
                                    WHERE NOT EXISTS (SELECT 1 FROM refs WHERE refs.digest=chunks.digest)""").rowcount
            _check(cancel, deadline)
        return deleted

    def retain_latest(self, count, *, apply=False):
        if not 1 <= count <= 100000:
            raise ValueError("History retention needs between 1 and 100,000 snapshots.")
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute("""SELECT id FROM snapshots ORDER BY created_ns DESC, id DESC
                                 LIMIT -1 OFFSET ?""", (count,))
            obsolete = [row[0] for row in rows]
            if apply and obsolete:
                db.executemany("DELETE FROM snapshots WHERE id=?", ((identity,) for identity in obsolete))
                db.execute("""DELETE FROM chunks
                              WHERE NOT EXISTS (SELECT 1 FROM refs WHERE refs.digest=chunks.digest)""")
        return obsolete

    def compact(self):
        with closing(self._connect()) as db:
            if shutil.disk_usage(self.root).free < self.path.stat().st_size * 2 + self.reserve_bytes:
                raise OSError(errno.ENOSPC, "Insufficient disk space for compaction.")
            db.execute("VACUUM")

    @contextmanager
    def open(self, snapshot_id):
        with closing(self._connect()) as db:
            db.execute("BEGIN")
            row = db.execute("SELECT manifest, manifest_digest, size, digest, manifest_size FROM snapshots WHERE id=?", (snapshot_id,)).fetchone()
            if row is None:
                raise FileNotFoundError("Incremental snapshot is absent.")
            data, manifest_digest, size, digest, manifest_size = row
            metadata = self._manifest(snapshot_id, data, manifest_digest, manifest_size)
            yield metadata, SnapshotPayload(self, db, snapshot_id, size, digest)

    def reconstruct(self, snapshot_id, destination, *, cancel=None, timeout=DEFAULT_TIMEOUT):
        deadline = time.monotonic() + timeout
        digest = sha256()
        with self.open(snapshot_id) as (_, payload):
            for block in iter(lambda: payload.read(CHUNK_BYTES), b""):
                _check(cancel, deadline)
                if destination.write(block) != len(block):
                    raise OSError(errno.EIO, "Short write while reconstructing snapshot.")
                digest.update(block)
            if digest.digest() != payload.digest:
                raise ValueError("Reconstructed snapshot did not match SHA-256.")
        return digest.hexdigest()


class SnapshotPayload:
    def __init__(self, store, db, snapshot, size, digest):
        self.store = store
        self.db = db
        self.snapshot = snapshot
        self.size = size
        self.digest = digest
        self.deadline = time.monotonic() + DEFAULT_TIMEOUT
        self.position = 0
        self.cached_index = -1
        self.cached = b""

    def seek(self, offset, whence=SEEK_SET):
        base = {SEEK_SET: 0, SEEK_CUR: self.position, SEEK_END: self.size}.get(whence)
        if base is None or base + offset < 0:
            raise ValueError("Invalid snapshot seek.")
        self.position = base + offset
        return self.position

    def read(self, size):
        _check(None, self.deadline)
        if not 0 <= size <= CHUNK_BYTES:
            raise ValueError("Read incremental snapshots in blocks of at most 1 MiB.")
        output = bytearray()
        end = min(self.position + size, self.size)
        while self.position < end:
            index, offset = divmod(self.position, CHUNK_BYTES)
            if index != self.cached_index:
                self.cached = self._read_chunk(index)
                self.cached_index = index
            count = min(end - self.position, len(self.cached) - offset)
            output.extend(self.cached[offset:offset + count])
            self.position += count
        return bytes(output)

    def _read_chunk(self, index):
        row = self.db.execute("SELECT digest FROM refs WHERE snapshot=? AND ordinal=?",
                              (self.snapshot, index)).fetchone()
        if row is None:
            raise ValueError("Missing snapshot chunk reference.")
        expected = min(CHUNK_BYTES, self.size - index * CHUNK_BYTES)
        return self.store.read_chunk(self.db, row[0], expected)


def read_key(path):
    if not path.is_file() or path.is_symlink() or (os.name == "posix" and (
            path.stat().st_uid != os.getuid() or path.stat().st_mode & 0o077)):
        raise ValueError("Storage key must be a private regular file.")
    with path.open("rb") as source:
        key = source.read(33)
    if len(key) != 32:
        raise ValueError("Storage key file must contain exactly 32 bytes.")
    return key


def main():
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="Existing private incremental storage directory.")
    parser.add_argument("--key-file", type=Path, help="32-byte key kept outside Git.")
    parser.add_argument("--keep-last", type=int, help="Preview removal of snapshots older than this count.")
    parser.add_argument("--compact", action="store_true", help="Compact the store offline after applying retention.")
    parser.add_argument("--apply", action="store_true", help="Apply the selected retention policy. Stop Lab first.")
    args = parser.parse_args()
    if args.compact and not args.apply:
        parser.error("--compact requires --apply")
    if not (args.root / "snapshots.sqlite3").is_file() or (args.apply and args.keep_last is None):
        parser.error("An existing store and an explicit policy for --apply are required.")
    key = read_key(args.key_file) if args.key_file else None
    store = SnapshotStore(args.root, key=key)
    if args.keep_last is None:
        result = dict(status=store.status(), history=store.history())
    else:
        result = dict(applied=args.apply, snapshots=store.retain_latest(args.keep_last, apply=args.apply))
    if args.compact:
        store.compact()
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
