"""Detect visible bench health bars in a calibrated view; missing bars remain unknown."""
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class BenchLayout:
    first_x: float
    spacing: float
    top: float
    bottom: float


def green_health_pixels(image):
    rgb = np.asarray(image.convert("RGB"), dtype=np.int32)
    r, g, b = rgb.transpose(2, 0, 1)
    return (g > 135) & (10*g > 16*r) & (10*g > 14*b)


def visible_bench_slots(image, layout):
    """Return zero-based slot candidates supported by adjacent rows of green pixels."""
    width, height = image.size
    centers = [layout.first_x + i * layout.spacing for i in range(9)]
    if not (0 < layout.spacing and 0 < min(centers) <= max(centers) < 1
            and 0 <= layout.top < layout.bottom <= 1):
        raise ValueError("Invalid bench layout")
    strip = image.crop((0, round(height*layout.top), width, round(height*layout.bottom)))
    green = green_health_pixels(strip)
    previous, seen = set(), set()
    for row in green:
        current = set()
        edges = np.flatnonzero(np.diff(np.r_[False, row, False]))
        for left, right in edges.reshape(-1, 2):
            span = (right-left)/width
            if not .28*layout.spacing <= span <= .8*layout.spacing:
                continue
            center = (left+right)/(2*width)
            slot = min(range(9), key=lambda i: abs(center-centers[i]))
            if abs(center-centers[slot]) < .22*layout.spacing:
                current.add(slot)
        seen.update(current & previous)
        previous = current
    return sorted(seen)
