"""Build a read-only weakness report from active-learning VOD JSON."""

from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

SCHEMA_VOD_REPORT = "tft.vod.weakness_report.v1"
VALID_EVIDENCE_KINDS = frozenset({"real", "synthetic", "unknown"})
ACTIVE_LEARNING_SCHEMA = "tft.vod.active_learning.v2"
REPO_ROOT = Path(__file__).resolve().parents[2]


def _contains_holdout(value: str) -> bool:
    normalized = value.replace("\\", "/").casefold()
    return "holdout-sealed" in normalized or "holdout_sealed" in normalized


def reject_holdout_path(path: Path) -> None:
    """Reject paths referencing the sealed holdout, before and after resolution."""
    raw = os.fspath(path)
    if _contains_holdout(raw) or _contains_holdout(str(Path(path).resolve())):
        raise ValueError(f"holdout-sealed paths are not allowed: {raw}")


def _dict_rows(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [dict(row) for row in value if isinstance(row, Mapping)]


def _safe_float_or_none(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def _pick_first_present(entry: Mapping[str, Any], keys: tuple[str, ...]) -> Any:
    for key in keys:
        value = entry.get(key)
        if value is not None and str(value).strip() != "":
            return value
    return None


def _canonical_events_from_runs(runs: Any) -> list[dict[str, Any]]:
    """Select one canonical valid run's events instead of duplicating across repeated runs."""
    if not isinstance(runs, list):
        return []
    mapping_runs = [r for r in runs if isinstance(r, Mapping)]
    for run in mapping_runs:
        if run.get("valid") and isinstance(run.get("events"), list):
            return _dict_rows(run.get("events"))
    for run in mapping_runs:
        if isinstance(run.get("events"), list) and run.get("events"):
            return _dict_rows(run.get("events"))
    return []


def extract_timeline_from_vod_payload(
    payload: Mapping[str, Any], *, evidence_kind: str = "unknown"
) -> dict[str, Any]:
    """Normalize benchmark, segment-batch, or direct timeline VOD payloads."""
    if evidence_kind not in VALID_EVIDENCE_KINDS:
        raise ValueError(f"evidence_kind must be one of {sorted(VALID_EVIDENCE_KINDS)}")
    if not isinstance(payload, Mapping):
        raise ValueError("VOD payload must be a JSON object")

    frames: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    source_schema = payload.get("schema")
    extra_meta: dict[str, Any] = {}

    summary = payload.get("summary")
    if isinstance(summary, Mapping) and isinstance(summary.get("consensus_frames"), list):
        frames = _dict_rows(summary.get("consensus_frames"))
        events = _dict_rows(payload.get("events")) or _canonical_events_from_runs(payload.get("runs"))
    elif isinstance(payload.get("segments"), list):
        segments = [seg for seg in payload.get("segments") or [] if isinstance(seg, Mapping)]
        for seg in segments:
            frames.extend(_dict_rows(seg.get("frames")))
            events.extend(_dict_rows(seg.get("events")))
            if not source_schema and seg.get("schema"):
                source_schema = seg.get("schema")
            for key in ("matchId", "match_id", "opponentContested"):
                if key not in extra_meta and key in seg:
                    extra_meta[key] = seg[key]
        if not events:
            events = _dict_rows(payload.get("events"))
    elif isinstance(payload.get("frames"), list):
        frames = _dict_rows(payload.get("frames"))
        events = _dict_rows(payload.get("events"))
    elif isinstance(payload.get("runs"), list):
        runs = [r for r in payload["runs"] if isinstance(r, Mapping)]
        if runs:
            chosen = next((r for r in runs if r.get("valid")), runs[0])
            frames = _dict_rows(chosen.get("frames"))
            events = _dict_rows(payload.get("events")) or _dict_rows(chosen.get("events"))

    timeline: dict[str, Any] = {
        "schema": source_schema or ACTIVE_LEARNING_SCHEMA,
        "evidence_kind": evidence_kind,
        "frames": frames,
        "events": events,
    }
    for key in ("matchId", "match_id", "opponentContested"):
        if key in payload:
            timeline[key] = payload[key]
        elif key in extra_meta:
            timeline[key] = extra_meta[key]
    return timeline


def summarize_lobby_from_frames(
    frames: list[dict[str, Any]],
    self_traits: list[str] | None = None,
    self_targets: list[str] | None = None,
) -> dict[str, Any]:
    """Summarize current lobby HP and tracker-derived pressure without writes."""
    sim_src = REPO_ROOT / "tft-sim" / "src"
    if str(sim_src) not in sys.path:
        sys.path.insert(0, str(sim_src))
    try:
        from tft_sim.opponent_tracker import OpponentTracker
    except ImportError as exc:
        raise RuntimeError(f"Could not import OpponentTracker from {sim_src}") from exc

    tracker = OpponentTracker()
    hp_drops = 0
    previous_hp: dict[str, int] = {}
    last_time = 0.0

    ordered: list[tuple[float, int, dict[str, Any]]] = []
    running_t = -1.0
    for idx, row in enumerate(frames):
        parsed = _safe_float_or_none(row.get("t_sec"))
        if parsed is not None:
            running_t = parsed
        ordered.append((parsed if parsed is not None else running_t, idx, row))
    ordered.sort(key=lambda item: (item[0], item[1]))

    for _, _, frame in ordered:
        parsed_t = _safe_float_or_none(frame.get("t_sec"))
        t_sec = parsed_t if parsed_t is not None else last_time
        last_time = t_sec
        entries = frame.get("lobby_hp")
        if not isinstance(entries, list):
            continue
        normalized_entries: list[dict[str, Any]] = []
        for entry in entries:
            if not isinstance(entry, Mapping):
                continue
            item = dict(entry)
            player = _pick_first_present(item, ("player", "player_name", "name", "player_id", "id"))
            if player is not None and item.get("player") is None:
                item["player"] = str(player)
            normalized_entries.append(item)
            raw_hp = item.get("hp")
            if player is None or raw_hp is None or isinstance(raw_hp, bool):
                continue
            try:
                hp = int(raw_hp)
            except (TypeError, ValueError):
                continue
            key = str(player).strip().casefold()
            if key in previous_hp and hp < previous_hp[key]:
                hp_drops += 1
            previous_hp[key] = hp
        tracker.ingest_lobby_hp(
            normalized_entries,
            t_sec=t_sec,
            stage=frame.get("stage") if isinstance(frame.get("stage"), str) else None,
        )

    self_player = next(
        (state["player"] for state in tracker.players.values() if state.get("is_self")),
        "self",
    )
    self_key = self_player.strip().casefold()
    alive_count = sum(
        1 for key, state in tracker.players.items()
        if key != self_key and not state.get("eliminated")
    )
    pressure = tracker.summarize_lobby_pressure(
        self_player,
        self_traits or [],
        self_targets or [],
        now_s=last_time,
    )
    return {
        "self_player": self_player,
        "alive_count": alive_count,
        "hp_drops": hp_drops,
        "lobby_players_seen": len(tracker.players),
        "pressure": pressure,
        "unknown_policy": "unknown != 0",
    }


def run_js_weakness_profiler(
    timeline: dict[str, Any], *, repo_root: Path | None = None, timeout_s: float = 30.0
) -> dict[str, Any]:
    """Run the repository ESM weakness profiler over UTF-8 stdin/stdout."""
    root = Path(repo_root).resolve() if repo_root is not None else REPO_ROOT
    reject_holdout_path(root)
    profiler = root / "src" / "replay" / "weaknessProfiler.js"
    script = (
        'import { pathToFileURL } from "node:url";\n'
        'import { readFileSync } from "node:fs";\n'
        'const mod = await import(pathToFileURL(process.argv[1]).href);\n'
        'const timeline = JSON.parse(readFileSync(0, "utf8"));\n'
        'const profile = mod.buildWeaknessProfile([timeline]);\n'
        'process.stdout.write(JSON.stringify({ profile }));\n'
    )
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script, str(profiler)],
        input=json.dumps(timeline, ensure_ascii=False),
        text=True,
        encoding="utf-8",
        capture_output=True,
        cwd=root,
        timeout=timeout_s,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"Node weakness profiler exited {result.returncode}: {result.stderr.strip()}"
        )
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError("Node weakness profiler returned invalid JSON") from exc


def build_vod_weakness_report(
    input_path: Path,
    *,
    evidence_kind: str | None = None,
    repo_root: Path | None = None,
) -> dict[str, Any]:
    """Load a VOD JSON export and build a combined JS weakness + lobby report."""
    reject_holdout_path(input_path)
    if repo_root is not None:
        reject_holdout_path(repo_root)
    if evidence_kind is not None and evidence_kind not in VALID_EVIDENCE_KINDS:
        raise ValueError(f"evidence_kind must be one of {sorted(VALID_EVIDENCE_KINDS)}")

    input_path = Path(input_path)
    with input_path.open("r", encoding="utf-8") as source:
        payload = json.load(source)

    resolved_kind = evidence_kind
    if resolved_kind is None:
        payload_kind = payload.get("evidence_kind") if isinstance(payload, Mapping) else None
        resolved_kind = payload_kind if payload_kind in VALID_EVIDENCE_KINDS else "unknown"

    timeline = extract_timeline_from_vod_payload(payload, evidence_kind=resolved_kind)
    js = run_js_weakness_profiler(timeline, repo_root=repo_root)
    lobby = summarize_lobby_from_frames(timeline["frames"])
    return {
        "schema": SCHEMA_VOD_REPORT,
        "source_path": str(input_path),
        "evidence_kind": resolved_kind,
        "unknown_policy": "unknown != 0",
        "frames_count": len(timeline["frames"]),
        "weakness_profile": js["profile"],
        "lobby_summary": lobby,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--evidence-kind", default=None)
    args = parser.parse_args(argv)
    reject_holdout_path(args.input)
    reject_holdout_path(args.out)
    report = build_vod_weakness_report(args.input, evidence_kind=args.evidence_kind)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8") as output:
        json.dump(report, output, ensure_ascii=False, indent=2)
        output.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
