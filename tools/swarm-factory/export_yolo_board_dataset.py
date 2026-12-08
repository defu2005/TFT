#!/usr/bin/env python3
"""Export board and bench unit boxes as a small Ultralytics YOLO dataset."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any, Mapping, Sequence

YOLO_BOARD_CLASSES = ("self_board_unit", "opponent_board_unit", "bench_unit")
_SEALED_RE = re.compile(r"holdout[-_]sealed", re.IGNORECASE)
_IMAGE_KEYS = ("image_path", "frame_path", "path", "image", "filename")


def _reject_sealed(value: Any, label: str = "input") -> None:
    if isinstance(value, Mapping):
        for key, item in value.items():
            _reject_sealed(key, label)
            _reject_sealed(item, label)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _reject_sealed(item, label)
    elif value is not None and _SEALED_RE.search(str(value)):
        raise ValueError(f"{label} contains forbidden holdout-sealed reference")


def _reject_sealed_path(path: Path, label: str) -> None:
    _reject_sealed(str(path), label)
    try:
        resolved = path.resolve()
    except OSError:
        resolved = path
    _reject_sealed(str(resolved), label)


def _frames_from_payload(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    summary = payload.get("summary")
    if isinstance(summary, Mapping) and isinstance(summary.get("consensus_frames"), list):
        value = summary["consensus_frames"]
    elif isinstance(payload.get("consensus_frames"), list):
        value = payload["consensus_frames"]
    elif isinstance(payload.get("frames"), list):
        value = payload["frames"]
    else:
        segments = _active_segments(payload)
        frames: list[dict[str, Any]] = []
        if isinstance(segments, list):
            for segment in segments:
                if not isinstance(segment, Mapping):
                    continue
                manifest = segment.get("manifest_path")
                for frame in segment.get("frames", []) if isinstance(segment.get("frames"), list) else []:
                    if isinstance(frame, Mapping):
                        item = dict(frame)
                        if manifest is not None:
                            item["_manifest_path"] = manifest
                        frames.append(item)
        return frames
    return [dict(frame) for frame in value if isinstance(frame, Mapping)]


def _active_segments(payload: Mapping[str, Any]) -> Any:
    active = payload.get("active_learning")
    v2 = active.get("v2") if isinstance(active, Mapping) else None
    batch = v2.get("batch") if isinstance(v2, Mapping) and isinstance(v2.get("batch"), Mapping) else v2
    if isinstance(batch, Mapping) and isinstance(batch.get("segments"), list):
        return batch["segments"]
    return payload.get("segments")


def _iter_manifest_frames(data: Any) -> list[dict[str, Any]]:
    if not isinstance(data, Mapping):
        return []
    frames: list[dict[str, Any]] = []
    direct = data.get("frames")
    if isinstance(direct, list):
        frames.extend(dict(item) for item in direct if isinstance(item, Mapping))
    chunks = data.get("chunks")
    if isinstance(chunks, list):
        for chunk in chunks:
            if isinstance(chunk, Mapping) and isinstance(chunk.get("frames"), list):
                frames.extend(dict(item) for item in chunk["frames"] if isinstance(item, Mapping))
    return frames


def _frame_key(frame: Mapping[str, Any]) -> tuple[str, Any] | None:
    idx = frame.get("global_idx")
    if isinstance(idx, int) and not isinstance(idx, bool):
        return ("global_idx", idx)
    t_sec = frame.get("t_sec")
    if isinstance(t_sec, (int, float)) and not isinstance(t_sec, bool) and math.isfinite(float(t_sec)):
        return ("t_sec", float(t_sec))
    return None


def _image_metadata(frame: Mapping[str, Any], manifest_frames: list[dict[str, Any]]) -> tuple[str | None, Path | None]:
    metadata: Mapping[str, Any] = frame
    key = _frame_key(frame)
    matches: list[dict[str, Any]] = []
    if key is not None:
        matches = [c for c in manifest_frames if _frame_key(c) == key]
    if not matches and "t_sec" in frame:
        t_sec = frame.get("t_sec")
        if isinstance(t_sec, (int, float)) and not isinstance(t_sec, bool) and math.isfinite(float(t_sec)):
            matches = [
                c for c in manifest_frames
                if isinstance(c.get("t_sec"), (int, float)) and not isinstance(c.get("t_sec"), bool) and float(c.get("t_sec")) == float(t_sec)
            ]
    if len(matches) == 1:
        metadata = {**matches[0], **frame}
    elif len(matches) > 1:
        t_sec = frame.get("t_sec")
        by_t = [c for c in matches if c.get("t_sec") == t_sec]
        if len(by_t) == 1:
            metadata = {**by_t[0], **frame}
    image_value = next((metadata.get(k) for k in _IMAGE_KEYS if metadata.get(k) is not None), None)
    if image_value is None:
        return None, None
    image_text = str(image_value)
    _reject_sealed(image_text, "frame image path")
    image_path = Path(image_text)
    if ".." in image_path.parts:
        raise ValueError("frame image path cannot contain parent traversal ('..')")
    if not image_path.is_absolute():
        manifest_value = frame.get("_manifest_path")
        if manifest_value is not None:
            image_path = Path(str(manifest_value)).parent / image_path
    _reject_sealed_path(image_path, "frame image path")
    return image_text, image_path


def _valid_bbox(value: Any) -> tuple[float, float, float, float] | None:
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        return None
    coords: list[float] = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            return None
        number = float(item)
        if not math.isfinite(number):
            return None
        coords.append(number)
    x1, y1, x2, y2 = coords
    if not (0.0 <= x1 < x2 <= 1.0 and 0.0 <= y1 < y2 <= 1.0):
        return None
    return x1, y1, x2, y2


def _is_named(unit: Mapping[str, Any]) -> bool:
    name = unit.get("champion")
    return isinstance(name, str) and bool(name.strip())


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def export_yolo_dataset(
    vod_inputs: Sequence[Mapping[str, Any] | str | Path],
    output_dir: str | Path,
    *,
    evidence_kind: str = "real",
    include_empty_frames: bool = False,
) -> dict[str, Any]:
    """Write labels, dataset config, and an export audit manifest."""
    if evidence_kind not in {"real", "synthetic", "unknown"}:
        raise ValueError("evidence_kind must be real, synthetic, or unknown")
    out = Path(output_dir)
    _reject_sealed_path(out, "output path")

    payloads: list[tuple[Mapping[str, Any], Path | None]] = []
    for source in vod_inputs:
        if isinstance(source, (str, Path)):
            source_path = Path(source)
            _reject_sealed_path(source_path, "input path")
            data = json.loads(source_path.read_text(encoding="utf-8"))
            _reject_sealed(data, "input manifest")
            if not isinstance(data, Mapping):
                raise ValueError("each input JSON must contain an object")
            payloads.append((data, source_path.parent))
        elif isinstance(source, Mapping):
            _reject_sealed(source, "input manifest")
            payloads.append((source, None))
        else:
            raise TypeError("vod_inputs items must be mappings or paths")
    out.mkdir(parents=True, exist_ok=True)

    class_counts = {str(i): 0 for i in range(len(YOLO_BOARD_CLASSES))}
    records: list[dict[str, Any]] = []
    skipped_missing_bbox = 0
    total_boxes = 0
    named_unit_boxes = 0
    unnamed_unit_boxes = 0
    used_stems: set[str] = set()

    for payload, base_dir in payloads:
        input_frames = _frames_from_payload(payload)
        manifest_paths: list[Any] = []
        if payload.get("manifest_path") is not None:
            manifest_paths.append(payload.get("manifest_path"))
        segments = _active_segments(payload)
        if isinstance(segments, list):
            manifest_paths.extend(seg.get("manifest_path") for seg in segments if isinstance(seg, Mapping) and seg.get("manifest_path") is not None)
        manifest_by_path: dict[str, list[dict[str, Any]]] = {}
        for raw_manifest in manifest_paths:
            _reject_sealed(raw_manifest, "manifest path")
            manifest_path = Path(str(raw_manifest))
            if not manifest_path.is_absolute() and base_dir is not None:
                manifest_path = base_dir / manifest_path
            _reject_sealed_path(manifest_path, "manifest path")
            manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
            _reject_sealed(manifest_data, "manifest")
            manifest_by_path[str(raw_manifest)] = _iter_manifest_frames(manifest_data)

        for frame_index, frame in enumerate(input_frames):
            _reject_sealed(frame, "frame")
            manifest_raw = frame.get("_manifest_path", payload.get("manifest_path"))
            candidates = manifest_by_path.get(str(manifest_raw), []) if manifest_raw is not None else []
            image_text, image_path = _image_metadata(frame, candidates)
            if image_path is not None and not image_path.is_absolute() and base_dir is not None and manifest_raw is None:
                image_path = base_dir / image_path
            _reject_sealed(image_text, "frame image path")
            _reject_sealed_path(image_path, "frame image path") if image_path is not None else None
            labels: list[str] = []
            for field, fallback_class in (("board_units", 1), ("bench_units", 2)):
                units = frame.get(field)
                if not isinstance(units, list):
                    continue
                for unit in units:
                    if not isinstance(unit, Mapping):
                        continue
                    bbox = _valid_bbox(unit.get("bbox_norm"))
                    if bbox is None:
                        skipped_missing_bbox += 1
                        continue
                    class_id = fallback_class
                    if field == "board_units" and unit.get("owner") == "self":
                        class_id = 0
                    elif field == "board_units" and unit.get("owner") == "opponent":
                        class_id = 1
                    x1, y1, x2, y2 = bbox
                    cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
                    width, height = x2 - x1, y2 - y1
                    labels.append(f"{class_id} {cx:.6f} {cy:.6f} {width:.6f} {height:.6f}")
                    class_counts[str(class_id)] += 1
                    total_boxes += 1
                    if _is_named(unit):
                        named_unit_boxes += 1
                    else:
                        unnamed_unit_boxes += 1
            if not labels and not include_empty_frames:
                continue
            source_name = Path(image_text).name if image_text else f"frame_{frame_index:06d}"
            stem = Path(source_name).stem or f"frame_{frame_index:06d}"
            if stem in used_stems:
                suffix = hashlib.sha256(f"{len(records)}:{source_name}".encode("utf-8")).hexdigest()[:8]
                stem = f"{stem}_{suffix}"
            used_stems.add(stem)
            label_path = out / "labels" / f"{stem}.txt"
            _write_text(label_path, "\n".join(labels) + ("\n" if labels else ""))
            records.append({
                "stem": stem,
                "image_path": image_text,
                "label_path": str(Path("labels") / f"{stem}.txt"),
                "global_idx": frame.get("global_idx"),
                "t_sec": frame.get("t_sec"),
                "boxes": len(labels),
            })

    dataset_yaml = (
        "path: .\ntrain: images\nval: images\nnc: 3\nnames:\n"
        f"  0: {YOLO_BOARD_CLASSES[0]}\n  1: {YOLO_BOARD_CLASSES[1]}\n  2: {YOLO_BOARD_CLASSES[2]}\n"
    )
    _write_text(out / "dataset.yaml", dataset_yaml)
    result = {
        "schema": "tft.yolo.board_dataset.v1",
        "evidence_kind": evidence_kind,
        "unknown_policy": "unknown != 0",
        "frames_exported": len(records),
        "total_boxes": total_boxes,
        "skipped_missing_bbox": skipped_missing_bbox,
        "class_counts": class_counts,
        "named_unit_boxes": named_unit_boxes,
        "unnamed_unit_boxes": unnamed_unit_boxes,
        "records": records,
    }
    _write_text(out / "export_manifest.json", json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    return result


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", nargs="+", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--evidence-kind", default="real", choices=("real", "synthetic", "unknown"))
    args = parser.parse_args(argv)
    export_yolo_dataset(args.inputs, args.output_dir, evidence_kind=args.evidence_kind)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
