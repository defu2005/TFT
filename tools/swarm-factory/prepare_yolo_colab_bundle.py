#!/usr/bin/env python3
"""Prepare a validated, segment-isolated YOLOv8 Colab training bundle."""
from __future__ import annotations

import argparse
import json
import math
import random
import shutil
from pathlib import Path
from typing import Any, Sequence

_SCHEMA = "tft.yolo.board_dataset.v1"
_CLASSES = ("self_board_unit", "opponent_board_unit", "bench_unit")


def _check_path(value: Any, label: str) -> Path:
    text = str(value)
    if "holdout-sealed" in text.lower():
        raise ValueError(f"{label} contains forbidden holdout-sealed reference")
    path = Path(text)
    if ".." in path.parts:
        raise ValueError(f"{label} cannot contain parent traversal ('..')")
    resolved = path.resolve()
    if "holdout-sealed" in str(resolved).lower():
        raise ValueError(f"{label} resolves through forbidden holdout-sealed reference")
    return path


def _segment_id(image_path: Path) -> str:
    parts = image_path.parts
    match_indices = [i for i, part in enumerate(parts) if part.startswith("match_chunks_")]
    if match_indices:
        return str(Path(*parts[: match_indices[-1] + 1]))
    chunk_indices = [i for i, part in enumerate(parts) if part.startswith("chunk_")]
    if chunk_indices:
        i = chunk_indices[-1]
        return str(Path(*parts[:i])) if i else image_path.parent.name
    return image_path.parent.parent.name or image_path.parent.name


def _count_boxes(label_path: Path) -> int:
    count = 0
    for line_number, line in enumerate(label_path.read_text(encoding="utf-8").splitlines(), 1):
        tokens = line.split()
        if not tokens:
            continue
        if len(tokens) != 5:
            raise ValueError(f"{label_path}:{line_number}: expected 5 YOLO tokens")
        try:
            class_id = int(tokens[0])
            coords = [float(token) for token in tokens[1:]]
        except ValueError as exc:
            raise ValueError(f"{label_path}:{line_number}: invalid class or coordinate") from exc
        if class_id not in {0, 1, 2}:
            raise ValueError(f"{label_path}:{line_number}: class_id must be 0, 1, or 2")
        xc, yc, width, height = coords
        if not all(math.isfinite(v) and 0.0 <= v <= 1.0 for v in coords) or width <= 0 or height <= 0:
            raise ValueError(f"{label_path}:{line_number}: bbox values must be finite in [0,1], with positive width and height")
        count += 1
    return count


def _write_train_script(path: Path) -> None:
    path.write_text('''#!/usr/bin/env python3
"""Train and export a YOLOv8 board detector."""
import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", default="data.yaml")
    parser.add_argument("--model", default="yolov8n.pt")
    parser.add_argument("--epochs", type=int, default=80)
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--evidence-kind", choices=("real", "synthetic", "unknown"), default="real")
    args = parser.parse_args()
    try:
        from ultralytics import YOLO
    except ImportError as exc:
        raise SystemExit("ultralytics is required; install it with `pip install ultralytics`.") from exc
    model = YOLO(args.model)
    results = model.train(data=args.data, epochs=args.epochs, imgsz=args.imgsz, batch=args.batch)
    data = Path(args.data)
    config = {}
    try:
        import yaml
        config = yaml.safe_load(data.read_text(encoding="utf-8")) or {}
    except (ImportError, OSError, ValueError):
        pass
    val_path = data.parent / str(config.get("val", "images/val"))
    metrics = {"evidence_kind": args.evidence_kind, "unknown_policy": "unknown != 0",
               "train": str(results), "validation": None, "onnx": None}
    if val_path.exists() and any(p.suffix.lower() in {".jpg", ".jpeg", ".png", ".bmp", ".webp"} for p in val_path.iterdir()):
        metrics["validation"] = str(model.val(data=args.data))
    export_result = model.export(format="onnx")
    metrics["onnx"] = str(export_result)
    Path("metrics.json").write_text(json.dumps(metrics, indent=2) + "\\n", encoding="utf-8")


if __name__ == "__main__":
    main()
''', encoding="utf-8")


def prepare_yolo_colab_bundle(
    manifest_path: str | Path,
    output_dir: str | Path,
    *,
    val_ratio: float = 0.2,
    seed: int = 42,
    evidence_kind: str = "real",
) -> dict[str, Any]:
    if evidence_kind not in {"real", "synthetic", "unknown"}:
        raise ValueError("evidence_kind must be real, synthetic, or unknown")
    try:
        ratio = float(val_ratio)
    except (TypeError, ValueError) as exc:
        raise ValueError("val_ratio must be finite and in [0.0, 0.5]") from exc
    if not math.isfinite(ratio) or not 0.0 <= ratio <= 0.5:
        raise ValueError("val_ratio must be finite and in [0.0, 0.5]")
    manifest_arg = _check_path(manifest_path, "manifest path")
    manifest = manifest_arg.resolve()
    out_arg = _check_path(output_dir, "output path")
    out = out_arg.resolve()
    payload = json.loads(manifest.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or payload.get("schema") != _SCHEMA:
        raise ValueError(f"manifest schema must be {_SCHEMA}")
    records = payload.get("records")
    if not isinstance(records, list):
        raise ValueError("manifest records must be a list")
    resolved_records = []
    for index, record in enumerate(records):
        if not isinstance(record, dict) or not record.get("image_path") or not record.get("label_path"):
            raise ValueError(f"record {index} must include image_path and label_path")
        image_rel = _check_path(record["image_path"], f"record {index} image_path")
        label_rel = _check_path(record["label_path"], f"record {index} label_path")
        image = image_rel if image_rel.is_absolute() else manifest.parent / image_rel
        label = label_rel if label_rel.is_absolute() else manifest.parent / label_rel
        image, label = image.resolve(), label.resolve()
        _check_path(image, f"record {index} resolved image path")
        _check_path(label, f"record {index} resolved label path")
        if not image.is_file():
            raise ValueError(f"referenced image does not exist: {image}")
        if not label.is_file():
            raise ValueError(f"referenced label does not exist: {label}")
        boxes = _count_boxes(label)
        resolved_records.append({"image": image, "label": label, "segment": _segment_id(image_rel), "boxes": boxes,
                                 "stem": str(record.get("stem") or image.stem)})
    segments = sorted({row["segment"] for row in resolved_records})
    shuffled = list(segments)
    random.Random(seed).shuffle(shuffled)
    warnings: list[str] = []
    if len(segments) >= 2 and ratio > 0:
        val_count = max(1, round(len(segments) * ratio))
        val_segments = set(shuffled[:val_count])
    else:
        val_segments = set()
        warnings.append("Validation split is empty because val_ratio is 0 or fewer than two segments are available.")
    train_segments = set(segments) - val_segments
    if train_segments & val_segments:
        raise AssertionError("segment leakage detected")

    output_records: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, row in enumerate(resolved_records):
        split = "val" if row["segment"] in val_segments else "train"
        stem = Path(row["stem"]).name
        candidate = stem
        suffix = 1
        while candidate in seen:
            candidate = f"{stem}_{index:06d}_{suffix}"
            suffix += 1
        stem = candidate
        seen.add(stem)
        image_name = stem + row["image"].suffix
        image_dest = out / "images" / split / image_name
        label_dest = out / "labels" / split / f"{stem}.txt"
        image_dest.parent.mkdir(parents=True, exist_ok=True)
        label_dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(row["image"], image_dest)
        shutil.copy2(row["label"], label_dest)
        output_records.append({**row, "split": split, "stem": stem})
    (out / "data.yaml").write_text(
        "path: .\ntrain: images/train\nval: images/val\nnc: 3\nnames:\n"
        f"  0: {_CLASSES[0]}\n  1: {_CLASSES[1]}\n  2: {_CLASSES[2]}\n", encoding="utf-8")
    train_rows = [r for r in output_records if r["split"] == "train"]
    val_rows = [r for r in output_records if r["split"] == "val"]
    result: dict[str, Any] = {
        "schema": "tft.yolo.colab_bundle.v1", "evidence_kind": evidence_kind,
        "unknown_policy": "unknown != 0", "val_ratio": ratio, "seed": seed,
        "train_frames": len(train_rows), "val_frames": len(val_rows),
        "train_boxes": sum(r["boxes"] for r in train_rows), "val_boxes": sum(r["boxes"] for r in val_rows),
        "train_segments": sorted(train_segments), "val_segments": sorted(val_segments),
        "leakage_check_passed": not bool(train_segments & val_segments), "warnings": warnings,
    }
    (out / "bundle_manifest.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    _write_train_script(out / "train_yolov8_board.py")
    return result


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--val-ratio", type=float, default=0.2)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--evidence-kind", choices=("real", "synthetic", "unknown"), default="real")
    args = parser.parse_args(argv)
    result = prepare_yolo_colab_bundle(args.manifest, args.output_dir, val_ratio=args.val_ratio,
                                       seed=args.seed, evidence_kind=args.evidence_kind)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

