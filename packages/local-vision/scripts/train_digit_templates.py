#!/usr/bin/env python3
"""Train multi-prototype NCC digit templates strictly from disjoint calibration frames."""

from __future__ import annotations

import argparse
from collections import defaultdict
import json
from pathlib import Path
import sys
from PIL import Image, ImageOps

PKG_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = PKG_ROOT.parents[1]
if str(PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(PKG_ROOT))

from tft_local_vision.digit_reader import (  # noqa: E402
    DEFAULT_PROFILE_PATH,
    DESKTOP_BOXES,
    PATCH_DIM,
    _pixel_box,
    _zero_mean_unit_l2,
    extract_patch,
    segment_glyph_boxes,
)


def _cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def _greedy_diverse_prototypes(vecs: list[list[float]], max_k: int) -> list[list[float]]:
    if not vecs:
        return []
    if len(vecs) <= max_k:
        return [[round(x, 3) for x in v] for v in vecs]

    # Start from vector closest to global centroid (medoid), then farthest-point coverage.
    centroid = _zero_mean_unit_l2([sum(v[i] for v in vecs) / len(vecs) for i in range(PATCH_DIM)])
    first = max(vecs, key=lambda v: _cosine(v, centroid))
    selected = [first]
    while len(selected) < max_k:
        nxt = min(vecs, key=lambda v: max(_cosine(v, s) for s in selected))
        selected.append(nxt)
    return [[round(x, 3) for x in v] for v in selected]


def _collect_digit_boxes(gray: Image.Image, expected_str: str, fg_thresh: int) -> list[tuple[int, int, int, int]] | None:
    boxes = segment_glyph_boxes(gray, fg_thresh=fg_thresh, min_height_ratio=0.35)
    digit_boxes = [
        b
        for b in boxes
        if (b[3] - b[1]) >= max(8, round(gray.height * 0.42))
        and (b[2] - b[0]) <= round((b[3] - b[1]) * 1.05)
    ]
    if len(digit_boxes) != len(expected_str):
        return None
    return digit_boxes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Train compact 16x24 digit prototype templates from calibration frames.")
    parser.add_argument("--truth", type=Path, required=True, help="Calibration truth JSON (never holdout-sealed).")
    parser.add_argument(
        "--profile",
        type=Path,
        default=DEFAULT_PROFILE_PATH,
        help="HUD ROI profile JSON.",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=PKG_ROOT / "tft_local_vision" / "models" / "set19-digits-v1.json",
        help="Output prototype bank JSON path.",
    )
    parser.add_argument("--max-prototypes", type=int, default=2, help="Max prototypes per digit class (0..9).")
    parser.add_argument("--fg-thresh", type=int, default=162)
    args = parser.parse_args(argv)

    truth_str = str(args.truth.resolve()).lower()
    if "holdout-sealed" in truth_str or "holdout_sealed" in truth_str:
        raise ValueError("Policy violation: refuse training from holdout-sealed path.")

    truth = json.loads(args.truth.read_text(encoding="utf-8"))
    prof = json.loads(args.profile.read_text(encoding="utf-8"))
    profiles_to_try = [prof]
    if prof.get("fallback_profile") == "desktop":
        profiles_to_try.append(DESKTOP_BOXES)

    samples_by_digit: dict[str, list[list[float]]] = defaultdict(list)
    used_frames = 0

    for fname, meta in sorted(truth.items()):
        if not isinstance(meta, dict) or not meta.get("hud_visible"):
            continue
        if "holdout" in str(meta.get("split", "")).lower():
            raise ValueError(f"Policy violation: holdout entry {fname!r} in training truth.")
        img_path = Path(meta["image_path"])
        if not img_path.is_file():
            continue

        used_frames += 1
        with Image.open(img_path) as im:
            rgb = im.convert("RGB")
            exp_gold = meta.get("gold")
            exp_level = meta.get("level")

            # Use the Set 19 primary geometry on Set 19 frames, desktop geometry on legacy-geometry VODs
            gold_extracted = False
            for p_cfg in profiles_to_try:
                if exp_gold is not None and not gold_extracted:
                    g_crop = ImageOps.grayscale(rgb.crop(_pixel_box(p_cfg["gold"], rgb.size)))
                    for trim in (0.0, 0.18):
                        sub = g_crop if trim == 0.0 else g_crop.crop((round(g_crop.width * trim), 0, g_crop.width, g_crop.height))
                        boxes = _collect_digit_boxes(sub, str(exp_gold), args.fg_thresh)
                        if boxes is not None:
                            for ch, box in zip(str(exp_gold), boxes):
                                patch = extract_patch(sub, box)
                                if any(patch):
                                    samples_by_digit[ch].append(patch)
                            gold_extracted = True
                            break

            level_extracted = False
            for p_cfg in profiles_to_try:
                if exp_level is not None and not level_extracted:
                    l_crop = ImageOps.grayscale(rgb.crop(_pixel_box(p_cfg["level"], rgb.size)))
                    l_str = str(exp_level)
                    boxes = segment_glyph_boxes(l_crop, fg_thresh=args.fg_thresh, min_height_ratio=0.35)
                    clean = [b for b in boxes if (b[3] - b[1]) >= max(8, round(l_crop.height * 0.40))]
                    if len(clean) > len(l_str):
                        cand = clean[-len(l_str):]
                        if all((b[2] - b[0]) <= round((b[3] - b[1]) * 1.05) for b in cand):
                            for ch, box in zip(l_str, cand):
                                patch = extract_patch(l_crop, box)
                                if any(patch):
                                    samples_by_digit[ch].append(patch)
                            level_extracted = True

    templates = {
        str(d): _greedy_diverse_prototypes(samples_by_digit.get(str(d), []), args.max_prototypes)
        for d in range(10)
    }
    missing = [str(d) for d in range(10) if not templates[str(d)]]
    if missing:
        raise RuntimeError(f"Missing calibration prototypes for digits: {missing}")

    payload = {
        "schema": "tft.local_vision.digit_templates.v1",
        "evidence_kind": "real",
        "split": "calibration",
        "unknown_policy": "unknown != 0",
        "source_truth": args.truth.name,
        "frames_scanned": used_frames,
        "patch_size": [16, 24],
        "counts": {d: len(samples_by_digit[d]) for d in sorted(templates)},
        "templates": templates,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, separators=(",", ":")) + "\n", encoding="utf-8")
    size_kb = args.out.stat().st_size / 1024.0
    print(f"Wrote {args.out} ({size_kb:.1f} KB) | sample_counts={payload['counts']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
