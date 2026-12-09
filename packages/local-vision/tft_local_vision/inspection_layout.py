"""Locate inspection targets on an unobscured Robin 16:9 self-planning HUD frame."""
import argparse
import json
from math import dist
from pathlib import Path

import numpy as np
from PIL import Image

from .bench_bars import green_health_pixels


class BenchVacancy:
    """Verify exposed Robin bench floors against a labeled empty reference."""

    def __init__(self, empty_reference):
        self.size = empty_reference.size
        if self.size != (1920, 1080) or any(
                key.startswith("bench:") for key in robin_inspection_layout(empty_reference)["targets"]):
            raise ValueError("Bench vacancy needs an empty Robin bench at 1920x1080")
        self.boxes = [(center-31, 733, center+31, 816) for center in range(409, 1378, 121)]
        self.templates = tuple(self._patch(empty_reference, box) for box in self.boxes)

    @staticmethod
    def _patch(image, box):
        return np.asarray(image.crop(box).convert("RGB"), dtype=np.int16)

    def empty_slots(self, image):
        if image.size != self.size:
            return ()
        slots = []
        for index, (box, template) in enumerate(zip(self.boxes, self.templates)):
            delta = self._patch(image, box)-template
            shift = np.median(delta, axis=(0, 1))
            if np.abs(shift).max() > 34:
                continue
            difference = np.abs(delta-shift)
            if difference.mean() <= 8 and (difference.max(axis=2) > 24).mean() <= .04:
                slots.append(index)
        return tuple(slots)


def robin_capacity_highlight(image):
    """Detect the blue helmet highlight on the Robin 16:9 planning HUD."""
    if image.width * 9 != image.height * 16:
        return False
    box = tuple(round(n * image.width / 1280) for n in (500, 146, 585, 206))
    tile = image.crop(box).convert("RGB")
    r, g, b = np.asarray(tile, dtype=np.int16).transpose(2, 0, 1)
    highlight = (g > 170) & (b > 220) & (b-r > 50) & (g-r > 10)
    return float(highlight.mean()) >= .04


def robin_inspection_layout(image):
    width, height = image.size
    if width * 9 != height * 16:
        raise ValueError("Robin profile requires a 16:9 frame")
    scale = width / 1280
    left, top, right, bottom = (round(v * scale) for v in (235, 180, 971, 508))
    mask = green_health_pixels(image.crop((left, top, right, bottom)))
    # Health segment dividers split a full green bar into shorter runs.
    # Fill only horizontal gaps bounded by green on both sides.
    raw = mask.copy()
    for gap in range(1, max(1, round(scale)) + 1):
        bounded = raw[:, :-(gap+1)] & raw[:, gap+1:]
        for offset in range(1, gap+1):
            mask[:, offset:offset+bounded.shape[1]] |= bounded
    targets = {}
    previous = []
    bench_candidates = {}
    for row, pixels in enumerate(mask, start=top):
        current = []
        edges = np.flatnonzero(np.diff(np.r_[False, pixels, False]))
        for start, end in edges.reshape(-1, 2):
            if not 36*scale <= end-start <= 45*scale:
                continue
            x = left + int((start+end)//2)
            neighbor = next((p for p in previous if abs(p[0]-x) <= 3*scale), None)
            first = neighbor[1] if neighbor else row
            current.append((x, first))
            if row-first != max(1, round(scale)):
                continue
            y = first + round(35*scale)
            if first < 453*scale:
                targets[f"hex:bar-{x}-{first}"] = [x, y]
            else:
                slot = round((x/width-.213)/.063)
                if 0 <= slot < 9 and abs(x/width-(.213+slot*.063)) < .014:
                    bench_candidates.setdefault(slot, []).append([x, y])
        previous = current
    for slot, points in bench_candidates.items():
        if len(points) == 1:
            targets[f"bench:{slot}"] = points[0]
    return {"size": [width, height], "targets": targets}


def refreshed_target(previous, latest, target):
    """Match one candidate between nearby captures of the same self-planning view."""
    if previous["size"] != latest["size"] or target not in previous["targets"]:
        return None
    tolerance = previous["size"][0] * .006
    point = previous["targets"][target]
    def compatible(a, b):
        return a == b or (a.startswith("hex:") and b.startswith("hex:"))
    matches = [k for k, pos in latest["targets"].items()
               if compatible(target, k) and dist(point, pos) <= tolerance]
    if len(matches) != 1:
        return None
    key = matches[0]
    neighbors = sum(compatible(k, key) and dist(pos, latest["targets"][key]) <= tolerance
                    for k, pos in previous["targets"].items())
    return key if neighbors == 1 else None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frame", type=Path)
    parser.add_argument("--previous", type=Path, help="Previous capture of the same planning view")
    args = parser.parse_args()
    with Image.open(args.frame) as im:
        layout = robin_inspection_layout(im)
    if args.previous:
        with Image.open(args.previous) as im:
            earlier = robin_inspection_layout(im)
        keys = [refreshed_target(earlier, layout, k) for k in earlier["targets"]]
        layout["targets"] = {k: layout["targets"][k] for k in keys if k is not None}
    print(json.dumps(layout))
