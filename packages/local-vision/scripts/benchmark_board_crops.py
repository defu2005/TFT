"""Measure cross-VOD portrait retrieval on real, weakly annotated board crops."""
import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
import re

import numpy as np
from PIL import Image
from tft_local_vision.icon_matcher import compute_icon_descriptor


def crops(batch_paths):
    rows = []
    for batch_path in batch_paths:
        for segment in json.loads(batch_path.read_bytes())["segments"]:
            path = Path(segment["manifest_path"])
            manifest = json.loads(path.read_bytes())
            match = re.search(r"youtube-([\w-]{11})(?:-|$)", manifest["source"])
            if not match:
                raise ValueError(f"Missing video identifier: {manifest['source']}")
            images = {f["t_sec"]: f for chunk in manifest["chunks"] for f in chunk["frames"]}
            for frame in segment["frames"]:
                if frame.get("view_mode") != "self":
                    continue
                src = images[frame["t_sec"]]
                image_path = Path(src["path"])
                if hashlib.sha256(image_path.read_bytes()).hexdigest() != src["sha256"]:
                    raise ValueError(f"Image hash mismatch: {image_path.name}")
                with Image.open(image_path) as image:
                    for u in frame.get("board_units") or []:
                        box = u.get("bbox_norm")
                        if u.get("owner") != "self" or not box or len(box)!=4:
                            continue
                        x,y,r,b = box
                        if not (0<=x<r<=1 and 0<=y<b<=1):
                            continue
                        rect = tuple(round(v*n) for v,n in zip(box,image.size*2))
                        if rect[2]-rect[0]<4 or rect[3]-rect[1]<4:
                            continue
                        rows.append((match[1], src["sha256"], u.get("champion"),
                                     compute_icon_descriptor(image.crop(rect))))
    return rows


def evaluate(rows):
    metrics = Counter()
    by_video = {}
    vectors = np.array([r[3] for r in rows])
    for video in sorted({r[0] for r in rows}):
        test_hashes = {r[1] for r in rows if r[0]==video}
        refs = [i for i,r in enumerate(rows) if r[0]!=video and r[1] not in test_hashes and r[2]]
        tally = Counter()
        for i,row in enumerate(rows):
            if row[0]!=video:
                continue
            tally["crops"] += 1
            if not row[2] or not refs:
                continue
            tally["weak_named"] += 1
            scores = vectors[refs] @ vectors[i]
            best = refs[int(scores.argmax())]
            tally["nearest_agrees"] += int(rows[best][2]==row[2])
            tally["class_in_reference"] += int(any(rows[j][2]==row[2] for j in refs))
        by_video[video] = dict(tally)
        metrics.update(tally)
    return dict(evidence="weak VOD labels; provided boxes; leave one video out",
                totals=dict(metrics), by_video=by_video)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("batches",type=Path,nargs="+")
    ap.add_argument("--output",type=Path,required=True)
    args=ap.parse_args()
    report=evaluate(crops(args.batches))
    args.output.write_text(json.dumps(report,indent=2)+"\n")
    print(report["totals"])
