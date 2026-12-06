#!/usr/bin/env python3
"""Canonicalize and gate-check TFT VOD Vision JSON output against Set 19 lexicon & invariants."""

from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import sys
from typing import Any

SKILL_ROOT = pathlib.Path(__file__).resolve().parents[1]
DEFAULT_LEXICON = SKILL_ROOT / "references" / "set19-lexicon.json"
DEFAULT_PATCH_REGISTRY = SKILL_ROOT.parents[1] / "contracts" / "tft-patch-registry.json"
EVIDENCE_SCRIPTS = SKILL_ROOT.parents[1] / "scripts" / "evidence"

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


def _normalize_statuses(value: Any) -> Any:
    """Copy a document while normalizing status and visibility enum values only."""
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            status_field = str(key).casefold() in ("status", "visibility") or str(key).casefold().endswith("_status")
            if status_field and isinstance(item, str) and item.strip().casefold() == "occluded":
                item = "obscured"
            out[key] = _normalize_statuses(item)
        return out
    if isinstance(value, list):
        return [_normalize_statuses(item) for item in value]
    return value


def _normalization_pass(doc: dict[str, Any], enums: dict[str, list[str]]) -> tuple[dict[str, Any], list[str]]:
    """Normalize supported draft aliases without changing prose or caller data."""
    out = _normalize_statuses(doc)
    errors: list[str] = []

    def normalize_xp(value: Any, context: str = "") -> Any:
        if isinstance(value, dict):
            normalized = {}
            for key, item in value.items():
                path = f"{context}.{key}" if context else str(key)
                if key == "xp" and isinstance(item, list):
                    if len(item) != 2 or any(
                        part is None or isinstance(part, (bool, dict, list)) or (isinstance(part, str) and not part.strip())
                        for part in item
                    ):
                        errors.append(f"{path}: expected [current, cap]")
                    else:
                        cur = item[0].strip() if isinstance(item[0], str) else item[0]
                        cap = item[1].strip() if isinstance(item[1], str) else item[1]
                        item = f"{cur}/{cap}"
                normalized[key] = normalize_xp(item, path)
            return normalized
        if isinstance(value, list):
            return [normalize_xp(item, f"{context}[{index}]") for index, item in enumerate(value)]
        return value

    out = normalize_xp(out)

    coverage = out.get("coverage")
    if isinstance(coverage, dict) and "fields" in coverage and isinstance(coverage["fields"], list):
        fields: dict[str, Any] = {}
        for index, item in enumerate(coverage["fields"]):
            if isinstance(item, str):
                name = item.strip()
                value: Any = {"status": "observed"}
                if not name:
                    errors.append(f"coverage.fields[{index}]: field name must be non-empty")
                    continue
            elif isinstance(item, dict):
                name_key = next((key for key in ("field", "name", "key") if key in item), None)
                name = item.get(name_key) if name_key else None
                if not isinstance(name, str) or not name.strip():
                    errors.append(f"coverage.fields[{index}]: expected non-empty field/name/key")
                    continue
                name = name.strip()
                value = {key: val for key, val in item.items() if key != name_key}
                if not value:
                    value = {"status": "observed"}
            else:
                errors.append(f"coverage.fields[{index}]: expected string or object")
                continue
            if name in fields and fields[name] != value:
                errors.append(f"coverage.fields[{index}]: conflicting duplicate field '{name}'")
            else:
                fields[name] = value
        coverage["fields"] = fields
    elif isinstance(coverage, dict) and "fields" in coverage and not isinstance(coverage["fields"], dict):
        errors.append("coverage.fields: expected object or array")

    timeline = out.get("timeline")
    if isinstance(timeline, list):
        for index, row in enumerate(timeline):
            if not isinstance(row, dict):
                continue
            if "frame" in row and "frame_index" in row:
                if row["frame"] != row["frame_index"]:
                    errors.append(f"timeline[{index}]: conflicting frame/frame_index values")
                row.pop("frame_index", None)
            elif "frame_index" in row:
                row["frame"] = row.pop("frame_index")
            if "view_mode" in row and "view" in row:
                if row["view_mode"] != row["view"]:
                    errors.append(f"timeline[{index}]: conflicting view_mode/view values")
                row.pop("view", None)
            elif "view" in row:
                row["view_mode"] = row.pop("view")

    for section in SORTABLE_ARRAYS:
        rows = out.get(section)
        if not isinstance(rows, list):
            continue
        for index, row in enumerate(rows):
            if not isinstance(row, dict):
                continue
            if section == "events":
                aliases = [key for key in ("event_kind", "event_type", "type") if key in row]
                values = ([row["kind"]] if "kind" in row else []) + [row[key] for key in aliases]
                if len(set(map(repr, values))) > 1:
                    errors.append(f"events[{index}]: conflicting event kind/type aliases")
                elif "kind" not in row and aliases:
                    alias_key = next(key for key in ("event_kind", "event_type", "type") if key in row)
                    alias_value = row[alias_key]
                    # Preserve the established invalid-enum diagnostic path for bad `type` / `event_kind` values.
                    if alias_key == "event_type" or alias_value in enums.get("event_kind", []):
                        row["kind"] = alias_value
                if "kind" in row:
                    for key in aliases:
                        if row[key] == row["kind"]:
                            row.pop(key, None)
    return out, errors


def load_champion_aliases(lexicon_path: pathlib.Path = DEFAULT_LEXICON) -> dict[str, str]:
    doc = json.loads(lexicon_path.read_text(encoding="utf-8"))
    return _champion_aliases(doc)


def _ambiguous_keys(doc: dict[str, Any]) -> set[str]:
    ambiguous: set[str] = set()
    for raw in (doc.get("ambiguous_aliases") or {}):
        key = str(raw).strip().casefold()
        if key:
            ambiguous.add(key)
            compact = "".join(ch for ch in key if ch.isalnum())
            if compact:
                ambiguous.add(compact)

    seen: dict[str, str] = {}
    for champ in (doc.get("champions") or []):
        cid = str(champ["id"]).strip()
        candidates = [cid, champ.get("name"), champ.get("riotId"), *(champ.get("aliases") or [])]
        for raw in candidates:
            if not raw:
                continue
            key = str(raw).strip().casefold()
            compact = "".join(ch for ch in key if ch.isalnum())
            for form in (key, compact):
                if not form:
                    continue
                if form in seen and seen[form] != cid:
                    ambiguous.add(form)
                else:
                    seen[form] = cid
    return ambiguous


def _champion_aliases(doc: dict[str, Any]) -> dict[str, str]:
    ambiguous = _ambiguous_keys(doc)
    aliases: dict[str, str] = {}
    for champ in (doc.get("champions") or []):
        cid = str(champ["id"]).strip()
        candidates = [cid, champ.get("name"), champ.get("riotId"), *(champ.get("aliases") or [])]
        for raw in candidates:
            if raw:
                key = str(raw).strip().casefold()
                if key not in ambiguous:
                    aliases[key] = cid
                # Also index compact alphanumeric lowercase alias (e.g. "miss fortune" -> "missfortune")
                compact = "".join(ch for ch in key if ch.isalnum())
                if compact and compact not in ambiguous:
                    aliases.setdefault(compact, cid)
    return aliases


def _resolve_champion(
    val: str,
    aliases: dict[str, str],
    unknown_champions: list[str],
    ambiguous_aliases: set[str] | None = None,
    ambiguous_champions: list[str] | None = None,
) -> str:
    stripped = val.strip()
    if not stripped:
        return val
    low = stripped.casefold()
    if low in ("unknown", "empty", "null", "none"):
        return stripped
    compact = "".join(ch for ch in low if ch.isalnum())
    if ambiguous_aliases and (low in ambiguous_aliases or (compact and compact in ambiguous_aliases)):
        unknown_champions.append(stripped)
        if ambiguous_champions is not None:
            ambiguous_champions.append(stripped)
        return stripped
    if low in aliases:
        return aliases[low]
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
    ambiguous_aliases: set[str] | None = None,
    ambiguous_champions: list[str] | None = None,
) -> dict[str, Any]:
    out = {}
    for key, value in row.items():
        if isinstance(value, str) and key in CHAMPION_STRING_KEYS:
            value = _resolve_champion(
                value, aliases, unknown_champions, ambiguous_aliases, ambiguous_champions
            )
        elif isinstance(value, dict):
            value = _normalize_row(
                value, aliases, unknown_champions, ambiguous_aliases, ambiguous_champions
            )
        elif isinstance(value, list):
            normalized = []
            for item in value:
                if isinstance(item, dict):
                    item = _normalize_row(
                        item, aliases, unknown_champions, ambiguous_aliases, ambiguous_champions
                    )
                elif isinstance(item, str) and key in CHAMPION_CONTAINER_KEYS:
                    item = _resolve_champion(
                        item, aliases, unknown_champions, ambiguous_aliases, ambiguous_champions
                    )
                normalized.append(item)
            value = normalized
        out[key] = value
    return out


def _sort_key(row: Any) -> tuple[int, int, int, int, str]:
    if not isinstance(row, dict):
        return (1, 0, 1, 0, "")
    pts = row.get("pts_ns")
    if pts is None:
        pts = row.get("vod_ns")
    frame = row.get("frame")
    kind = str(row.get("kind") or row.get("event_kind") or row.get("type") or "")
    has_pts = isinstance(pts, int) and not isinstance(pts, bool)
    has_frame = isinstance(frame, int) and not isinstance(frame, bool)
    return (0 if has_pts else 1, int(pts) if has_pts else 0, 0 if has_frame else 1, int(frame) if has_frame else 0, kind)


def canonicalize_document(
    doc: dict[str, Any],
    *,
    lexicon_path: pathlib.Path = DEFAULT_LEXICON,
    require_complete: bool = False,
    patch_registry_path: pathlib.Path | None = None,
    ruleset_id: str | None = None,
    patch_id: str | None = None,
    set_id: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    metadata = {}
    if ruleset_id or patch_id or set_id:
        if str(EVIDENCE_SCRIPTS) not in sys.path:
            sys.path.insert(0, str(EVIDENCE_SCRIPTS))
        import patch_registry

        registry = patch_registry.load_patch_registry(patch_registry_path or DEFAULT_PATCH_REGISTRY)
        matches = [p for p in registry.get("patches", [])
                   if (not ruleset_id or (p.get("ruleset_ref") or {}).get("ruleset_id") == ruleset_id)
                   and (not patch_id or p.get("patch_id") == patch_id)
                   and (not set_id or p.get("set_id") == set_id)]
        if len(matches) != 1:
            raise ValueError("Patch selector must resolve to exactly one registered ruleset")
        selected = matches[0]
        reg_resolved = pathlib.Path(patch_registry_path or DEFAULT_PATCH_REGISTRY).resolve()
        asset_root = reg_resolved.parent.parent if reg_resolved.parent.name == "contracts" else reg_resolved.parent
        lexicon_path = (asset_root / selected["lexicon_path"]).resolve()
        actual_sha = hashlib.sha256(lexicon_path.read_bytes().replace(b"\r\n", b"\n")).hexdigest().lower()
        expected_sha = str(selected.get("lexicon_sha256") or "").lower()
        if not expected_sha or actual_sha != expected_sha:
            raise ValueError(f"Lexicon sha256 mismatch for {lexicon_path}")
        metadata = {"ruleset_id": (selected.get("ruleset_ref") or {}).get("ruleset_id"),
                    "patch_id": selected.get("patch_id"), "set_id": selected.get("set_id"),
                    "lexicon_sha256": selected.get("lexicon_sha256")}
    lexicon = json.loads(lexicon_path.read_text(encoding="utf-8"))
    aliases = _champion_aliases(lexicon)
    ambiguous_aliases = _ambiguous_keys(lexicon)
    enums = lexicon.get("enums", {})
    if not set(ENUM_FIELDS.values()).issubset(enums):
        defaults = json.loads(DEFAULT_LEXICON.read_text(encoding="utf-8"))["enums"]
        enums = {**defaults, **enums}
    unknown_champions: list[str] = []
    ambiguous_champions: list[str] = []
    invariant_errors: list[str] = []
    invalid_enums: list[dict[str, Any]] = []
    missing_keys = []
    if require_complete:
        for key, expected_type in REQUIRED_SECTION_TYPES.items():
            if key not in doc:
                missing_keys.append(key)
            elif not isinstance(doc[key], expected_type):
                invariant_errors.append(f"{key}: expected {expected_type.__name__}")
    out, normalization_errors = _normalization_pass(doc, enums)
    invariant_errors.extend(normalization_errors)
    _validate_values(
        {key: value for key, value in out.items() if key != "_canonicalization_audit"},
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
            _normalize_row(row, aliases, unknown_champions, ambiguous_aliases, ambiguous_champions)
            if isinstance(row, dict)
            else row
            for row in seq
        ]
        normalized.sort(key=_sort_key)
        out[array_name] = normalized

    report = {
        "unknown_champions": sorted(set(unknown_champions)),
        "ambiguous_champions": sorted(set(ambiguous_champions)),
        "invariant_errors": invariant_errors,
        "invalid_enums": invalid_enums,
        "missing_keys": missing_keys,
        "valid": not (
            unknown_champions or ambiguous_champions or invariant_errors or invalid_enums or missing_keys
        ),
        "canonicalization_meta": metadata,
    }
    return out, report


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Canonicalize TFT VOD Vision JSON output")
    p.add_argument("input_json", help="Input raw JSON path")
    p.add_argument("--out", required=True, help="Output canonicalized JSON path")
    p.add_argument("--lexicon", default=str(DEFAULT_LEXICON))
    p.add_argument("--patch-registry", type=pathlib.Path, default=DEFAULT_PATCH_REGISTRY)
    p.add_argument("--ruleset-id")
    p.add_argument("--patch-id")
    p.add_argument("--set-id")
    p.add_argument("--require-complete", action="store_true", help="Require all long-VOD output sections")
    p.add_argument("--strict", action="store_true", help="Exit non-zero when validation fails")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    src = pathlib.Path(args.input_json)
    doc = json.loads(src.read_text(encoding="utf-8"))
    canonical, report = canonicalize_document(
        doc, lexicon_path=pathlib.Path(args.lexicon), require_complete=args.require_complete,
        patch_registry_path=args.patch_registry, ruleset_id=args.ruleset_id,
        patch_id=args.patch_id, set_id=args.set_id,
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
