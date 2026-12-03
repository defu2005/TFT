"""Extract all frames of an authorized local short clip, retaining original PTS.
No network access, OCR, or automatic label claims.
"""
import argparse
import hashlib
import json
import subprocess
from pathlib import Path
from decimal import Decimal

def extract(video, output):
    src, out = Path(video), Path(output)
    if out.exists():
        raise ValueError("output directory must not exist")
    meta = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "format=duration:stream=width,height", "-of", "json", str(src)]))
    duration = Decimal(meta["format"]["duration"])
    if not 0 < duration <= 120:
        raise ValueError("use clips <= 120 seconds")
    timestamps = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_frames", "-show_entries", "frame=best_effort_timestamp_time", "-of", "json", str(src)]))["frames"]
    if not timestamps or len(timestamps) > 14400:
        raise ValueError("no frames or frame limit exceeded")
    pts = [Decimal(f["best_effort_timestamp_time"]) for f in timestamps]
    if pts != sorted(pts):
        raise ValueError("nonmonotonic timestamps")
    out.mkdir(parents=True)
    subprocess.run(["ffmpeg", "-v", "error", "-i", str(src), "-map", "0:v:0", "-fps_mode", "passthrough", "-start_number", "0", str(out / "frame-%06d.png")], check=True)
    paths = sorted(out.glob("frame-*.png"))
    if len(paths) != len(pts):
        raise ValueError("decoded frame count differs from PTS count")
    with src.open("rb") as f:
        sha = hashlib.file_digest(f, "sha256").hexdigest()
    manifest = {"schema": "tft.combat.frames.v1", "video_sha256": sha, "stream": meta["streams"][0], "frames": [{"index": i, "file": p.name, "pts_ms": str(t * 1000), "relative_ms": str((t - pts[0]) * 1000)} for i, (p, t) in enumerate(zip(paths, pts))]}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return len(paths)

if __name__ == "__main__":
    p = argparse.ArgumentParser(); p.add_argument("video"); p.add_argument("output")
    a = p.parse_args(); print(f"extracted {extract(a.video, a.output)} frames")
