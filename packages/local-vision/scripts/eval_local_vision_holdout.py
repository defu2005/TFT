#!/usr/bin/env python3
"""Read-only blind holdout Gate G1 evaluator for zero-Tesseract LocalHudVisionReader."""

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
from tft_local_vision.onnx_digit_model import load_digit_model_from_path  # noqa: E402

DEFAULT_MODEL = PKG_ROOT / "tft_local_vision" / "models" / "set19-digits-v1.json"


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, int(round((pct / 100.0) * (len(sorted_vals) - 1)))))
    return sorted_vals[idx]


def _normalize_truth_entries(raw: object) -> list[tuple[str, dict]]:
    if isinstance(raw, dict):
        if isinstance(raw.get("frames"), list):
            return [(str(item.get("id") or f"frame_{i}"), item) for i, item in enumerate(raw["frames"])]
        if isinstance(raw.get("entries"), list):
            return [(str(item.get("id") or f"entry_{i}"), item) for i, item in enumerate(raw["entries"])]
        return sorted((str(k), v) for k, v in raw.items() if isinstance(v, dict))
    if isinstance(raw, list):
        return [(str(item.get("id") or f"item_{i}"), item) for i, item in enumerate(raw) if isinstance(item, dict)]
    raise ValueError("Unsupported holdout truth JSON structure")


def _resolve_image_path(meta: dict, truth_dir: Path) -> Path:
    raw_path = meta.get("image_path") or meta.get("path")
    if not raw_path:
        raise ValueError(f"Truth entry missing image_path: {meta!r}")
    candidate = Path(str(raw_path))
    if candidate.is_file():
        return candidate
    rel = truth_dir / candidate
    if rel.is_file():
        return rel
    raise FileNotFoundError(f"Missing evaluation image: {raw_path}")


def evaluate_holdout(
    truth_path: Path | str,
    *,
    model_path: Path | str | None = None,
    split: str = "holdout-sealed",
    evidence_kind: str = "real",
    min_samples: int = 50,
    min_accuracy: float = 0.90,
    max_p95_ms: float = 15.0,
    receipt_out: Path | str | None = None,
    reader: LocalHudVisionReader | None = None,
    pipeline: object | None = None,
) -> dict:
    """Evaluate LocalHudVisionReader on a truth manifest and emit a Gate G1 receipt."""
    if evidence_kind not in ("real", "synthetic"):
        raise ValueError(f"evidence_kind must be 'real' or 'synthetic', got {evidence_kind!r}")

    t_path = Path(truth_path)
    if not t_path.is_file():
        raise FileNotFoundError(f"Truth file does not exist: {t_path}")

    raw_truth = json.loads(t_path.read_text(encoding="utf-8"))
    entries = _normalize_truth_entries(raw_truth)
    frames: list[tuple[str, dict, Image.Image]] = []
    for key, meta in entries:
        img_path = _resolve_image_path(meta, t_path.parent)
        with Image.open(img_path) as im:
            frames.append((key, meta, im.convert("RGB")))

    if not frames:
        raise RuntimeError(f"No evaluation frames loaded from {t_path}")

    eval_reader = reader
    if eval_reader is None and pipeline is None:
        m_path = Path(model_path) if model_path is not None else DEFAULT_MODEL
        eval_reader = LocalHudVisionReader(model=load_digit_model_from_path(m_path))

    latencies: list[float] = []
    correct_count = 0
    unknown_coercion = 0
    hp_total = hp_correct = 0
    stage_total = stage_correct = 0
    shop_price_total = shop_price_correct = 0

    def _forbid_subprocess(*_args, **_kwargs):
        raise RuntimeError("Zero-Tesseract violation: subprocess invoked")

    with (
        mock.patch("subprocess.run", side_effect=_forbid_subprocess),
        mock.patch("subprocess.Popen", side_effect=_forbid_subprocess),
    ):
        if pipeline is not None:
            pipeline.reset()
            pipeline.process_frame(frames[0][2])  # Warmup outside timing list
        else:
            eval_reader.read(frames[0][2])  # Warmup outside timing list
        for _key, meta, im in frames:
            if pipeline is not None:
                pipeline.reset()
                res = pipeline.process_frame(im)
                latencies.append(float(res.get("latency_ms", res.get("latencyMs", 0.0))))
            else:
                res = eval_reader.read(im)
                latencies.append(float(res.get("latencyMs", 0.0)))
            exp_hud = bool(meta.get("hud_visible"))
            exp_g = meta.get("gold")
            exp_l = meta.get("level")
            pg = res.get("gold")
            pl = res.get("level")
            php = res.get("hp")
            pstage = res.get("stage")
            pshop = list(res.get("shopPrices") or [])
            det = bool(res.get("hudDetected"))

            if not exp_hud:
                extra_non_null = (
                    ("hp" in meta and php is not None)
                    or ("stage" in meta and pstage is not None)
                    or ("shop_prices" in meta and any(p is not None for p in pshop))
                )
                if pg is None and pl is None and not det and not extra_non_null:
                    correct_count += 1
                else:
                    unknown_coercion += 1
            else:
                if (exp_g is None and pg is not None) or (exp_l is None and pl is not None):
                    unknown_coercion += 1
                elif (
                    exp_g is None
                    and exp_l is None
                    and det
                    and meta.get("hp") is None
                    and meta.get("stage") is None
                    and not (
                        isinstance(meta.get("shop_prices"), list)
                        and any(p is not None for p in meta["shop_prices"])
                    )
                ):
                    unknown_coercion += 1
                elif pg == exp_g and pl == exp_l:
                    correct_count += 1

                if "hp" in meta:
                    hp_total += 1
                    if meta["hp"] is None and php is not None:
                        unknown_coercion += 1
                    elif php == meta["hp"]:
                        hp_correct += 1

                if "stage" in meta:
                    stage_total += 1
                    if meta["stage"] is None and pstage is not None:
                        unknown_coercion += 1
                    elif pstage == meta["stage"]:
                        stage_correct += 1

                if "shop_prices" in meta and isinstance(meta["shop_prices"], list):
                    for idx, exp_p in enumerate(meta["shop_prices"]):
                        pred_p = pshop[idx] if idx < len(pshop) else None
                        shop_price_total += 1
                        if exp_p is None and pred_p is not None:
                            unknown_coercion += 1
                        elif pred_p == exp_p:
                            shop_price_correct += 1

    sample_count = len(frames)
    accuracy = round(correct_count / sample_count, 5)
    sorted_lat = sorted(latencies)
    p50_ms = round(_percentile(sorted_lat, 50.0), 3)
    p95_ms = round(_percentile(sorted_lat, 95.0), 3)
    p99_ms = round(_percentile(sorted_lat, 99.0), 3)

    passed = (
        sample_count >= int(min_samples)
        and accuracy >= float(min_accuracy)
        and unknown_coercion == 0
        and p95_ms < float(max_p95_ms)
    )
    receipt = {
        "gate": "G1",
        "decision": "PASS" if passed else "FAIL",
        "evidence_kind": evidence_kind,
        "split": split,
        "sample_count": sample_count,
        "prediction_count": len(latencies),
        "correct_count": correct_count,
        "accuracy": accuracy,
        "unknown_coercion": unknown_coercion,
        "min_samples": int(min_samples),
        "min_accuracy": float(min_accuracy),
        "max_unknown_coercion": 0.0,
        "p50_ms": p50_ms,
        "p95_ms": p95_ms,
        "p99_ms": p99_ms,
        "max_p95_ms": float(max_p95_ms),
        "zero_subprocess_verified": True,
    }
    if hp_total > 0:
        receipt["hp_sample_count"] = hp_total
        receipt["hp_accuracy"] = round(hp_correct / hp_total, 5)
    if stage_total > 0:
        receipt["stage_sample_count"] = stage_total
        receipt["stage_accuracy"] = round(stage_correct / stage_total, 5)
    if shop_price_total > 0:
        receipt["shop_price_slot_count"] = shop_price_total
        receipt["shop_price_accuracy"] = round(shop_price_correct / shop_price_total, 5)
    if receipt_out is not None:
        out_path = Path(receipt_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    return receipt


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate zero-Tesseract LocalHudVisionReader against holdout truth.")
    parser.add_argument("--truth", type=Path, required=True)
    parser.add_argument("--model", type=Path, default=None)
    parser.add_argument("--split", type=str, default="holdout-sealed")
    parser.add_argument("--evidence-kind", choices=("real", "synthetic"), default="real")
    parser.add_argument("--min-samples", type=int, default=50)
    parser.add_argument("--min-accuracy", type=float, default=0.90)
    parser.add_argument("--max-p95-ms", type=float, default=15.0)
    parser.add_argument("--receipt-out", type=Path, default=None)
    args = parser.parse_args(argv)

    receipt = evaluate_holdout(
        args.truth,
        model_path=args.model,
        split=args.split,
        evidence_kind=args.evidence_kind,
        min_samples=args.min_samples,
        min_accuracy=args.min_accuracy,
        max_p95_ms=args.max_p95_ms,
        receipt_out=args.receipt_out,
    )
    print(json.dumps(receipt, indent=2))
    return 0 if receipt["decision"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
