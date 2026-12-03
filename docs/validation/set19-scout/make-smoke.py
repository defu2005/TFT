"""Generate a paced pixel fixture with deliberately synthetic board markers."""
import argparse
import json
from pathlib import Path
import subprocess

from PIL import Image

SIZE = (1920, 1080)
COLORS = {"empty": (36, 64, 92), "varus": (181, 34, 85),
          "galio": (47, 176, 117), "unknown": (220, 176, 30)}
HOME = (179, 213, 39)
AWAY = (104, 47, 193)
CELLS = [(8 + col * 18, 62 + row * 18, 24 + col * 18, 78 + row * 18)
         for row in range(4) for col in range(7)]
MARKERS = [(8, 20, 24, 36), (30, 20, 46, 36), (54, 20, 70, 36)]
SCHEDULE = [(48, "self", "galio"), (48, "scout", "old"), (36, "self", "galio"),
            (24, "scout", "covered"), (36, "scout", "old"), (36, "self", "galio"),
            (42, "scout", "moved"), (72, "self", "galio"), (36, "scout", "moved"),
            (36, "self", "galio"), (30, "closed", "galio")]


def normalized(box):
    return [v / scale for v, scale in zip(box, SIZE * 2)]


def signature(color):
    return bytes(color * 64).hex()


def profile(calibration):
    stage = (762, 5, 811, 37)
    image = Image.open(calibration)
    stage_signature = image.crop(stage).convert("RGB").resize((8, 8), Image.Resampling.BOX).tobytes().hex()
    views = []
    for kind, owner, orientation, marker, champion in (
        ("self", "self", "normal", HOME, "galio"),
        ("scouting", "opponent-fixture", "rot180", AWAY, "varus"),
    ):
        views.append({
            "view": kind, "owner": owner, "calibration_id": f"smoke-{orientation}", "orientation": orientation,
            "anchors": [{"box": normalized(box), "signatures": [signature(marker)]} for box in MARKERS],
            "allow_portal_overlap": kind == "scouting",
            "cells": [{"row": i // 7, "col": i % 7, "box": normalized(box),
                       "offers": {label: [signature(COLORS[label])] for label in ("empty", champion)}}
                      for i, box in enumerate(CELLS)],
        })
    return {"size": list(SIZE), "match_id": "scout-smoke", "max_error": 10,
            "round": {"stage": 4, "round": 3, "box": normalized(stage), "signatures": [stage_signature]},
            "views": views}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    source = args.directory.resolve()
    out = source / "smoke"
    out.mkdir(exist_ok=True)
    # Marker colors encode the whole synthetic board over verified replay backgrounds.
    source_frames = {"scout": 294, "self": 1128, "closed": 1140}
    select = "+".join(fr"eq(n\,{n})" for n in sorted(source_frames.values()))
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-copyts", "-i", str(source / "scout.mp4"),
                    "-vf", f"select={select}", "-fps_mode", "passthrough", "-frames:v", "3",
                    "-start_number", "0", str(out / "base-%d.png")], check=True)
    ordered = sorted(source_frames, key=source_frames.get)
    bases = {kind: Image.open(out / f"base-{i}.png").convert("RGB") for i, kind in enumerate(ordered)}
    frames = out / "frames"
    frames.mkdir(exist_ok=True)
    frame = 0
    for index, (length, view, arrangement) in enumerate(SCHEDULE):
        image = bases[view].copy()
        for box in MARKERS:
            image.paste(AWAY if view == "scout" else HOME, box)
        for box in CELLS:
            image.paste(COLORS["empty"], box)
        occupied = 22 if arrangement == "moved" else 26 if view == "scout" else 25
        unit = {"moved": "varus", "old": "varus", "galio": "galio", "covered": "unknown"}[arrangement]
        image.paste(COLORS[unit], CELLS[occupied])
        picture = out / f"scene-{index}.png"
        image.save(picture)
        for i in range(frame, frame + length):
            link = frames / f"{i:04d}.png"
            link.unlink(missing_ok=True)
            link.symlink_to(picture)
        frame += length
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", "60", "-i", str(frames / "%04d.png"),
                    "-frames:v", str(frame), "-c:v", "libx264", "-threads", "2", "-preset", "ultrafast",
                    "-crf", "0", "-pix_fmt", "yuv420p", str(out / "smoke.mp4")], check=True)
    (out / "board-profile.json").write_text(json.dumps(profile(out / "base-0.png"), indent=2) + "\n")
    print(f"Generated {frame} synthetic frames at 60 FPS in {out}")


if __name__ == "__main__":
    main()
