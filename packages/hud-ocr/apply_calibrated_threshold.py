#!/usr/bin/env python3
"""Validate Colab Set 19 OCR checkpoints and emit/resolve runtime confidence thresholds."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from typing import Any

DEFAULT_CONFIDENCE_THRESHOLD = 60
CKPT_FILE_RE = re.compile(r"^ckpt-batch-(\d+)\.json$")
THRESHOLD_SCHEMA = "tft.hud_ocr.threshold.v1"
DEFAULT_THRESHOLD_CONFIG_PATH = (
    Path(__file__).resolve().parents[2] / "manifests" / "evidence" / "set19-ocr-threshold.v1.json"
)


@dataclass(frozen=True)
class ThresholdResolution:
    threshold: int
    source: str
    checkpoint_path: Path | None
    fallback_reason: str | None
    processed_entries: int | None
    total_entries: int | None
    labeled_entries: int | None
    balanced_accuracy: float | None = None


def _validate_default_threshold(default_threshold: int) -> int:
    if type(default_threshold) is not int or not 1 <= default_threshold <= 100:
        raise ValueError("default_threshold must be an integer in [1, 100] (unknown != 0).")
    return default_threshold


def _checkpoint_batch_number(path: Path) -> int | None:
    if not path.is_file():
        return None
    match = CKPT_FILE_RE.fullmatch(path.name)
    return int(match.group(1)) if match else None


def discover_latest_checkpoint(checkpoint_dir: Path) -> Path | None:
    """Find the most recent/highest ckpt-batch-<N>.json across root and set19-* subdirs."""
    if not checkpoint_dir.is_dir():
        return None

    candidates: list[tuple[int, int, str, Path]] = []
    for entry in sorted(checkpoint_dir.iterdir()):
        if (batch := _checkpoint_batch_number(entry)) is not None:
            candidates.append((entry.stat().st_mtime_ns, batch, entry.name, entry))
            continue
        if not entry.is_dir() or not entry.name.startswith("set19-"):
            continue
        run_files = [
            (sub_batch, child)
            for child in entry.iterdir()
            if (sub_batch := _checkpoint_batch_number(child)) is not None
        ]
        if not run_files:
            continue
        best_batch, best_file = max(run_files, key=lambda pair: (pair[0], pair[1].name))
        latest_mtime = max(entry.stat().st_mtime_ns, best_file.stat().st_mtime_ns)
        candidates.append((latest_mtime, best_batch, best_file.name, best_file))
    if not candidates:
        return None
    return max(candidates)[3]


def _validate_metrics_and_threshold(
    total_entries: object,
    processed_entries: object,
    labeled_entries: object,
    bal_acc: object,
    threshold: object,
    *,
    require_complete: bool = True,
    allow_zero_threshold: bool = False,
) -> tuple[int | None, str | None, dict[str, Any]]:
    if (
        type(total_entries) is not int
        or type(processed_entries) is not int
        or type(labeled_entries) is not int
        or total_entries < 0
        or not 0 <= processed_entries <= total_entries
        or not 0 <= labeled_entries <= processed_entries
    ):
        return None, "schema_invalid", {}

    if bal_acc is not None:
        if type(bal_acc) not in (int, float) or isinstance(bal_acc, bool):
            return None, "schema_invalid", {}
        try:
            bal_acc = float(bal_acc)
        except OverflowError:
            return None, "schema_invalid", {}
        if not math.isfinite(bal_acc) or not 0.0 <= bal_acc <= 1.0:
            return None, "schema_invalid", {}

    meta = {
        "processed_entries": processed_entries,
        "total_entries": total_entries,
        "labeled_entries": labeled_entries,
        "balanced_accuracy": bal_acc,
    }

    if require_complete and (total_entries == 0 or processed_entries != total_entries or labeled_entries == 0):
        return None, "incomplete_checkpoint", meta

    if threshold is None:
        return None, "null_threshold", meta
    if type(threshold) is not int or not 0 <= threshold <= 100:
        return None, "schema_invalid", meta
    if threshold == 0 and not allow_zero_threshold:
        return None, "zero_threshold_rejected", meta
    return threshold, None, meta


def validate_checkpoint_payload(
    payload: object,
    *,
    require_complete: bool = True,
    allow_zero_threshold: bool = False,
) -> tuple[int | None, str | None, dict[str, Any]]:
    """Validate checkpoint JSON strictly using exact int type checks (unknown != 0)."""
    if not isinstance(payload, dict):
        return None, "schema_invalid", {}
    metrics = payload.get("metrics")
    if not isinstance(metrics, dict):
        return None, "schema_invalid", {}

    for kind_source in (payload.get("evidence_kind"), metrics.get("evidence_kind")):
        if kind_source is not None and kind_source != "real":
            return None, "synthetic_or_non_real_rejected", {}

    return _validate_metrics_and_threshold(
        metrics.get("total_entries"),
        metrics.get("processed_entries"),
        metrics.get("labeled_entries"),
        metrics.get("balanced_accuracy"),
        metrics.get("confidence_threshold"),
        require_complete=require_complete,
        allow_zero_threshold=allow_zero_threshold,
    )


def validate_threshold_config_payload(
    payload: object,
    *,
    require_complete: bool = True,
) -> tuple[int | None, str | None, dict[str, Any]]:
    """Validate exported runtime threshold config (`tft.hud_ocr.threshold.v1`) strictly."""
    if not isinstance(payload, dict):
        return None, "schema_invalid", {}
    if payload.get("schema") != THRESHOLD_SCHEMA or payload.get("unknown_policy") != "unknown != 0":
        return None, "schema_invalid", {}
    if payload.get("evidence_kind") != "real":
        return None, "synthetic_or_non_real_rejected", {}
    if payload.get("source") not in ("checkpoint", "threshold_config") or payload.get("fallback_reason") is not None:
        return None, "uncalibrated_config_rejected", {}

    return _validate_metrics_and_threshold(
        payload.get("total_entries"),
        payload.get("processed_entries"),
        payload.get("labeled_entries"),
        payload.get("balanced_accuracy"),
        payload.get("threshold"),
        require_complete=require_complete,
        allow_zero_threshold=False,
    )


def load_set19_confidence_threshold(
    checkpoint_dir: Path | None = None,
    *,
    checkpoint_file: Path | None = None,
    threshold_config: Path | None = None,
    default_threshold: int = DEFAULT_CONFIDENCE_THRESHOLD,
    require_complete: bool = True,
    allow_zero_threshold: bool = False,
) -> ThresholdResolution:
    """Resolve calibrated threshold from Drive checkpoint or exported runtime config, falling back safely."""
    default = _validate_default_threshold(default_threshold)
    selected_sources = sum(item is not None for item in (checkpoint_dir, checkpoint_file, threshold_config))
    if selected_sources > 1:
        raise ValueError("Specify at most one of checkpoint_dir, checkpoint_file, or threshold_config.")

    is_config_mode = threshold_config is not None
    if is_config_mode and allow_zero_threshold:
        raise ValueError("allow_zero_threshold cannot be used with threshold_config.")
    target: Path | None
    if is_config_mode:
        target = threshold_config if threshold_config.is_file() else None
    elif checkpoint_file is not None:
        target = checkpoint_file if checkpoint_file.is_file() else None
    elif checkpoint_dir is not None:
        target = discover_latest_checkpoint(checkpoint_dir)
    else:
        target = None

    if target is None:
        return ThresholdResolution(
            threshold=default,
            source="default_fallback",
            checkpoint_path=None,
            fallback_reason="config_missing" if is_config_mode else "checkpoint_missing",
            processed_entries=None,
            total_entries=None,
            labeled_entries=None,
            balanced_accuracy=None,
        )

    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return ThresholdResolution(
            threshold=default,
            source="default_fallback",
            checkpoint_path=target,
            fallback_reason="schema_invalid",
            processed_entries=None,
            total_entries=None,
            labeled_entries=None,
            balanced_accuracy=None,
        )

    if is_config_mode:
        threshold, fallback_reason, meta = validate_threshold_config_payload(
            payload,
            require_complete=require_complete,
        )
    else:
        threshold, fallback_reason, meta = validate_checkpoint_payload(
            payload,
            require_complete=require_complete,
            allow_zero_threshold=allow_zero_threshold,
        )
    if threshold is None:
        return ThresholdResolution(
            threshold=default,
            source="default_fallback",
            checkpoint_path=target,
            fallback_reason=fallback_reason or "schema_invalid",
            processed_entries=meta.get("processed_entries"),
            total_entries=meta.get("total_entries"),
            labeled_entries=meta.get("labeled_entries"),
            balanced_accuracy=meta.get("balanced_accuracy"),
        )

    return ThresholdResolution(
        threshold=threshold,
        source="threshold_config" if is_config_mode else "checkpoint",
        checkpoint_path=target,
        fallback_reason=None,
        processed_entries=meta["processed_entries"],
        total_entries=meta["total_entries"],
        labeled_entries=meta["labeled_entries"],
        balanced_accuracy=meta.get("balanced_accuracy"),
    )


def accept_ocr_prediction(confidence: float | int | None, resolution: ThresholdResolution) -> bool:
    """Return True only when confidence is finite in [0, 100] and >= active threshold."""
    if isinstance(confidence, bool) or type(confidence) not in (int, float):
        return False
    if isinstance(confidence, float) and not math.isfinite(confidence):
        return False
    if not 0 <= confidence <= 100:
        return False
    return confidence >= resolution.threshold


def export_runtime_threshold_config(resolution: ThresholdResolution, out_path: Path) -> dict[str, Any]:
    """Atomically write validated runtime OCR confidence threshold config JSON."""
    if not out_path.name:
        raise ValueError("out_path must reference a file path.")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc = {
        "schema": THRESHOLD_SCHEMA,
        "evidence_kind": "real" if resolution.source in ("checkpoint", "threshold_config") else None,
        "unknown_policy": "unknown != 0",
        "threshold": resolution.threshold,
        "source": resolution.source,
        "fallback_reason": resolution.fallback_reason,
        "checkpoint_file": resolution.checkpoint_path.name if resolution.checkpoint_path else None,
        "processed_entries": resolution.processed_entries,
        "total_entries": resolution.total_entries,
        "labeled_entries": resolution.labeled_entries,
        "balanced_accuracy": resolution.balanced_accuracy,
    }
    with TemporaryDirectory(dir=out_path.parent) as tmp_dir:
        tmp_file = Path(tmp_dir) / out_path.name
        tmp_file.write_text(json.dumps(doc, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        os.replace(tmp_file, out_path)
    return doc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint-dir", type=Path, help="Drive checkpoints/ directory or single set19-* run dir")
    parser.add_argument("--checkpoint-file", type=Path, help="Specific ckpt-batch-<N>.json file")
    parser.add_argument("--threshold-config", type=Path, help="Validated tft.hud_ocr.threshold.v1 JSON file")
    parser.add_argument("--default-threshold", type=int, default=DEFAULT_CONFIDENCE_THRESHOLD)
    parser.add_argument("--allow-partial", action="store_true", help="Allow incomplete checkpoint fallback override")
    parser.add_argument("--allow-zero-threshold", action="store_true")
    parser.add_argument("--out", type=Path, help="Optional output runtime threshold JSON path")
    args = parser.parse_args(argv)

    try:
        resolution = load_set19_confidence_threshold(
            checkpoint_dir=args.checkpoint_dir,
            checkpoint_file=args.checkpoint_file,
            threshold_config=args.threshold_config,
            default_threshold=args.default_threshold,
            require_complete=not args.allow_partial,
            allow_zero_threshold=args.allow_zero_threshold,
        )
        if args.out is not None:
            doc = export_runtime_threshold_config(resolution, args.out)
        else:
            doc = {
                "schema": THRESHOLD_SCHEMA,
                "threshold": resolution.threshold,
                "source": resolution.source,
                "fallback_reason": resolution.fallback_reason,
                "checkpoint_file": resolution.checkpoint_path.name if resolution.checkpoint_path else None,
            }
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(doc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
