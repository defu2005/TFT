#!/usr/bin/env python3
"""Read locked original frames using a Set 19 augment profile."""
import argparse
from hashlib import file_digest
import json
from pathlib import Path
import time

from PIL import Image

from set19_augment_reader import AugmentReader


def read_frames(reader, source, frames):
    for evidence in source["evidence"]:
        if evidence["kind"] != "frame":
            continue
        image = frames / Path(evidence["asset"]).name
        with image.open("rb") as stream:
            if file_digest(stream, "sha256").hexdigest() != evidence["sha256"]:
                raise ValueError(f"source PNG hash differs at {evidence['id']}")
        with Image.open(image) as opened:
            opened.load()
            started = time.perf_counter()
            offer = reader.read(opened, evidence["id"])
            recognition_ms = (time.perf_counter() - started) * 1000
        yield {**evidence["at"], "time_base": source["source"]["time_base"],
               "image_sha256": evidence["sha256"], "augment_offer": offer, "recognition_ms": recognition_ms}


def score(snapshots, observations):
    by_frame = {row["frame"]: row for row in observations}
    summary = {key: [0, 0] for key in ("panel", "identity", "reroll_available")}
    for snapshot in snapshots:
        row = by_frame[snapshot["at"]["frame"]]
        if row["pts"] != snapshot["at"]["pts"]:
            raise ValueError("prediction PTS differs from the locked label")
        label = snapshot["self"]["augment_offer"]["value"]
        actual = row["augment_offer"]["value"]
        summary["panel"][1] += 1
        summary["panel"][0] += (label is None) == (actual is None)
        if label is not None:
            for index, slot in enumerate(label):
                for name in ("identity", "reroll_available"):
                    expected = slot[name]
                    if expected["status"] == "observed":
                        summary[name][1] += 1
                        summary[name][0] += actual is not None and actual[index][name]["value"] == expected["value"]
    return {key: {"matched": matched, "labelled": labelled} for key, (matched, labelled) in summary.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", type=Path, required=True)
    parser.add_argument("--fixture", type=Path, required=True)
    parser.add_argument("--frames", type=Path, required=True)
    parser.add_argument("--score", type=Path, help="write a benchmark summary against the locked fixture")
    args = parser.parse_args()
    profile = json.loads(args.profile.read_text())
    fixture = json.loads(args.fixture.read_text())
    if args.score and set(profile.get("calibration_frames", ())) & {s["at"]["frame"] for s in fixture["snapshots"]}:
        parser.error("profile calibration frames overlap scored frames")
    reader = AugmentReader(profile)
    observations = list(read_frames(reader, fixture, args.frames))
    for row in observations:
        print(json.dumps(row, allow_nan=False))
    if args.score:
        args.score.write_text(json.dumps(score(fixture["snapshots"], observations), indent=2) + "\n")


if __name__ == "__main__":
    main()
