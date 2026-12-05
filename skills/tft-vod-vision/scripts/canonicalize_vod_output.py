#!/usr/bin/env python3
"""Canonicalize and gate-check TFT VOD Vision JSON output against Set 19 lexicon & invariants."""

from __future__ import annotations

import argparse
import json
import pathlib
import sys
from typing import Any

SKILL_ROOT = pathlib.Path(__file__).resolve().parents[1]
DEFAULT_LEXICON = SKILL_ROOT / "references" / "set19-lexicon.json"

UNKNOWN_NEVER_ZERO_FIELDS = ("gold", "level", "price")
SORTABLE_ARRAYS = ("timeline", "events", "boundary_candidates", "snapshots")
CHAMPION_CONTAINER_KEYS = ("shop", "board", "bench", "units")
CHAMPION_STRING_KEYS = ("champion", "champion_id", "unit", "unit_id", "championName", "riotId")


def load_champion_aliases(lexicon_path: pathlib.Path = DEFAULT_LEXICON) -> dict[str, str]:
    doc = json.loads(lexicon_path.read_text(encoding="utf-8"))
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


def _normalize_row(
    row: dict[str, Any],
    aliases: dict[str, str],
    unknown_champions: list[str],
    invariant_errors: list[str],
    context: str,
) -> dict[str, Any]:
    out = dict(row)
    row_status = out.get("status")
    for field in UNKNOWN_NEVER_ZERO_FIELDS:
        val = out.get(field)
        field_status = out.get(f"{field}_status", row_status)
        if isinstance(val, (int, float)) and not isinstance(val, bool) and val == 0:
            if field_status is not None and field_status != "observed":
                invariant_errors.append(
                    f"{context}: field '{field}' is 0 when status='{field_status}' (unknown != 0)"
                )

    for key in CHAMPION_STRING_KEYS:
        if isinstance(out.get(key), str):
            out[key] = _resolve_champion(out[key], aliases, unknown_champions)

    for container in CHAMPION_CONTAINER_KEYS:
        seq = out.get(container)
        if not isinstance(seq, list):
            continue
        new_seq: list[Any] = []
        for idx, item in enumerate(seq):
            if isinstance(item, str):
                new_seq.append(_resolve_champion(item, aliases, unknown_champions))
            elif isinstance(item, dict):
                new_seq.append(
                    _normalize_row(
                        item,
                        aliases,
                        unknown_champions,
                        invariant_errors,
                        f"{context}.{container}[{idx}]",
                    )
                )
            else:
                new_seq.append(item)
        out[container] = new_seq

    return out


def _sort_key(row: Any) -> tuple[int, int, str]:
    if not isinstance(row, dict):
        return (10**18, 10**18, "")
    pts = row.get("pts_ns")
    if pts is None:
        pts = row.get("vod_ns")
    frame = row.get("frame")
    kind = str(row.get("kind") or row.get("type") or "")
    pts_key = int(pts) if isinstance(pts, int) and not isinstance(pts, bool) else 10**18
    frame_key = int(frame) if isinstance(frame, int) and not isinstance(frame, bool) else 10**18
    return (pts_key, frame_key, kind)


def canonicalize_document(
    doc: dict[str, Any],
    *,
    lexicon_path: pathlib.Path = DEFAULT_LEXICON,
) -> tuple[dict[str, Any], dict[str, Any]]:
    aliases = load_champion_aliases(lexicon_path)
    unknown_champions: list[str] = []
    invariant_errors: list[str] = []
    out = dict(doc)

    for array_name in SORTABLE_ARRAYS:
        seq = out.get(array_name)
        if not isinstance(seq, list):
            continue
        normalized = [
            _normalize_row(
                row,
                aliases,
                unknown_champions,
                invariant_errors,
                f"{array_name}[{idx}]",
            )
            if isinstance(row, dict)
            else row
            for idx, row in enumerate(seq)
        ]
        normalized.sort(key=_sort_key)
        out[array_name] = normalized

    report = {
        "unknown_champions": sorted(set(unknown_champions)),
        "invariant_errors": invariant_errors,
        "valid": not unknown_champions and not invariant_errors,
    }
    return out, report


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Canonicalize TFT VOD Vision JSON output")
    p.add_argument("input_json", help="Input raw JSON path")
    p.add_argument("--out", required=True, help="Output canonicalized JSON path")
    p.add_argument("--lexicon", default=str(DEFAULT_LEXICON))
    p.add_argument("--strict", action="store_true", help="Exit non-zero on unknown IDs or invariant errors")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    src = pathlib.Path(args.input_json)
    doc = json.loads(src.read_text(encoding="utf-8"))
    canonical, report = canonicalize_document(doc, lexicon_path=pathlib.Path(args.lexicon))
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
