#!/usr/bin/env python3
"""Benchmark zero-Tesseract LocalHudVisionReader latency and calibration accuracy."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from unittest import mock
from PIL import Image

PKG_ROOT = Path(__file__).resolve().parents[1]
if str(PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(PKG_ROOT))

from tft_local_vision.digit_reader import LocalHudVisionReader  # noqa: E402


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, int(round((pct / 100.0) * (len(sorted_vals) - 1)))))
    return sorted_vals[idx]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark LocalHudVisionReader on calibration truth JSON.")
    parser.add_argument("--truth", type=Path, required=True)
    parser.add_argument("--min-score", type=float, default=0.62)
    parser.add_argument("--min-margin", type=float, default=0.03)
    args = parser.parse_args(argv)

    truth = json.loads(args.truth.read_text(encoding="utf-8"))
    reader = LocalHudVisionReader(min_digit_score=args.min_score, min_margin=args.min_margin)

    # Pre-load frames into memory so benchmark isolates pure Vision inference latency (not disk PNG decode).
    frames: list[tuple[str, dict, Image.Image]] = []
    missing_paths: list[str] = []
    for fname, meta in sorted(truth.items()):
        img_path = Path(meta["image_path"])
        if not img_path.is_file():
            missing_paths.append(str(img_path))
            continue
        with Image.open(img_path) as im:
            frames.append((fname, meta, im.convert("RGB")))
    if missing_paths:
        raise FileNotFoundError(f"Missing {len(missing_paths)} calibration image(s), first={missing_paths[0]}")
    if not frames:
        raise RuntimeError(f"No calibration frames loaded from {args.truth}")

    latencies: list[float] = []
    pos_total = pos_ok = neg_total = neg_ok = wrong_count = abstain_count = coercions = 0

    def _forbid_subprocess(*_a, **_kw):
        raise AssertionError("Zero-Tesseract violation: subprocess called during LocalHudVisionReader benchmark!")

    with mock.patch("subprocess.run", side_effect=_forbid_subprocess), mock.patch("subprocess.Popen", side_effect=_forbid_subprocess):
        # Warmup once
        if frames:
            reader.read(frames[0][2])

        for fname, meta, im in frames:
            res = reader.read(im)
            assert res["backend"] == "local-vision"
            latencies.append(float(res["latencyMs"]))
            exp_hud = bool(meta.get("hud_visible"))
            exp_g = meta.get("gold")
            exp_l = meta.get("level")
            pg = res.get("gold")
            pl = res.get("level")

            if not exp_hud:
                neg_total += 1
                if pg is None and pl is None and not res.get("hudDetected"):
                    neg_ok += 1
                else:
                    coercions += 1
            else:
                pos_total += 1
                if pg == exp_g and pl == exp_l:
                    pos_ok += 1
                elif (exp_g is None and pg is not None) or (exp_l is None and pl is not None):
                    coercions += 1
                elif (pg is not None and pg != exp_g) or (pl is not None and pl != exp_l):
                    wrong_count += 1
                else:
                    abstain_count += 1

    sorted_lat = sorted(latencies)
    pos_rate = (pos_ok / pos_total) if pos_total else 0.0
    neg_rate = (neg_ok / neg_total) if neg_total else 1.0
    bal_acc = 0.5 * (pos_rate + neg_rate)
    print(
        f"LOCAL_VISION_BENCH | frames={len(frames)} | "
        f"p50_ms={_percentile(sorted_lat, 50):.2f} | "
        f"p95_ms={_percentile(sorted_lat, 95):.2f} | "
        f"p99_ms={_percentile(sorted_lat, 99):.2f} | "
        f"pos_ok={pos_ok}/{pos_total} | neg_ok={neg_ok}/{neg_total} | "
        f"bal_acc={bal_acc:.3f} | wrong={wrong_count} | abstain={abstain_count} | coercions={coercions}"
    )
    return 0 if coercions == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
