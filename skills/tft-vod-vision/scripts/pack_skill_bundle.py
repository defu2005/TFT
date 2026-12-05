#!/usr/bin/env python3
"""Pack skills/tft-vod-vision into a deterministic .zip bundle for ChatGPT Web / chat_worker."""

from __future__ import annotations

import argparse
import pathlib
import zipfile

SKILL_ROOT = pathlib.Path(__file__).resolve().parents[1]
EXCLUDED_PARTS = {"__pycache__", ".pytest_cache", "scratch", "build"}
EXCLUDED_SUFFIXES = {".pyc", ".pyo", ".zip"}
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)


def pack_skill_bundle(skill_root: pathlib.Path = SKILL_ROOT, out_zip: pathlib.Path | None = None) -> tuple[pathlib.Path, list[str]]:
    if out_zip is None:
        out_zip = skill_root / "dist" / "tft-vod-vision-0.3.0.zip"
    out_zip.parent.mkdir(parents=True, exist_ok=True)

    members: list[pathlib.Path] = []
    for path in sorted(skill_root.rglob("*"), key=lambda p: p.as_posix()):
        if not path.is_file():
            continue
        rel = path.relative_to(skill_root)
        if any(part in EXCLUDED_PARTS for part in rel.parts):
            continue
        if rel.parts[0] == "dist":
            continue
        if path.suffix in EXCLUDED_SUFFIXES:
            continue
        members.append(path)

    written_names: list[str] = []
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in members:
            arcname = file_path.relative_to(skill_root).as_posix()
            info = zipfile.ZipInfo(arcname, date_time=FIXED_ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, file_path.read_bytes())
            written_names.append(arcname)

    return out_zip, written_names


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pack tft-vod-vision 0.3.0 zip bundle")
    parser.add_argument("--out", default=str(SKILL_ROOT / "dist" / "tft-vod-vision-0.3.0.zip"))
    args = parser.parse_args(argv)
    out_path, names = pack_skill_bundle(SKILL_ROOT, pathlib.Path(args.out))
    print(f"Packed {len(names)} files into {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
