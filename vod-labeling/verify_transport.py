"""Verify that ordered MP4 parts preserve the complete decoded source timeline."""

import argparse
from fractions import Fraction
import json
from pathlib import Path
import subprocess

from pack import probe
from validate import file_sha256


def decoded_frame_hashes(path):
    command = [
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path),
        "-map", "0:v:0", "-fps_mode", "passthrough", "-c:v", "rawvideo", "-threads", "1",
        "-f", "framehash", "-hash", "sha256", "-",
    ]
    result = subprocess.check_output(command, text=True)
    return [line.rsplit(",", 1)[-1].strip() for line in result.splitlines() if not line.startswith("#")]


def verify_transport(source, parts, max_bytes):
    if not parts or max_bytes <= 0:
        raise ValueError("provide ordered MP4 parts and a positive byte limit")
    names = [part.name for part in parts]
    if len(set(names)) != len(names) or any(part.suffix.lower() != ".mp4" for part in parts):
        raise ValueError("parts must have unique MP4 filenames")
    sizes = [part.stat().st_size for part in parts]
    for part, size in zip(parts, sizes, strict=True):
        if not 0 < size <= max_bytes:
            raise ValueError(f"{part.name}: {size} bytes outside limit of {max_bytes}")

    stream, time_base, source_pts = probe(source)
    source_hashes = decoded_frame_hashes(source)
    if len(source_hashes) != len(source_pts):
        raise ValueError("source frame hash count differs from the PTS table")
    source_tick = Fraction(*time_base)
    dimensions = stream["width"], stream["height"]
    records = []
    cursor = 0
    for part, size in zip(parts, sizes, strict=True):
        part_stream, part_time_base, part_pts = probe(part)
        if (part_stream["width"], part_stream["height"]) != dimensions:
            raise ValueError(f"{part.name}: dimensions differ from source")
        end = cursor + len(part_pts)
        if end > len(source_pts):
            raise ValueError(f"{part.name}: extends beyond the source frame sequence")
        part_tick = Fraction(*part_time_base)
        offset = source_pts[cursor] * source_tick - part_pts[0] * part_tick
        for frame, timestamp in enumerate(part_pts, start=cursor):
            if source_pts[frame] * source_tick != timestamp * part_tick + offset:
                raise ValueError(f"{part.name}: PTS transform differs at source frame {frame}")
        if decoded_frame_hashes(part) != source_hashes[cursor:end]:
            raise ValueError(f"{part.name}: decoded pixels differ from the source frame range [{cursor}, {end})")
        records.append({
            "filename": part.name,
            "bytes": size,
            "sha256": file_sha256(part),
            "source_frame_range": [cursor, end],
            "transport_time_base": part_time_base,
            "source_time_offset_seconds": [offset.numerator, offset.denominator],
        })
        cursor = end
    if cursor != len(source_pts):
        raise ValueError(f"parts cover {cursor} of {len(source_pts)} source frames")

    return {
        "source_frame_map": {
            "format": "tft.vod.frame-map.v1",
            "media_sha256": file_sha256(source),
            "stream_index": stream["index"],
            "width": dimensions[0],
            "height": dimensions[1],
            "time_base": time_base,
            "pts": source_pts,
            "frames_decoded": cursor,
            "semantic_frames_reviewed": 0,
            "images": [],
            "transports": records,
        },
        "parts": records,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("parts", type=Path, nargs="+", help="MP4 files in source order")
    parser.add_argument("--max-bytes", type=int, required=True, help="accepted maximum per part")
    args = parser.parse_args()
    try:
        result = verify_transport(args.source, args.parts, args.max_bytes)
    except (ValueError, OSError, KeyError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Transport check failed: {error}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
