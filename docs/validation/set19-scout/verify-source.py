"""Recover the scout clip and check its source PTS and the frozen image hashes."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import runpy
import subprocess

HERE = Path(__file__).resolve().parent

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    labels = json.loads((HERE / "un33d-repeat.json").read_text())
    helpers = runpy.run_path(str(HERE.parent / "set19-vod-holdout.py"))
    video = helpers["recover"](labels, labels, args.directory) or args.directory / labels["media_file"]
    pts, fps = helpers["verify_media"](labels, video)
    rows = labels["labels"]
    frames = [row["frame"] for row in rows]
    assert fps == labels["source_fps"]
    assert set(frames).isdisjoint(row["frame"] for row in labels["calibration_frames"])
    assert all(pts[row["frame"]] == row["pts"] for row in rows + labels["calibration_frames"])
    out = args.directory / "scout-verified"
    out.mkdir(exist_ok=True)
    select = "+".join(fr"eq(n\,{frame})" for frame in frames)
    command = ["ffmpeg", "-v", "info", "-nostats", "-y", "-copyts", "-threads", "2",
               "-i", str(video), "-map", "0:v:0", "-vf", f"select={select},showinfo",
               "-fps_mode", "passthrough", "-frames:v", str(len(rows)), "-threads", "2",
               "-start_number", "0", str(out / "extract-%04d.png")]
    log = subprocess.run(command, stderr=subprocess.PIPE, text=True, check=True).stderr
    assert [int(p) for p in re.findall(r"showinfo[^\n]*?\bn:\s*\d+\s+pts:\s*(-?\d+)", log)] == [r["pts"] for r in rows]
    for index, row in enumerate(rows):
        with (out / f"extract-{index:04d}.png").open("rb") as image:
            assert hashlib.file_digest(image, "sha256").hexdigest() == row["image_sha256"]
    print(f"Verified {len(pts)} original frames and {len(rows)} evidence hashes")

if __name__ == "__main__":
    main()
