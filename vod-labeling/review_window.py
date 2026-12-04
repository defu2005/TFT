"""Extract an exact native-frame window from verified MP4 transport parts."""

import argparse
from fractions import Fraction
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from pack import extract, probe
from validate import file_sha256, read_json


def extract_window(map_path, output, start, end, *, crop=None):
    map_path, output = Path(map_path).resolve(), Path(output).resolve()
    table = read_json(map_path)
    pts = table["pts"]
    if not 0 <= start < end <= len(pts):
        raise ValueError("review window must be a nonempty half-open source frame range")
    if output.exists():
        raise ValueError("choose a new review directory")
    dimensions = table["width"], table["height"]
    if crop is not None:
        x0, y0, x1, y1 = crop
        if not (0 <= x0 < x1 <= dimensions[0] and 0 <= y0 < y1 <= dimensions[1]):
            raise ValueError("crop lies outside source dimensions")

    root = map_path.parent
    source_tick = Fraction(*table["time_base"])
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="vod-review-", dir=output.parent) as scratch:
        stage = Path(scratch) / "review"
        stage.mkdir()
        cursor = start
        images = []
        for part in table["transports"]:
            first, until = part["source_frame_range"]
            left, right = max(first, start), min(until, end)
            if left >= right:
                continue
            if left != cursor:
                raise ValueError("verified MP4 ranges leave a gap or overlap in the review window")
            filename = part["filename"]
            path = (root / filename).resolve()
            if not path.is_relative_to(root) or file_sha256(path) != part["sha256"]:
                raise ValueError(f"{filename}: does not match the verified MP4 bytes")
            stream, time_base, local_pts = probe(path)
            if (time_base != part["transport_time_base"] or len(local_pts) != until - first
                    or (stream["width"], stream["height"]) != dimensions):
                raise ValueError(f"{filename}: transport stream differs from the verified map")

            transport_tick = Fraction(*time_base)
            offset = Fraction(*part["source_time_offset_seconds"])
            for frame in range(left, right):
                if local_pts[frame - first] * transport_tick + offset != pts[frame] * source_tick:
                    raise ValueError(f"{filename}: source PTS does not match at frame {frame}")
            batch = stage / f"part-{left}"
            batch.mkdir()
            for row in extract(path, batch, range(left - first, right - first), local_pts, crop=crop):
                frame = row["frame"] + first
                name = f"frame-{frame:06d}.png"
                (batch / row["asset"]).rename(stage / name)
                images.append({"frame": frame, "pts": pts[frame], "asset": name, "sha256": row["sha256"],
                               "transport": filename, "transport_pts": row["pts"]})
            batch.rmdir()
            cursor = right
        if cursor != end:
            raise ValueError("verified MP4 ranges do not cover the review window")
        manifest = {"media_sha256": table["media_sha256"], "time_base": table["time_base"],
                    "source_frame_range": [start, end], "crop_xyxy": crop,
                    "semantic_frames_reviewed": 0, "images": images}
        (stage / "review.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        stage.rename(output)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frame-map", type=Path, required=True)
    parser.add_argument("--start", type=int, required=True, help="first source frame, inclusive")
    parser.add_argument("--end", type=int, required=True, help="last source boundary, exclusive")
    parser.add_argument("--crop", type=int, nargs=4, metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = extract_window(args.frame_map, args.out, args.start, args.end, crop=args.crop)
    except (KeyError, OSError, TypeError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")
    print(f"Extracted {len(result['images'])} exact source frames for visual review.")


if __name__ == "__main__":
    main()
