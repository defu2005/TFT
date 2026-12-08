#!/usr/bin/env python3
"""Train a pure-NumPy MLP digit classifier strictly from disjoint calibration frames."""

from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import random
import sys
from PIL import Image, ImageEnhance, ImageOps

PKG_ROOT = Path(__file__).resolve().parents[1]
if str(PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(PKG_ROOT))

from tft_local_vision.digit_reader import (  # noqa: E402
    DEFAULT_PROFILE_PATH,
    DESKTOP_BOXES,
    PATCH_DIM,
    _pixel_box,
    extract_patch,
    segment_glyph_boxes,
)
from tft_local_vision.mlp_digit_model import MLP_SCHEMA, MlpDigitClassifier  # noqa: E402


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


def _augmented_patches(
    gray: Image.Image,
    box: tuple[int, int, int, int],
    *,
    shifts: tuple[tuple[int, int], ...] = ((0, 0), (-1, 0), (1, 0), (0, -1), (0, 1)),
    contrasts: tuple[float, ...] = (1.0, 0.85, 1.18),
) -> list[list[float]]:
    """Extract normalized 16x24 patches with small box shift & contrast jitter."""
    w, h = gray.size
    x1, y1, x2, y2 = box
    out: list[list[float]] = []
    base = extract_patch(gray, box)
    if any(base):
        out.append(base)
    for dx, dy in shifts:
        nx1 = max(0, min(w - 2, x1 + dx))
        ny1 = max(0, min(h - 2, y1 + dy))
        nx2 = max(nx1 + 2, min(w, x2 + dx))
        ny2 = max(ny1 + 2, min(h, y2 + dy))
        if (dx, dy) == (0, 0):
            for c_factor in contrasts:
                if abs(c_factor - 1.0) < 1e-6:
                    continue
                mod = ImageEnhance.Contrast(gray).enhance(c_factor)
                patch = extract_patch(mod, (nx1, ny1, nx2, ny2))
                if any(patch):
                    out.append(patch)
        else:
            patch = extract_patch(gray, (nx1, ny1, nx2, ny2))
            if any(patch):
                out.append(patch)
    return out


def _assert_not_holdout_path(path: Path, label: str) -> None:
    candidates = (str(path), str(path.resolve(strict=False)))
    for raw in candidates:
        norm = raw.replace("\\", "/").lower()
        if "holdout-sealed" in norm or "holdout_sealed" in norm:
            raise ValueError(f"Policy violation: refuse training from holdout-sealed {label}: {path!r}")


def _extract_training_samples(
    truth: dict,
    profiles_to_try: list[dict],
    thresholds: tuple[int, ...],
    *,
    augment: bool,
) -> tuple[list[list[float]], list[int], int]:
    samples_x: list[list[float]] = []
    samples_y: list[int] = []
    used_frames = 0

    if "holdout" in str(truth.get("split", "")).lower():
        raise ValueError("Policy violation: top-level holdout split in training truth.")

    for fname, meta in sorted(truth.items()):
        if not isinstance(meta, dict):
            continue
        if "holdout" in str(meta.get("split", "")).lower():
            raise ValueError(f"Policy violation: holdout entry {fname!r} in training truth.")
        img_path = Path(meta["image_path"])
        _assert_not_holdout_path(img_path, "image")
        if not img_path.is_file():
            continue

        # Harvest non-digit foreground crops from calibration frames with no HUD
        if not meta.get("hud_visible"):
            with Image.open(img_path) as im:
                rgb = im.convert("RGB")
                for p_cfg in profiles_to_try:
                    for key in ("gold", "level"):
                        crop = ImageOps.grayscale(rgb.crop(_pixel_box(p_cfg[key], rgb.size)))
                        for fg_thresh in thresholds:
                            for box in segment_glyph_boxes(crop, fg_thresh=fg_thresh, min_height_ratio=0.35):
                                if (box[3] - box[1]) >= max(6, round(crop.height * 0.35)):
                                    patch = extract_patch(crop, box)
                                    if any(patch):
                                        samples_x.append(patch)
                                        samples_y.append(10)
            continue

        used_frames += 1
        with Image.open(img_path) as im:
            rgb = im.convert("RGB")
            exp_gold = meta.get("gold")
            exp_level = meta.get("level")

            for fg_thresh in thresholds:
                gold_extracted = False
                for p_cfg in profiles_to_try:
                    if exp_gold is not None:
                        g_crop = ImageOps.grayscale(rgb.crop(_pixel_box(p_cfg["gold"], rgb.size)))
                        if not gold_extracted:
                            exp_str = str(exp_gold)
                            untrimmed_boxes = [
                                b
                                for b in segment_glyph_boxes(g_crop, fg_thresh=fg_thresh, min_height_ratio=0.35)
                                if (b[3] - b[1]) >= max(6, round(g_crop.height * 0.40))
                            ]
                            for trim in (0.0, 0.18):
                                sub = (
                                    g_crop
                                    if trim == 0.0
                                    else g_crop.crop((round(g_crop.width * trim), 0, g_crop.width, g_crop.height))
                                )
                                boxes = _collect_digit_boxes(sub, exp_str, fg_thresh)
                                if boxes is not None:
                                    # Harvest leading coin/decoration boxes only after profile/digit match is verified
                                    if len(untrimmed_boxes) > len(exp_str):
                                        for nd_box in untrimmed_boxes[: -len(exp_str)]:
                                            for p in (
                                                _augmented_patches(g_crop, nd_box)
                                                if augment
                                                else [extract_patch(g_crop, nd_box)]
                                            ):
                                                if any(p):
                                                    samples_x.append(p)
                                                    samples_y.append(10)
                                    for ch, box in zip(exp_str, boxes):
                                        patches = _augmented_patches(sub, box) if augment else [extract_patch(sub, box)]
                                        for p in patches:
                                            if any(p):
                                                samples_x.append(p)
                                                samples_y.append(int(ch))
                                    gold_extracted = True
                                    break

                level_extracted = False
                for p_cfg in profiles_to_try:
                    if exp_level is not None and not level_extracted:
                        l_crop = ImageOps.grayscale(rgb.crop(_pixel_box(p_cfg["level"], rgb.size)))
                        l_str = str(exp_level)
                        boxes = segment_glyph_boxes(l_crop, fg_thresh=fg_thresh, min_height_ratio=0.32)
                        clean = [b for b in boxes if (b[3] - b[1]) >= max(6, round(l_crop.height * 0.35))]
                        if len(clean) > len(l_str):
                            cand = clean[-len(l_str) :]
                            if all((b[2] - b[0]) <= round((b[3] - b[1]) * 1.05) for b in cand):
                                # Prefix letters ('Lv'/'Lvl') are valid non-digit OOD negatives
                                for nd_box in clean[: -len(l_str)]:
                                    patch = extract_patch(l_crop, nd_box)
                                    if any(patch):
                                        samples_x.append(patch)
                                        samples_y.append(10)
                                for ch, box in zip(l_str, cand):
                                    patches = _augmented_patches(l_crop, box) if augment else [extract_patch(l_crop, box)]
                                    for p in patches:
                                        if any(p):
                                            samples_x.append(p)
                                            samples_y.append(int(ch))
                                level_extracted = True

    return samples_x, samples_y, used_frames


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Train compact NumPy MLP digit classifier strictly from calibration frames.")
    parser.add_argument("--truth", type=Path, required=True, help="Calibration truth JSON (never holdout-sealed).")
    parser.add_argument("--profile", type=Path, default=DEFAULT_PROFILE_PATH, help="HUD ROI profile JSON.")
    parser.add_argument(
        "--out",
        type=Path,
        default=PKG_ROOT / "tft_local_vision" / "models" / "set19-digits-mlp-v1.json",
        help="Output MLP JSON model path.",
    )
    parser.add_argument("--hidden", type=int, default=64, help="Hidden ReLU width.")
    parser.add_argument("--alpha", type=float, default=0.05, help="L2 regularization weight.")
    parser.add_argument("--max-iter", type=int, default=600)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--thresholds", type=str, default="150,162,175")
    parser.add_argument("--no-augment", action="store_true")
    args = parser.parse_args(argv)

    _assert_not_holdout_path(args.truth, "truth path")

    truth = json.loads(args.truth.read_text(encoding="utf-8"))
    prof = json.loads(args.profile.read_text(encoding="utf-8"))
    profiles_to_try = [prof]
    if prof.get("fallback_profile") == "desktop":
        profiles_to_try.append(DESKTOP_BOXES)

    thresholds = tuple(int(x.strip()) for x in args.thresholds.split(",") if x.strip())
    samples_x, samples_y, used_frames = _extract_training_samples(
        truth, profiles_to_try, thresholds, augment=not args.no_augment
    )

    counts = Counter(samples_y)
    num_classes = 11 if counts[10] > 0 else 10
    missing = [d for d in range(10) if counts[d] == 0]
    if missing:
        raise RuntimeError(f"Missing calibration digit samples for classes: {missing}")

    # Oversample rare digit classes deterministically so minority digits (e.g. 9, 8, 7) are never underweighted
    max_cnt = max(counts[d] for d in range(num_classes))
    rng = random.Random(args.seed)
    by_cls: dict[int, list[list[float]]] = {d: [] for d in range(num_classes)}
    for x, y in zip(samples_x, samples_y):
        by_cls[y].append(x)

    balanced_x: list[list[float]] = []
    balanced_y: list[int] = []
    for d in range(num_classes):
        rows = by_cls[d]
        for row in rows:
            balanced_x.append(row)
            balanced_y.append(d)
        for _ in range(max_cnt - len(rows)):
            balanced_x.append(rng.choice(rows))
            balanced_y.append(d)

    from sklearn.neural_network import MLPClassifier  # noqa: PLC0415

    clf = MLPClassifier(
        hidden_layer_sizes=(args.hidden,),
        activation="relu",
        solver="adam",
        alpha=args.alpha,
        max_iter=args.max_iter,
        early_stopping=True,
        n_iter_no_change=25,
        validation_fraction=0.12,
        random_state=args.seed,
    )
    clf.fit(balanced_x, balanced_y)

    classes = [int(c) for c in clf.classes_]
    if classes != list(range(num_classes)):
        raise RuntimeError(f"Expected classes 0..{num_classes - 1}, got {classes}")

    layers = []
    n_layers = len(clf.coefs_)
    for idx in range(n_layers):
        # sklearn coefs_[i] has shape (in_dim, out_dim); MlpDigitClassifier stores [out_dim][in_dim]
        w_t = clf.coefs_[idx].T.tolist()
        b_list = clf.intercepts_[idx].tolist()
        layers.append(
            {
                "activation": "relu" if idx < n_layers - 1 else "linear",
                "weights": [[round(float(v), 6) for v in row] for row in w_t],
                "bias": [round(float(v), 6) for v in b_list],
            }
        )

    model = MlpDigitClassifier(layers, temperature=1.0)
    payload = model.to_dict()
    payload.update(
        {
            "schema": MLP_SCHEMA,
            "evidence_kind": "real",
            "split": "calibration",
            "unknown_policy": "unknown != 0",
            "source_truth": args.truth.name,
            "frames_scanned": used_frames,
            "raw_counts": {str(d): int(counts[d]) for d in range(num_classes)},
            "balanced_per_class": int(max_cnt),
            "hidden_width": int(args.hidden),
            "patch_dim": PATCH_DIM,
        }
    )

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, separators=(",", ":")) + "\n", encoding="utf-8")
    train_acc = float(clf.score(samples_x, samples_y))
    size_kb = args.out.stat().st_size / 1024.0
    print(
        json.dumps(
            {
                "out": str(args.out),
                "size_kb": round(size_kb, 1),
                "frames_scanned": used_frames,
                "raw_samples": len(samples_x),
                "balanced_samples": len(balanced_x),
                "raw_counts": {str(d): int(counts[d]) for d in range(num_classes)},
                "raw_patch_acc": round(train_acc, 5),
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
