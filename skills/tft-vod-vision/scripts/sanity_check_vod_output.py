#!/usr/bin/env python3
"""Semantic sanity checks for canonical or draft TFT VOD output."""
from __future__ import annotations

import argparse
import json
import math
import pathlib
import re
import sys
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[1]
DEFAULT_LEXICON = ROOT / "references" / "set19-lexicon.json"
CONTAINERS = ("hud", "economy", "player", "state", "self")
NAME_KEYS = {
    "champion", "champion_id", "unit", "unit_id", "championname", "champion_name", "unitname", "unit_name",
    "riotid", "trait", "trait_id", "traitname", "trait_name",
}
COLLECTION_KEYS = {"board", "bench", "shop", "traits", "events", "slots", "units", "fields"}
UNREADABLE_STATUSES = {"unknown", "ambiguous", "obscured", "occluded", "unreviewed", "untested"}
UNKNOWN_LITERALS = {"", "?", "unknown", "ambiguous", "obscured", "occluded", "unreviewed", "untested", "none", "null"}
METADATA_KEYS = {
    "frame", "frame_index", "frame_id", "vod_ns", "pts_ns", "timestamp", "timestamp_ns", "time_s", "time_ms",
    "confidence", "evidence", "evidence_ids", "reason", "image_path", "image", "path", "source_path",
}


def _flatten_with_sources(row: dict[str, Any]) -> tuple[dict[str, Any], dict[str, str]]:
    out = dict(row)
    sources = {k: "row" for k in row}
    queue: list[tuple[Any, str]] = [
        (row.get("fields"), "fields"),
        *((row.get(container), container) for container in CONTAINERS),
    ]
    seen: set[int] = set()
    while queue:
        nested, src_tag = queue.pop(0)
        if not isinstance(nested, dict) or id(nested) in seen:
            continue
        seen.add(id(nested))
        for key, val in nested.items():
            kl = str(key).casefold()
            if kl in CONTAINERS or key == "fields":
                if isinstance(val, dict):
                    child_tag = "self" if (kl == "self" or src_tag == "self") else kl
                    queue.append((val, child_tag))
            if isinstance(val, dict) and "value" in val:
                if key not in out:
                    out[key] = val["value"]
                    sources[key] = src_tag
                if "status" in val:
                    out.setdefault(f"{key}_status", val["status"])
                if isinstance(val.get("candidates"), list):
                    out.setdefault(f"{key}_candidates", val["candidates"])
            else:
                if key not in out:
                    out[key] = val
                    sources[key] = src_tag
    return out, sources


def _flatten(row: dict[str, Any]) -> dict[str, Any]:
    out, _ = _flatten_with_sources(row)
    return out


def _token(value: Any) -> str | None:
    if type(value) not in (str, int):
        return None
    match = re.search(r"(?<!\d)([1-9]\d*)\s*[-.]\s*([1-9]\d*)(?!\d)", str(value))
    return f"{int(match.group(1))}-{int(match.group(2))}" if match else None


def _stage_order(value: Any) -> int | None:
    token = _token(value)
    if not token:
        return None
    stage, round_ = map(int, token.split("-"))
    if stage > 20 or round_ > 7:
        return None
    return stage * 10 + round_


def _canon_name(value: str) -> str:
    return "".join(c for c in value.casefold() if c.isalnum())


def _entries(value: Any):
    if isinstance(value, list):
        yield from ((None, item) for item in value)
    elif isinstance(value, dict):
        yield from value.items()


def _lexicon_names(path: pathlib.Path) -> tuple[set[str], set[str]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    champion_names: set[str] = set()
    trait_names: set[str] = set()
    for group in ("champions", "traits"):
        target = champion_names if group == "champions" else trait_names
        for group_key, item in _entries(data.get(group, [])):
            values = [group_key] if isinstance(group_key, str) else []
            if isinstance(item, str):
                values.append(item)
            elif isinstance(item, dict):
                values.extend((item.get("name"), item.get("id"), item.get("riotId")))
                aliases = item.get("aliases") or []
                values.extend([aliases] if isinstance(aliases, str) else aliases if isinstance(aliases, list) else [])
            for value in values:
                if isinstance(value, str) and value.strip():
                    target.add(_canon_name(value))
    return champion_names, trait_names


def _duration_ns(doc: dict[str, Any], rows: list[dict[str, Any]]) -> int | None:
    for key in ("duration_ns", "clip_duration_ns"):
        if type(doc.get(key)) is int:
            return doc[key]
    times = [r.get("vod_ns") if r.get("vod_ns") is not None else r.get("pts_ns") for r in rows]
    times = [t for t in times if type(t) is int]
    return max(times) - min(times) if len(times) >= 2 else None


def _status_readable(status: Any) -> bool:
    return status is None or not (isinstance(status, str) and status.casefold() in UNREADABLE_STATUSES)


def _is_unknown_value(value: Any) -> bool:
    return value is None or isinstance(value, str) and value.strip().casefold() in UNKNOWN_LITERALS


def _metadata_free(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _metadata_free(v) for k, v in value.items() if k.casefold() not in METADATA_KEYS and v is not None}
    if isinstance(value, list):
        return [_metadata_free(item) for item in value]
    return value


def _state_signature(row: dict[str, Any]) -> dict[str, Any]:
    state_keys = {
        "hp", "gold", "level", "stage", "xp", "timer", "view", "shop", "board", "bench", "traits", "units",
        "slots", "events", "fields", "hud", "economy", "player", "state", "self", "view_mode", "round", "phase",
    }
    return _metadata_free({key: value for key, value in row.items() if key.casefold() in state_keys})


def _iter_named_values(value: Any, path: str = "", parent_key: str | None = None, under_collection: bool = False):
    if isinstance(value, dict):
        for key, item in value.items():
            key_lower = str(key).casefold()
            child_path = f"{path}.{key}" if path else str(key)
            collection = under_collection or key_lower in COLLECTION_KEYS
            if key_lower in NAME_KEYS or (key_lower == "name" and collection):
                candidate = item.get("value") if isinstance(item, dict) and "value" in item else item
                yield child_path, key_lower, candidate
            yield from _iter_named_values(item, child_path, key_lower, collection)
    elif isinstance(value, list):
        for idx, item in enumerate(value):
            item_path = f"{path}[{idx}]"
            if isinstance(item, str) and parent_key in ("shop", "board", "bench", "units", "traits"):
                yield item_path, ("trait" if parent_key == "traits" else parent_key), item
            else:
                yield from _iter_named_values(item, item_path, parent_key, under_collection)


def _iter_fields(value: Any, inherited_status: Any = None, path: str = ""):
    if isinstance(value, dict):
        status = value.get("status", inherited_status)
        for key, item in value.items():
            field_path = f"{path}.{key}" if path else str(key)
            field_status = value.get(f"{key}_status", status)
            if key in ("gold", "level", "price"):
                if isinstance(item, dict) and "value" in item:
                    yield key, item["value"], item.get(f"{key}_status", item.get("status", status)), field_path
                else:
                    yield key, item, field_status, field_path
            yield from _iter_fields(item, status, field_path)
    elif isinstance(value, list):
        for idx, item in enumerate(value):
            yield from _iter_fields(item, inherited_status, f"{path}[{idx}]")


def _candidate_value(candidate: Any) -> Any:
    return candidate.get("value") if isinstance(candidate, dict) and "value" in candidate else candidate


def _iter_candidate_checks(value: Any, inherited_status: Any = None, path: str = ""):
    if isinstance(value, dict):
        status = value.get("status", inherited_status)
        if "value" in value and isinstance(value.get("candidates"), list):
            base = path.rsplit(".", 1)[-1] if path else "value"
            yield base, value["value"], value["candidates"], status, path or "value"
        for key, candidates in value.items():
            if key.endswith("_candidates") and isinstance(candidates, list):
                base = key[:-11]
                field_status = value.get(f"{base}_status", status)
                resolved = value.get(base)
                if isinstance(resolved, dict) and "value" in resolved:
                    field_status = resolved.get("status", field_status)
                    resolved = resolved["value"]
                yield base, resolved, candidates, field_status, f"{path}.{base}" if path else base
            if not (key == "candidates" and "value" in value):
                yield from _iter_candidate_checks(candidates, status, f"{path}.{key}" if path else key)
    elif isinstance(value, list):
        for idx, item in enumerate(value):
            yield from _iter_candidate_checks(item, inherited_status, f"{path}[{idx}]")


PROVENANCE_KEYS = {
    "evidence_kind", "evidence_type", "scope", "source", "origin",
    "dataset", "fixture", "is_synthetic", "synthetic", "template", "provenance",
}
PROSE_KEYS = {"limitations", "notes", "description", "reason", "comments", "comment", "summary", "text"}


def _row_player_key(row: dict[str, Any], row_idx: int) -> str:
    for key in ("observed_player_id", "player_id", "target_player", "scouted_player", "owner_id"):
        val = row.get(key)
        if isinstance(val, str) and val.strip() and val.strip().casefold() not in UNKNOWN_LITERALS:
            return val.strip()
    view = str(row.get("view_mode") or row.get("view") or "").strip().casefold()
    if view == "scout":
        return f"scout:unknown:{row_idx}"
    return "self"


def _field_player_key(flat_row: dict[str, Any], field_sources: dict[str, str], field: str, row_idx: int) -> str:
    if field_sources.get(field) == "self":
        return "self"
    return _row_player_key(flat_row, row_idx)


def _has_fixture_marker(doc: dict[str, Any]) -> bool:
    hard_tokens = ("roi-720p-example", "fixture_copy", "sample_output")

    def walk(node: Any, in_provenance: bool = False) -> bool:
        if isinstance(node, dict):
            for k, v in node.items():
                kl = str(k).casefold()
                if kl in PROSE_KEYS and not in_provenance:
                    continue
                is_prov = in_provenance or kl in PROVENANCE_KEYS
                if kl in ("is_synthetic", "synthetic") and v is True:
                    return True
                if kl == "evidence_kind" and isinstance(v, str) and v.strip().casefold() == "synthetic":
                    return True
                if walk(v, is_prov):
                    return True
        elif isinstance(node, list):
            for item in node:
                if walk(item, in_provenance):
                    return True
        elif isinstance(node, str):
            low = node.casefold()
            if any(tok in low for tok in hard_tokens):
                return True
            if in_provenance:
                if "illustrative" in low:
                    return True
                for match in re.finditer(r"synthetic", low):
                    prefix = low[max(0, match.start() - 12):match.start()]
                    if not any(neg in prefix for neg in ("no ", "not ", "non-", "non ", "without ")):
                        return True
        return False

    return walk(doc)


def validate_document(doc: dict[str, Any], lexicon_path: pathlib.Path = DEFAULT_LEXICON) -> dict[str, Any]:
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    def error(code: str, message: str, **context: Any) -> None:
        errors.append({"code": code, "message": message, **context})

    if not isinstance(doc, dict):
        return {"valid": False, "errors": [{"code": "invalid_document", "message": "top level must be an object"}], "warnings": []}
    section = "timeline" if "timeline" in doc else "snapshots" if "snapshots" in doc else None
    raw_rows = doc.get(section) if section else None
    raw_events = doc.get("events")
    events_only = (
        section == "timeline"
        and isinstance(raw_rows, list)
        and len(raw_rows) == 0
        and isinstance(raw_events, list)
        and len(raw_events) > 0
    )
    if section is None or not isinstance(raw_rows, list) or (not raw_rows and not events_only):
        return {"valid": False, "errors": [{"code": "invalid_timeline", "message": "timeline/snapshots must be a non-empty array"}], "warnings": []}
    rows_triples: list[tuple[dict[str, Any], dict[str, Any], dict[str, str]]] = []
    for idx, raw_row in enumerate(raw_rows):
        if not isinstance(raw_row, dict):
            error("invalid_timeline_row", "timeline row must be an object", row=idx)
        else:
            flat_row, field_sources = _flatten_with_sources(raw_row)
            rows_triples.append((raw_row, flat_row, field_sources))
    if len(rows_triples) != len(raw_rows):
        return {"valid": False, "errors": errors, "warnings": warnings}

    def sort_key(triple):
        _, row, _ = triple
        ts = row.get("vod_ns") if row.get("vod_ns") is not None else row.get("pts_ns")
        frame = row.get("frame")
        return (ts if type(ts) is int else 0, frame if type(frame) is int else 0)
    rows_triples.sort(key=sort_key)
    rows = [flat for _, flat, _ in rows_triples]
    try:
        champion_names, trait_names = _lexicon_names(lexicon_path)
    except (OSError, json.JSONDecodeError, TypeError, AttributeError, UnicodeError) as exc:
        return {"valid": False, "errors": [{"code": "lexicon_error", "message": str(exc)}], "warnings": []}

    scope = doc.get("scope")
    is_crop_scope = isinstance(scope, dict) and scope.get("timeline_mode") == "ocr-crops"

    prev_stage = None
    prev_level: dict[str, int | float] = {}
    prev_hp: dict[str, int | float] = {}
    prev_gold: dict[str, int | float] = {}
    def _check_hud_metric(metric: str, val: Any, m_status: Any, pkey: str, row_idx: int) -> None:
        if type(val) not in (int, float):
            return
        if metric == "level":
            if (isinstance(val, float) and (not math.isfinite(val) or not val.is_integer())) or val < 1 or val > 11:
                error("invalid_level", "level must be an integer between 1 and 11", row=row_idx, level=val)
            elif _status_readable(m_status):
                if not is_crop_scope and pkey in prev_level and val < prev_level[pkey]:
                    error("level_regression", "player level decreases", row=row_idx, level=val, player=pkey)
                prev_level[pkey] = val
        elif metric == "hp":
            if (isinstance(val, float) and not math.isfinite(val)) or val < 0 or val > 100:
                error("invalid_hp", "HP must be between 0 and 100", row=row_idx, hp=val)
            elif _status_readable(m_status):
                if not is_crop_scope and pkey in prev_hp and (val - prev_hp[pkey] > 10 or prev_hp[pkey] - val > 50):
                    error("implausible_hp_delta", "HP transition exceeds plausible range", row=row_idx, delta=val - prev_hp[pkey], player=pkey)
                prev_hp[pkey] = val
        elif metric == "gold":
            if (isinstance(val, float) and not math.isfinite(val)) or val < 0 or val > 300:
                error("invalid_gold", "gold must be between 0 and 300", row=row_idx, gold=val)
            elif _status_readable(m_status):
                if not is_crop_scope and pkey in prev_gold and abs(val - prev_gold[pkey]) > 80:
                    error("implausible_gold_delta", "gold transition exceeds plausible range", row=row_idx, delta=val - prev_gold[pkey], player=pkey)
                prev_gold[pkey] = val

    for i, (raw_row, row, field_sources) in enumerate(rows_triples):
        stage = _stage_order(row.get("stage"))
        if stage is not None and _status_readable(row.get("stage_status", row.get("status"))):
            if not is_crop_scope and prev_stage is not None and stage < prev_stage:
                error("stage_regression", "stage progression regresses", row=i, stage=row.get("stage"))
            prev_stage = stage

        seen_player_metrics: set[tuple[str, str]] = set()
        for metric in ("level", "hp", "gold"):
            val = row.get(metric)
            m_status = row.get(f"{metric}_status", row.get("status"))
            pkey = _field_player_key(row, field_sources, metric, i)
            _check_hud_metric(metric, val, m_status, pkey, i)
            if type(val) in (int, float):
                seen_player_metrics.add((pkey, metric))

        self_containers: list[dict[str, Any]] = []
        if isinstance(raw_row.get("self"), dict):
            self_containers.append(raw_row["self"])
        if isinstance(raw_row.get("state"), dict) and isinstance(raw_row["state"].get("self"), dict):
            self_containers.append(raw_row["state"]["self"])
        for sc in self_containers:
            for metric in ("level", "hp", "gold"):
                if ("self", metric) in seen_player_metrics or metric not in sc:
                    continue
                entry = sc.get(metric)
                if isinstance(entry, dict) and "value" in entry:
                    val = entry["value"]
                    m_status = entry.get("status", sc.get(f"{metric}_status", sc.get("status", row.get("status"))))
                else:
                    val = entry
                    m_status = sc.get(f"{metric}_status", sc.get("status", row.get("status")))
                _check_hud_metric(metric, val, m_status, "self", i)
                if type(val) in (int, float):
                    seen_player_metrics.add(("self", metric))

        for field, value, status, field_path in _iter_fields(row):
            if field == "level" and type(value) in (int, float) and value == 0:
                continue
            if type(value) in (int, float) and value == 0 and isinstance(status, str) and status.casefold() in UNREADABLE_STATUSES:
                error("unknown_zero", f"{field}=0 cannot encode unknown", row=i, field=field, path=field_path)

        for name_path, name_key, name in _iter_named_values(row):
            if not isinstance(name, str) or not name.strip() or name.strip().casefold() in UNKNOWN_LITERALS | {"empty"}:
                continue
            is_trait = name_key.startswith("trait") or ".traits" in name_path.casefold() or name_path.casefold().startswith("traits[")
            allowed_names = trait_names if is_trait else champion_names
            if is_trait and not trait_names:
                continue  # Set 19 lexicon currently has no trait section.
            if _canon_name(name) not in allowed_names:
                error("unknown_lexicon_name", "unit/trait name is absent from Set 19 lexicon", row=i, field=name_key, path=name_path, value=name)

        for base, resolved, candidates, status, candidate_path in _iter_candidate_checks(row):
            if isinstance(status, str) and status.casefold() in ("observed", "verified") and resolved is not None:
                if any(_candidate_value(candidate) == resolved for candidate in candidates):
                    error("candidate_verified", "verified value must not remain in candidates", row=i, field=base, path=candidate_path)

    if isinstance(raw_events, list):
        for ev_idx, ev in enumerate(raw_events):
            if not isinstance(ev, dict):
                error("invalid_event_row", "event row must be an object", event=ev_idx)
                continue
            for field, value, status, field_path in _iter_fields(ev):
                if field == "level" and type(value) in (int, float) and value == 0:
                    continue
                if type(value) in (int, float) and value == 0 and isinstance(status, str) and status.casefold() in UNREADABLE_STATUSES:
                    error("unknown_zero", f"{field}=0 cannot encode unknown", event=ev_idx, field=field, path=field_path)
            for name_path, name_key, name in _iter_named_values(ev):
                if not isinstance(name, str) or not name.strip() or name.strip().casefold() in UNKNOWN_LITERALS | {"empty"}:
                    continue
                is_trait = name_key.startswith("trait") or ".traits" in name_path.casefold() or name_path.casefold().startswith("traits[")
                allowed_names = trait_names if is_trait else champion_names
                if is_trait and not trait_names:
                    continue
                if _canon_name(name) not in allowed_names:
                    error("unknown_lexicon_name", "unit/trait name is absent from Set 19 lexicon", event=ev_idx, field=name_key, path=name_path, value=name)
            for base, resolved, candidates, status, candidate_path in _iter_candidate_checks(ev):
                if isinstance(status, str) and status.casefold() in ("observed", "verified") and resolved is not None:
                    if any(_candidate_value(candidate) == resolved for candidate in candidates):
                        error("candidate_verified", "verified value must not remain in candidates", event=ev_idx, field=base, path=candidate_path)

    duration = _duration_ns(doc, rows)
    if len(rows) >= 5 and (duration is None or duration > 10_000_000_000):
        signatures = [_state_signature(row) for row in rows]
        streak = 1
        streak_start = 0
        for idx in range(1, len(signatures)):
            if signatures[idx] and signatures[idx] == signatures[idx - 1]:
                streak += 1
            else:
                streak = 1
                streak_start = idx
            if streak >= 5:
                t0 = rows[streak_start].get("vod_ns") if rows[streak_start].get("vod_ns") is not None else rows[streak_start].get("pts_ns")
                t1 = rows[idx].get("vod_ns") if rows[idx].get("vod_ns") is not None else rows[idx].get("pts_ns")
                if type(t0) is not int or type(t1) is not int or abs(t1 - t0) >= 3_000_000_000:
                    error("frozen_timeline", "identical non-trivial state across at least five consecutive frames")
                    break

    if is_crop_scope:
        scope_field_map = {
            "self.gold": "gold",
            "self.level": "level",
            "match.stage": "stage",
            "self.shop": "shop",
            "self.hp": "hp",
            "self.xp": "xp",
            "gold": "gold",
            "level": "level",
            "stage": "stage",
            "shop": "shop",
            "hp": "hp",
            "xp": "xp",
        }
        raw_requested = scope.get("requested_fields") if isinstance(scope.get("requested_fields"), list) else []
        hud_fields = tuple(dict.fromkeys(
            scope_field_map[f] for f in raw_requested if isinstance(f, str) and f in scope_field_map
        )) or ("gold", "level", "stage", "shop")
    else:
        hud_fields = ("hp", "gold", "level", "stage", "xp")

    def _shop_slot_readable(slot: Any) -> bool:
        if isinstance(slot, str):
            return not _is_unknown_value(slot)
        if not isinstance(slot, dict) or not _status_readable(slot.get("status")):
            return False
        if slot.get("kind") == "empty" or slot.get("empty") is True:
            return True
        saw_name_key = False
        for key, item in slot.items():
            kl = str(key).casefold()
            if kl in NAME_KEYS or kl == "name":
                saw_name_key = True
                if isinstance(item, dict) and "value" in item:
                    if _status_readable(item.get("status")) and not _is_unknown_value(item.get("value")):
                        return True
                elif _status_readable(slot.get(f"{key}_status")) and not _is_unknown_value(item):
                    return True
        if saw_name_key:
            return False
        return any(not _is_unknown_value(cand) for _, _, cand in _iter_named_values(slot, under_collection=True))

    unreadable = total = 0
    for row in rows:
        for field in hud_fields:
            total += 1
            status = row.get(f"{field}_status", row.get("status"))
            val = row.get(field)
            if field == "shop" and is_crop_scope:
                has_readable_slot = isinstance(val, list) and any(_shop_slot_readable(slot) for slot in val)
                if not has_readable_slot or not _status_readable(status):
                    unreadable += 1
            elif _is_unknown_value(val) or not _status_readable(status):
                unreadable += 1
    if total and (unreadable == total if is_crop_scope else unreadable / total > 0.8):
        error(
            "high_unknown_ratio",
            "no requested HUD crop observations are readable" if is_crop_scope else "more than 80% of HUD observations are unreadable",
            ratio=unreadable / total,
        )

    if _has_fixture_marker(doc):
        error("suspected_fixture_copy", "output contains an example/fixture marker")
    if len(rows) >= 5 and (duration is None or duration > 10_000_000_000):
        distinct = {json.dumps(_state_signature(r), sort_keys=True, ensure_ascii=False) for r in rows}
        if len(distinct) == 1 and len(next(iter(distinct), "")) > 2:
            error("suspected_fixture_copy", "all timeline rows repeat the same complete state")

    return {"valid": not errors, "errors": errors, "warnings": warnings}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_json", type=pathlib.Path)
    parser.add_argument("--lexicon", type=pathlib.Path, default=DEFAULT_LEXICON)
    parser.add_argument("--strict", action="store_true", help="return non-zero if semantic checks fail")
    parser.add_argument("--json", action="store_true", help="emit JSON report")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        doc = json.loads(args.input_json.read_text(encoding="utf-8"))
        report = validate_document(doc, args.lexicon)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        report = {"valid": False, "errors": [{"code": "input_error", "message": str(exc)}], "warnings": []}
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    except (OSError, ValueError):
        pass
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print("PASS" if report["valid"] else "FAIL")
        for issue in report["errors"]:
            print(f"{issue['code']}: {issue['message']}")
    has_input_error = any(issue.get("code") == "input_error" for issue in report["errors"])
    return int(has_input_error or args.strict and not report["valid"])


if __name__ == "__main__":
    raise SystemExit(main())
