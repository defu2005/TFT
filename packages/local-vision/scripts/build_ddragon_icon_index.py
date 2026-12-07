#!/usr/bin/env python3
"""Build an offline Riot Data Dragon IconIndex and optional SHA-256 manifest (zero network)."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
from typing import Mapping
from PIL import Image

PKG_ROOT = Path(__file__).resolve().parents[1]
if str(PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(PKG_ROOT))

from tft_local_vision.icon_matcher import IconIndex  # noqa: E402

IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp"})
VALID_CATEGORIES = ("champions", "items", "augments")


def build_icon_index(
    input_dir: Path | str,
    output_path: Path | str,
    *,
    category: str = "champions",
    ddragon_version: str = "unknown",
    id_map: Mapping[str, str] | None = None,
    manifest_out: Path | str | None = None,
) -> dict:
    """Build and persist an IconIndex from sorted local icon image files."""
    if category not in VALID_CATEGORIES:
        raise ValueError(f"category must be one of {VALID_CATEGORIES}, got {category!r}")

    src_dir = Path(input_dir)
    if not src_dir.is_dir():
        raise FileNotFoundError(f"Icon input directory does not exist: {src_dir}")

    files = sorted(
        p for p in src_dir.iterdir()
        if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS
    )
    if not files:
        raise RuntimeError(f"No icon images ({sorted(IMAGE_EXTENSIONS)}) found in {src_dir}")

    index = IconIndex()
    for img_path in files:
        label = str(id_map[img_path.stem]) if id_map and img_path.stem in id_map else img_path.stem
        with Image.open(img_path) as im:
            index.add(label, im.convert("RGB"))

    out_file = index.save(
        output_path,
        meta={
            "source": "ddragon",
            "category": category,
            "ddragon_version": ddragon_version,
            "count": len(index),
        },
    )
    index_sha256 = hashlib.sha256(out_file.read_bytes()).hexdigest()

    manifest = {
        "schema": "tft.local_vision.icon_manifest.v1",
        "category": category,
        "ddragon_version": ddragon_version,
        "count": len(index),
        "index_file": out_file.as_posix(),
        "index_sha256": index_sha256,
        "unknown_policy": "unknown != 0",
    }
    if manifest_out is not None:
        m_path = Path(manifest_out)
        m_path.parent.mkdir(parents=True, exist_ok=True)
        m_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build offline Data Dragon IconIndex from local icon directory.")
    parser.add_argument("--input-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--category", choices=VALID_CATEGORIES, default="champions")
    parser.add_argument("--ddragon-version", type=str, default="unknown")
    parser.add_argument("--id-map", type=Path, default=None)
    parser.add_argument("--manifest-out", type=Path, default=None)
    args = parser.parse_args(argv)

    mapping = json.loads(args.id_map.read_text(encoding="utf-8")) if args.id_map else None
    manifest = build_icon_index(
        args.input_dir,
        args.output,
        category=args.category,
        ddragon_version=args.ddragon_version,
        id_map=mapping,
        manifest_out=args.manifest_out,
    )
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
