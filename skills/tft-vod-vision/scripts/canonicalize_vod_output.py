#!/usr/bin/env python3
"""Canonicalize and gate-check TFT VOD Vision JSON output against Set 19 lexicon & invariants."""

from __future__ import annotations

import argparse
import json
import pathlib
from typing import Any

SKILL_ROOT = pathlib.Path(__file__).resolve().parents[1]
DEFAULT_LEXICON = SKILL_ROOT / "references" / "set19-lexicon.json"

UNKNOWN_NEVER_ZERO_FIELDS = ("gold", "level", "price")
SORTABLE_ARRAYS = ("timeline", "events", "boundary_candidates", "snapshots")
REQUIRED_SECTION_TYPES = {
    "coverage": dict,
    "timeline": list,
    "events": list,
    "boundary_candidates": list,
}
ENUM_FIELDS = {
    "status": "status",
    "view_mode": "view_mode",
    "kind": "event_kind",
    "event_kind": "event_kind",
}
CHAMPION_CONTAINER_KEYS = ("shop", "board", "bench", "units")
CHAMPION_STRING_KEYS = ("champion", "champion_id", "unit", "unit_id", "championName", "riotId")
UNSET_STATUS = object()


def load_champion_aliases(lexicon_path: pathlib.Path = DEFAULT_LEXICON) -> dict[str, str]:
    doc = json.loads(lexicon_path.read_text(encoding="utf-8"))
    return _champion_aliases(doc)


def _champion_aliases(doc: dict[str, Any]) -> dict[str, str]:
    aliases: dict[str, str] = {}
    for champ in doc.get("champions", []):
        cid = str(champ["id"]).strip()
        for raw in (cid, champ.get("name"), champ.get("riotId")):
            if raw:
                key = str(raw).strip().casefold()
                aliases[key] = cid
                # Also index compact alphanumeric lowercase alias (e.g. "miss fortune" -> "missfortune")
                compact = "".join(ch for ch in key if ch.isalnum())
                aliases.setdefault(compact, cid)
    return aliases


def _resolve_champion(val: str, aliases: dict[str, str], unknown_champions: list[str]) -> str:
    stripped = val.strip()
    if not stripped:
        return val
    low = stripped.casefold()
    if low in ("unknown", "empty", "null", "none"):
        return stripped
    if low in aliases:
        return aliases[low]
    compact = "".join(ch for ch in low if ch.isalnum())
    if compact in aliases:
        return aliases[compact]
    unknown_champions.append(stripped)
    return stripped


def _validate_values(
    value: Any,
    enums: dict[str, list[str]],
    invalid_enums: list[dict[str, Any]],
    invariant_errors: list[str],
    context: str,
    inherited_status: Any = UNSET_STATUS,
    *,
    event_row: bool = False,
) -> None:
    if isinstance(value, dict):
        status = value.get("status", inherited_status)
        for field, item in value.items():
            path = f"{context}.{field}" if context else field
            enum = ENUM_FIELDS.get(field)
            if event_row and field == "type" and "kind" not in value:
                enum = "event_kind"
            if enum is not None and item not in enums[enum]:
                invalid_enums.append({"path": path, "field": field, "value": item})
            if field in UNKNOWN_NEVER_ZERO_FIELDS:
                field_status = value.get(f"{field}_status", status)
                if (
                    type(item) in (int, float)
                    and item == 0
                    and field_status is not UNSET_STATUS
                    and field_status != "observed"
                ):
                    invariant_errors.append(
                        f"{context}: field '{field}' is 0 when status='{field_status}' (unknown != 0)"
                    )
            _validate_values(item, enums, invalid_enums, invariant_errors, path, status)
    elif isinstance(value, list):
        for idx, item in enumerate(value):
            _validate_values(
                item, enums, invalid_enums, invariant_errors, f"{context}[{idx}]", inherited_status,
                event_row=context == "events",
            )


def _normalize_row(
    row: dict[str, Any],
    aliases: dict[str, str],
    unknown_champions: list[str],
) -> dict[str, Any]:
    out = {}
    for key, value in row.items():
        if isinstance(value, str) and key in CHAMPION_STRING_KEYS:
            value = _resolve_champion(value, aliases, unknown_champions)
        elif isinstance(value, dict):
            value = _normalize_row(value, aliases, unknown_champions)
        elif isinstance(value, list):
            normalized = []
            for item in value:
                if isinstance(item, dict):
                    item = _normalize_row(item, aliases, unknown_champions)
                elif isinstance(item, str) and key in CHAMPION_CONTAINER_KEYS:
                    item = _resolve_champion(item, aliases, unknown_champions)
                normalized.append(item)
            value = normalized
        out[key] = value
    return out


def _sort_key(row: Any) -> tuple[int, int, str]:
    if not isinstance(row, dict):
        return (10**18, 10**18, "")
    pts = row.get("pts_ns")
    if pts is None:
        pts = row.get("vod_ns")
    frame = row.get("frame")
    kind = str(row.get("kind") or row.get("event_kind") or row.get("type") or "")
    pts_key = int(pts) if isinstance(pts, int) and not isinstance(pts, bool) else 10**18
    frame_key = int(frame) if isinstance(frame, int) and not isinstance(frame, bool) else 10**18
    return (pts_key, frame_key, kind)


def canonicalize_document(
    doc: dict[str, Any],
    *,
    lexicon_path: pathlib.Path = DEFAULT_LEXICON,
    require_complete: bool = False,
) -> tuple[dict[str, Any], dict[str, Any]]:
    lexicon = json.loads(lexicon_path.read_text(encoding="utf-8"))
    aliases = _champion_aliases(lexicon)
    enums = lexicon.get("enums", {})
    if not set(ENUM_FIELDS.values()).issubset(enums):
        defaults = json.loads(DEFAULT_LEXICON.read_text(encoding="utf-8"))["enums"]
        enums = {**defaults, **enums}
    unknown_champions: list[str] = []
    invariant_errors: list[str] = []
    invalid_enums: list[dict[str, Any]] = []
    missing_keys = []
    if require_complete:
        for key, expected_type in REQUIRED_SECTION_TYPES.items():
            if key not in doc:
                missing_keys.append(key)
            elif not isinstance(doc[key], expected_type):
                invariant_errors.append(f"{key}: expected {expected_type.__name__}")
    out = dict(doc)
    _validate_values(
        {key: value for key, value in doc.items() if key != "_canonicalization_audit"},
        enums,
        invalid_enums,
        invariant_errors,
        "",
    )

    for array_name in SORTABLE_ARRAYS:
        seq = out.get(array_name)
        if not isinstance(seq, list):
            continue
        normalized = [
            _normalize_row(row, aliases, unknown_champions) if isinstance(row, dict) else row
            for row in seq
        ]
        normalized.sort(key=_sort_key)
        out[array_name] = normalized

    report = {
        "unknown_champions": sorted(set(unknown_champions)),
        "invariant_errors": invariant_errors,
        "invalid_enums": invalid_enums,
        "missing_keys": missing_keys,
        "valid": not (unknown_champions or invariant_errors or invalid_enums or missing_keys),
    }
    return out, report


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Canonicalize TFT VOD Vision JSON output")
    p.add_argument("input_json", help="Input raw JSON path")
    p.add_argument("--out", required=True, help="Output canonicalized JSON path")
    p.add_argument("--lexicon", default=str(DEFAULT_LEXICON))
    p.add_argument("--require-complete", action="store_true", help="Require all long-VOD output sections")
    p.add_argument("--strict", action="store_true", help="Exit non-zero when validation fails")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    src = pathlib.Path(args.input_json)
    doc = json.loads(src.read_text(encoding="utf-8"))
    canonical, report = canonicalize_document(
        doc, lexicon_path=pathlib.Path(args.lexicon), require_complete=args.require_complete
    )
    canonical["_canonicalization_audit"] = report

    out_path = pathlib.Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(canonical, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(json.dumps(report, indent=2, ensure_ascii=False))
    if args.strict and not report["valid"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
