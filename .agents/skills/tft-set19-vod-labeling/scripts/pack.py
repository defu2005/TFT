"""Build a blind image pack with the media's authoritative frame-to-PTS map."""

import argparse
from fractions import Fraction
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from validate import file_sha256

SHOWINFO_PTS = re.compile(r"showinfo[^\n]*?\bn:\s*\d+\s+pts:\s*(-?\d+)")


def probe(path):
    command = [
        "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_frames", "-show_streams",
        "-show_entries", "stream=index,width,height,time_base:frame=best_effort_timestamp", "-of", "json",
        str(path),
    ]
    result = json.loads(subprocess.check_output(command))
    stream, = result["streams"]
    pts = [int(frame["best_effort_timestamp"]) for frame in result["frames"]]
    if not pts or any(a >= b for a, b in zip(pts, pts[1:])):
        raise ValueError("media must have strictly increasing native source PTS")
    numerator, denominator = map(int, stream["time_base"].split("/"))
    return stream, [numerator, denominator], pts


def select_frames(pts, time_base, reviewed_frames):
    chosen = {0, len(pts) - 1, *reviewed_frames}
    if min(chosen) < 0 or max(chosen) >= len(pts):
        raise ValueError("requested frame outside the source clip")
    seconds_per_tick = Fraction(*time_base)
    last_anchor_second = -1
    for frame, value in enumerate(pts):
        second = int((value - pts[0]) * seconds_per_tick)
        if second > last_anchor_second:
            chosen.add(frame)
            last_anchor_second = second
    return sorted(chosen)


def frame_selection(frames):
    """Select sorted indices with logarithmic evaluation depth per frame."""
    if len(frames) == 1:
        return f"eq(n,{frames[0]})"
    middle = len(frames) // 2
    left = frame_selection(frames[:middle])
    right = frame_selection(frames[middle:])
    return f"if(lt(n,{frames[middle]}),{left},{right})"


def extract(path, directory, frames, pts, *, crop=None):
    # A filter file avoids the argument size limit for long recordings.
    filter_path = directory / "select-frames.filter"
    filters = f"select='{frame_selection(frames)}',showinfo"
    if crop is not None:
        left, top, right, bottom = crop
        filters += f",crop={right - left}:{bottom - top}:{left}:{top}:exact=1"
    filter_path.write_text(filters + "\n", encoding="ascii")
    command = [
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "info", "-nostats", "-copyts", "-i", str(path),
        "-map", "0:v:0", "-filter_script:v", str(filter_path), "-threads", "2",
        "-fps_mode", "passthrough", "-frames:v", str(len(frames)), "-start_number", "0",
        str(directory / "image-%06d.png"),
    ]
    run = subprocess.run(command, capture_output=True, text=True)
    filter_path.unlink()
    if run.returncode:
        raise ValueError(f"FFmpeg extraction failed: {run.stderr.strip().splitlines()[-3:]}")
    decoded_pts = [int(value) for value in SHOWINFO_PTS.findall(run.stderr)]
    if decoded_pts != [pts[frame] for frame in frames]:
        raise ValueError("extracted image PTS disagree with ffprobe source PTS")
    images = []
    for i, frame in enumerate(frames):
        asset = f"frame-{frame:06d}.png"
        output = directory / asset
        (directory / f"image-{i:06d}.png").rename(output)
        images.append({"frame": frame, "pts": pts[frame], "asset": asset, "sha256": file_sha256(output)})
    return images


def build_pack(path, output, frames=()):
    path, output = Path(path).resolve(), Path(output).resolve()
    if output.exists():
        raise ValueError("choose a new pack directory")
    stream, time_base, pts = probe(path)
    selected = select_frames(pts, time_base, frames)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="vod-pack-", dir=output.parent) as temp:
        stage = Path(temp) / "pack"
        stage.mkdir()
        manifest = {
            "format": "tft.vod.frame-map.v1",
            "media_sha256": file_sha256(path),
            "stream_index": stream["index"],
            "width": stream["width"],
            "height": stream["height"],
            "time_base": time_base,
            "pts": pts,
            "images": extract(path, stage, selected, pts),
            "frames_decoded": len(pts),
            "semantic_frames_reviewed": 0,
        }
        (stage / "frame-map.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        stage.rename(output)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--frame", action="append", type=int, default=[],
                        help="Additional exact source frame, repeat to densify a transition.")
    args = parser.parse_args()
    try:
        manifest = build_pack(args.video, args.output, args.frame)
    except (ValueError, OSError, KeyError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")
    print(f"Decoded {manifest['frames_decoded']} source frames, extracted {len(manifest['images'])} images.")


if __name__ == "__main__":
    main()
