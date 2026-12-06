#!/usr/bin/env python3
"""Compare canonical TFT VOD runs before promoting a ChatGPT Web output."""

from __future__ import annotations

import argparse
import json
import pathlib
from collections.abc import Iterator
from itertools import combinations
from typing import Any

from canonicalize_vod_output import DEFAULT_LEXICON, canonicalize_document
import sanity_check_vod_output

TIMELINE_FIELDS = ("gold", "level", "stage", "shop")
TIMELINE_CONTAINERS = ("hud", "economy", "player", "state")


def _timeline_fields(row: dict[str, Any]) -> dict[str, Any]:
    fields = {field: row[field] for field in TIMELINE_FIELDS if field in row}
    for container in TIMELINE_CONTAINERS:
        nested = row.get(container)
        if isinstance(nested, dict):
            for field, value in _timeline_fields(nested).items():
                fields.setdefault(field, value)
    return fields


def _rows(doc: dict[str, Any], section: str) -> dict[str, list[tuple[int, Any]]]:
    rows = doc.get(section, [])
    if not isinstance(rows, list):
        raise ValueError(f"{section} must be an array")
    groups: dict[str, list[tuple[int, Any]]] = {}
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(f"{section}[{index}] must be an object")
        pts = row.get("pts_ns")
        if pts is None:
            pts = row.get("vod_ns")
        if type(pts) is not int:
            raise ValueError(f"{section}[{index}] needs integer pts_ns or vod_ns")
        if section == "events":
            kind = row.get("kind") or row.get("event_kind") or row.get("type")
            if not isinstance(kind, str) or not kind:
                raise ValueError(f"{section}[{index}] needs an event kind")
            groups.setdefault(kind, []).append((pts, kind))
        else:
            groups.setdefault("timeline", []).append((pts, _timeline_fields(row)))
    for group in groups.values():
        group.sort(key=lambda row: row[0])
    return groups


def _align(
    left: list[tuple[int, Any]], right: list[tuple[int, Any]], tolerance_ns: int,
) -> Iterator[tuple[tuple[int, Any] | None, tuple[int, Any] | None]]:
    """Match sorted rows one-to-one in timestamp order, retaining unmatched rows."""
    i = j = 0
    while i < len(left) and j < len(right):
        a, b = left[i], right[j]
        if a[0] < b[0] - tolerance_ns:
            yield a, None
            i += 1
        elif b[0] < a[0] - tolerance_ns:
            yield None, b
            j += 1
        else:
            yield a, b
            i += 1
            j += 1
    for row in left[i:]:
        yield row, None
    for row in right[j:]:
        yield None, row


def _compare(left, right, tolerance_ns: int) -> tuple[int, list[dict[str, Any]]]:
    agreements = 0
    conflicts = []
    for section in ("events", "timeline"):
        unmatched_field = "event_kind" if section == "events" else "timeline"
        for group in sorted(left[section].keys() | right[section].keys()):
            rows_a = left[section].get(group, [])
            rows_b = right[section].get(group, [])
            for a, b in _align(rows_a, rows_b, tolerance_ns):
                if a is None:
                    pts, value_b = b
                    comparisons = [(unmatched_field, None, value_b)]
                elif b is None:
                    pts, value_a = a
                    comparisons = [(unmatched_field, value_a, None)]
                elif section == "events":
                    agreements += 1
                    continue
                else:
                    pts, fields_a = a
                    _, fields_b = b
                    comparisons = [
                        (field, fields_a.get(field), fields_b.get(field))
                        for field in TIMELINE_FIELDS
                        if field in fields_a or field in fields_b
                    ]
                for field, value_a, value_b in comparisons:
                    if value_a == value_b:
                        agreements += 1
                    else:
                        conflicts.append({
                            "pts_ns": pts, "field": field, "run_a_val": value_a, "run_b_val": value_b,
                        })
    return agreements, conflicts


def check_consistency(paths: list[pathlib.Path], tolerance_ns: int, lexicon: pathlib.Path) -> dict[str, Any]:
    report = {"verdict": "NEEDS_RECHECK", "agreement_rate": None, "errors": [], "conflicts": [], "pairs": []}
    runs = []
    for path in paths:
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(doc, dict):
                raise ValueError("run must be an object")
            canonical, audit = canonicalize_document(doc, lexicon_path=lexicon, require_complete=True)
            if canonical.get("timeline", []) == [] and canonical.get("events", []) == []:
                report["errors"].append({"run": str(path), "reason": "empty_run_cannot_promote"})
                return report
            if not audit["valid"]:
                report["errors"].append({"run": str(path), "canonicalization": audit})
                return report
            sanity = sanity_check_vod_output.validate_document(canonical, lexicon_path=lexicon)
            if not sanity["valid"]:
                report["errors"].append({"run": str(path), "sanity_check": sanity})
                return report
            rows = {section: _rows(canonical, section) for section in ("events", "timeline")}
        except (OSError, ValueError) as error:
            report["errors"].append({"run": str(path), "error": str(error)})
            return report
        runs.append((str(path), rows))

    agreements = 0
    for (i, (path_a, left)), (j, (path_b, right)) in combinations(enumerate(runs), 2):
        pair_agreements, pair_conflicts = _compare(left, right, tolerance_ns)
        report["pairs"].append({"run_a": path_a, "run_b": path_b, "conflict_count": len(pair_conflicts)})
        report["conflicts"].extend({**conflict, "pair": [i, j]} for conflict in pair_conflicts)
        agreements += pair_agreements
    comparisons = agreements + len(report["conflicts"])
    report["agreement_rate"] = agreements / comparisons if comparisons else 1.0
    if not report["conflicts"]:
        report["verdict"] = "PROMOTE_CANONICAL"
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=pathlib.Path, nargs="+")
    parser.add_argument("--pts-tolerance-ms", type=int, default=100)
    parser.add_argument("--strict", action="store_true", help="Exit non-zero when recheck is needed")
    parser.add_argument("--lexicon", type=pathlib.Path, default=DEFAULT_LEXICON)
    args = parser.parse_args(argv)
    if len(args.runs) < 2:
        parser.error("at least two runs are required")
    if args.pts_tolerance_ms < 0:
        parser.error("--pts-tolerance-ms must be nonnegative")

    report = check_consistency(args.runs, args.pts_tolerance_ms * 1_000_000, args.lexicon)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return int(args.strict and report["verdict"] == "NEEDS_RECHECK")


if __name__ == "__main__":
    raise SystemExit(main())
