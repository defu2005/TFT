#!/usr/bin/env python3
"""Compare the Set 19 HUD reader with held-out source frames and rank labels."""
import argparse
import hashlib
import json
import re
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from PIL import Image

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts"))

from hud_set19 import Set19HudReader


def score(source, video, profile):
    with video.open("rb") as data:
        if hashlib.file_digest(data, "sha256").hexdigest() != source["sha256"]:
            raise ValueError("media SHA-256 differs from the labels")
    grade = source["grade"]
    frames = "+".join(fr"eq(n\,{sample['frame']})" for sample in grade)
    with TemporaryDirectory() as tmp:
        images = Path(tmp)
        command = ["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-loglevel", "info", "-copyts",
                   "-threads", "2", "-i", str(video), "-map", "0:v:0",
                   "-vf", f"select={frames},showinfo", "-fps_mode", "passthrough",
                   "-frames:v", str(len(grade)), "-start_number", "0", str(images / "%03d.png")]
        result = subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, check=True, text=True)
        actual = [int(pts) for pts in re.findall(r"\bn:\s*\d+\s+pts:\s*(-?\d+)", result.stderr)]
        if actual != [sample["pts"] for sample in grade]:
            raise ValueError("decoded PTS differ from the frozen labels")
        reader = Set19HudReader(profile)
        try:
            predictions = []
            for index, sample in enumerate(grade):
                with Image.open(images / f"{index:03d}.png") as image:
                    output = reader.read(image)
                observation = output.get("hpObservation", {})
                predictions.append({"frame": sample["frame"], "pts": sample["pts"],
                                    "expected_hp": sample["hp"], "read_hp": output.get("hp"),
                                    "expected_row": sample["rank_row"], "read_row": observation.get("rankRow"),
                                    "reason": observation.get("reason")})
        finally:
            reader.close()
    return {"frame_count": len(predictions),
            "hp_correct": sum(row["read_hp"] == row["expected_hp"] for row in predictions),
            "row_and_hp_correct": sum(row["read_row"] == row["expected_row"]
                                       and row["read_hp"] == row["expected_hp"] for row in predictions),
            "wrong_hp": sum(row["read_hp"] is not None and row["read_hp"] != row["expected_hp"]
                            for row in predictions),
            "wrong_row": sum(row["read_row"] is not None and row["read_row"] != row["expected_row"]
                             for row in predictions),
            "predictions": predictions}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", choices=("un33d", "setsuko"))
    parser.add_argument("media_dir", type=Path)
    parser.add_argument("profile", type=Path)
    args = parser.parse_args()
    sources = json.loads(Path(__file__).with_name("labels.json").read_text())
    source = sources[args.source]
    print(json.dumps(score(source, args.media_dir / source["file"], args.profile), indent=2))


if __name__ == "__main__":
    main()
