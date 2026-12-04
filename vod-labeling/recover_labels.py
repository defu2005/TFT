"""Recover raw VOD labels from a byte-verified ZIP transfer artifact."""

import argparse
import base64
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from validate import read_json


def recover_labels(transfer, expected_labels_sha256):
    if transfer["encoding"] != "base64":
        raise ValueError("unsupported ZIP transfer encoding")
    archive_bytes = base64.b64decode(transfer["base64"], validate=True)
    if sha256(archive_bytes).hexdigest() != transfer["zip_sha256"]:
        raise ValueError("ZIP SHA-256 differs from transfer artifact")
    with ZipFile(BytesIO(archive_bytes)) as archive:
        if archive.namelist() != ["labels.json"]:
            raise ValueError("ZIP must contain exactly one member named labels.json")
        original = archive.read("labels.json")
    if sha256(original).hexdigest() != expected_labels_sha256:
        raise ValueError("labels.json SHA-256 differs from the original response")
    return original


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("transfer", type=Path)
    parser.add_argument("--labels-sha256", required=True, help="Original labels.json SHA-256 reported by the chat.")
    parser.add_argument("--out", type=Path, required=True, help="A new output file.")
    args = parser.parse_args()
    try:
        original = recover_labels(read_json(args.transfer), args.labels_sha256)
        with TemporaryDirectory(dir=args.out.parent) as staging:
            staged = Path(staging) / "labels.json"
            staged.write_bytes(original)
            args.out.hardlink_to(staged)
    except (BadZipFile, OSError, TypeError, ValueError, KeyError, RuntimeError) as error:
        parser.exit(1, f"{error}\n")
    print(f"Recovered {len(original)} original bytes.")


if __name__ == "__main__":
    main()
