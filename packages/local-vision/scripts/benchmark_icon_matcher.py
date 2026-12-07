#!/usr/bin/env python3
"""Self-contained stress benchmark for synthetic Data Dragon-style icons."""

from __future__ import annotations

import random
import statistics
import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance

PKG_ROOT = Path(__file__).resolve().parents[1]
if str(PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(PKG_ROOT))

from tft_local_vision.icon_matcher import IconIndex  # noqa: E402


def _synthetic_icon(seed: int, size: int = 64) -> Image.Image:
    """Draw a deterministic colorful icon from a per-label seed."""
    rng = random.Random(seed)
    image = Image.new("RGB", (size, size), (12, 16, 24))
    draw = ImageDraw.Draw(image)
    # Sixteen independently colored cells survive IconIndex's 16x16 descriptor
    # resize and make the templates distinct without external image assets.
    cell = size // 4
    for row in range(4):
        for col in range(4):
            color = tuple(rng.randrange(40, 256) for _ in range(3))
            x0, y0 = col * cell, row * cell
            draw.rectangle((x0, y0, x0 + cell - 1, y0 + cell - 1), fill=color)
    # Preserve a small motif so these read as icon-like rather than flat swatches.
    draw.ellipse((size // 3, size // 3, size * 2 // 3, size * 2 // 3), outline=(255, 255, 255), width=2)
    return image


def _percentile(values: list[float], pct: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    return ordered[min(len(ordered) - 1, int((pct / 100.0) * len(ordered)))]


def run_benchmark() -> dict[str, float | int]:
    count = 60
    templates = {f"synthetic_{i:02d}": _synthetic_icon(i + 1) for i in range(count)}
    index = IconIndex()
    for label, image in templates.items():
        index.add(label, image)

    positive_queries: list[tuple[str, Image.Image]] = []
    for i, (label, template) in enumerate(templates.items()):
        positive_queries.append((label, template.copy()))
        # A one-pixel edge crop and resize simulates small capture alignment jitter.
        cropped = template.crop((1, 1, 63, 63)).resize((64, 64), Image.Resampling.BILINEAR)
        positive_queries.append((label, cropped))
        positive_queries.append((label, ImageEnhance.Brightness(template).enhance(1.04)))

    latencies: list[float] = []
    positive_ok = 0
    coercions = 0
    for expected, query in positive_queries:
        started = time.perf_counter()
        result = index.match(query)
        latencies.append((time.perf_counter() - started) * 1000.0)
        if result[0] == expected:
            positive_ok += 1

    negative_queries = [Image.new("RGB", (64, 64), (18, 18, 18))]
    for i in range(12):
        # A large opaque patch removes most of an icon's distinguishing content.
        query = templates[f"synthetic_{i:02d}"].copy()
        ImageDraw.Draw(query).rectangle((0, 0, 63, 49), fill=(0, 0, 0))
        negative_queries.append(query)
    negative_abstentions = 0
    for query in negative_queries:
        started = time.perf_counter()
        result = index.match(query)
        latencies.append((time.perf_counter() - started) * 1000.0)
        if result == (None, None):
            negative_abstentions += 1
        else:
            coercions += 1

    # Two near-identical prototypes must leave too little score margin to decide.
    near_index = IconIndex()
    near_base = _synthetic_icon(991)
    near_variant = near_base.copy()
    ImageDraw.Draw(near_variant).point((31, 31), fill=(255, 0, 255))
    near_index.add("near_a", near_base)
    near_index.add("near_b", near_variant)
    near_result = near_index.match(near_base, min_score=0.5, min_margin=0.04)
    if near_result != (None, None):
        coercions += 1

    return {
        "icons": len(index),
        "positive_queries": len(positive_queries),
        "positive_correct": positive_ok,
        "negative_queries": len(negative_queries),
        "negative_abstentions": negative_abstentions,
        "near_duplicate_abstained": int(near_result == (None, None)),
        "coercions": coercions,
        "p95_match_ms": _percentile(latencies, 95),
    }


def main() -> int:
    result = run_benchmark()
    print(
        "ICON_MATCHER_STRESS | "
        f"icons={result['icons']} | positive={result['positive_correct']}/{result['positive_queries']} | "
        f"negative_abstain={result['negative_abstentions']}/{result['negative_queries']} | "
        f"near_duplicate_abstained={result['near_duplicate_abstained']} | "
        f"coercions={result['coercions']} | p95_ms={result['p95_match_ms']:.3f}"
    )
    return 0 if result["coercions"] == 0 and result["positive_correct"] == result["positive_queries"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
