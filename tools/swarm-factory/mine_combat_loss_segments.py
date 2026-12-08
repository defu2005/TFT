"""Rank combat footage windows containing confirmed player HP drops."""

import argparse
import json
import math
from pathlib import Path
import re
import sys
from typing import Any


SCHEMA = "tft.swarm.combat_loss_windows.v1"
_SEALED = re.compile(r"holdout[-_]sealed", re.IGNORECASE)


def _reject_sealed(value: Any) -> None:
    if isinstance(value, str):
        if _SEALED.search(value):
            raise ValueError("holdout-sealed inputs are not permitted")
    elif isinstance(value, dict):
        for key, child in value.items():
            _reject_sealed(key)
            _reject_sealed(child)
    elif isinstance(value, (list, tuple)):
        for child in value:
            _reject_sealed(child)


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _frames_from(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, list):
        return [item for item in value if isinstance(item, dict)]
    if isinstance(value, dict):
        for key in ("frames", "consensus_frames", "hp_series", "timeline"):
            if isinstance(value.get(key), list):
                return [item for item in value[key] if isinstance(item, dict)]
    return []


def extract_hp_timeline(payload: Any) -> list[dict[str, Any]]:
    """Extract ordered frame records while retaining independent segments."""
    _reject_sealed(payload)
    if not isinstance(payload, dict):
        raise ValueError("input JSON must be an object")
    result: list[dict[str, Any]] = []

    def add_segment(frames: Any, segment_id: Any, manifest_path: Any) -> None:
        for frame in _frames_from(frames):
            t = next((_number(frame.get(key)) for key in ("t_sec", "time_sec", "elapsed_sec", "timestamp")
                      if _number(frame.get(key)) is not None), None)
            if t is None:
                continue
            hud = frame.get("hud") if isinstance(frame.get("hud"), dict) else {}
            hp = frame.get("hp", frame.get("hp_cur"))
            if hp is None:
                hp = hud.get("hp", hud.get("hp_cur"))
            stage = frame.get("stage") if frame.get("stage") is not None else hud.get("stage")
            phase = frame.get("phase") if frame.get("phase") is not None else hud.get("phase")
            result.append({
                "segment_id": str(segment_id if segment_id is not None else "segment-0"),
                "t_sec": t,
                "stage": stage,
                "hp": hp,
                "phase": phase,
                "manifest_path": manifest_path,
            })

    manifest = payload.get("manifest_path")
    active = payload.get("active_learning")
    v2 = active.get("v2") if isinstance(active, dict) else None
    segments = payload.get("segments")
    if not isinstance(segments, list):
        segments = v2.get("segments") if isinstance(v2, dict) else None
    if isinstance(segments, list):
        for index, segment in enumerate(segments):
            if not isinstance(segment, dict):
                continue
            sid = segment.get("segment_id", segment.get("id", index))
            seg_manifest = segment.get("manifest_path", manifest)
            frames = segment.get("frames", segment.get("consensus_frames", segment.get("hp_series", [])))
            add_segment(frames, sid, seg_manifest)
    else:
        frames: Any = payload.get("frames", payload.get("consensus_frames"))
        summary = payload.get("summary")
        if frames is None and isinstance(summary, dict):
            frames = summary.get("consensus_frames")
        if frames is None:
            frames = payload.get("hp_series", payload.get("timeline", []))
        add_segment(frames, payload.get("segment_id", payload.get("clip_id", "segment-0")), manifest)
    return result


def _read_source(source: Any) -> tuple[Any, str | None]:
    if isinstance(source, (str, Path)):
        path_string = str(source)
        _reject_sealed(path_string)
        path = Path(source)
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle), path_string
    _reject_sealed(source)
    return source, None


def find_combat_loss_windows(sources: Any, *, window_sec: float = 60.0,
                             evidence_kind: str = "real") -> dict[str, Any]:
    """Find and rank fixed-duration windows around consecutive observed HP drops."""
    width = _number(window_sec)
    if width is None or width <= 0:
        raise ValueError("window_sec must be greater than zero")
    if evidence_kind not in {"real", "synthetic", "unknown"}:
        raise ValueError("evidence_kind must be real, synthetic, or unknown")
    if isinstance(sources, (str, Path, dict)):
        sources = [sources]
    else:
        sources = list(sources)

    grouped: dict[tuple[int, str, str | None], list[dict[str, Any]]] = {}
    for source_index, source in enumerate(sources):
        payload, source_path = _read_source(source)
        for point in extract_hp_timeline(payload):
            manifest = point["manifest_path"] or source_path
            key = (source_index, point["segment_id"], manifest)
            grouped.setdefault(key, []).append(point)

    events: list[dict[str, Any]] = []
    frame_count = sum(len(points) for points in grouped.values())
    for (_, segment_id, manifest), points in grouped.items():
        points.sort(key=lambda point: point["t_sec"])
        previous: tuple[float, int] | None = None
        for point in points:
            hp = _number(point["hp"])
            valid = hp is not None and hp.is_integer() and 1 <= hp <= 100
            if hp == 0 and previous is not None and previous[1] > 0:
                current_hp = 0
            elif valid:
                current_hp = int(hp)
            else:
                previous = None
                continue
            if previous is not None and previous[1] > current_hp:
                lost = previous[1] - current_hp
                events.append({
                    "segment_id": segment_id, "t_sec": point["t_sec"],
                    "hp_prev": previous[1], "hp_cur": current_hp,
                    "hp_lost": lost, "stage": point["stage"], "phase": point["phase"],
                    "manifest_path": manifest,
                })
            previous = (point["t_sec"], current_hp)

    candidates: list[dict[str, Any]] = []
    for event in events:
        start = max(0.0, event["t_sec"] - width * 0.25)
        candidates.append({
            "segment_id": event["segment_id"], "start_sec": start,
            "end_sec": start + width, "loss_count": 1,
            "total_hp_lost": event["hp_lost"], "events": [event],
            "manifest_path": event["manifest_path"],
        })
    candidates.sort(key=lambda item: (item["segment_id"], item["manifest_path"] or "", item["start_sec"]))
    merged: list[dict[str, Any]] = []
    for item in candidates:
        if (merged and merged[-1]["segment_id"] == item["segment_id"]
                and merged[-1]["manifest_path"] == item["manifest_path"]
                and item["start_sec"] <= merged[-1]["end_sec"] + width * 0.5):
            current = merged[-1]
            current["end_sec"] = max(current["end_sec"], item["end_sec"])
            current["loss_count"] += 1
            current["total_hp_lost"] += item["total_hp_lost"]
            current["events"].extend(item["events"])
        else:
            merged.append(item)
    merged.sort(key=lambda item: (-item["loss_count"], -item["total_hp_lost"],
                                  item["segment_id"], item["start_sec"]))
    return {
        "schema": SCHEMA, "evidence_kind": evidence_kind,
        "unknown_policy": "unknown != 0",
        "total_segments_scanned": len(grouped), "total_frames_scanned": frame_count,
        "total_confirmed_losses": len(events), "windows": merged,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", nargs="+", required=True)
    parser.add_argument("--window-sec", type=float, default=60.0)
    parser.add_argument("--evidence-kind", default="real")
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    try:
        _reject_sealed(args.inputs)
        if args.out:
            _reject_sealed(args.out)
        report = find_combat_loss_windows(args.inputs, window_sec=args.window_sec,
                                          evidence_kind=args.evidence_kind)
        rendered = json.dumps(report, indent=2, ensure_ascii=False)
        if args.out:
            Path(args.out).write_text(rendered + "\n", encoding="utf-8")
        print(rendered)
        return 0
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print("error: " + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
