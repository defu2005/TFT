"""Audit and optionally prune colliding local vision digit prototypes."""

from __future__ import annotations

import argparse
import copy
import json
import math
from collections.abc import Mapping
from pathlib import Path
import statistics
import sys
from typing import Any


PACKAGE_ROOT = Path(__file__).resolve().parents[1]
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))

from tft_local_vision.digit_reader import PATCH_DIM, _zero_mean_unit_l2  # noqa: E402


AUDIT_SCHEMA = "tft.local_vision.template_audit.v1"
UNKNOWN_POLICY = "unknown != 0"


def guard_template_path(path: str | Path) -> None:
    """Reject any path that names sealed holdout data, without case sensitivity."""
    path_text = str(path).casefold()
    if "holdout-sealed" in path_text or "holdout_sealed" in path_text:
        raise ValueError("sealed holdout paths are not allowed")


def _validate_float(name: str, value: float) -> None:
    if isinstance(value, bool) or not isinstance(value, float) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite, non-bool float")


def _validated_templates(payload: Mapping[str, Any]) -> dict[str, list[tuple[int, list[float]]]]:
    if not isinstance(payload, Mapping):
        raise ValueError("payload must be a mapping")
    for k, v in payload.items():
        if isinstance(v, (str, Path)):
            guard_template_path(v)
    templates = payload.get("templates")
    if not isinstance(templates, Mapping):
        raise ValueError("payload 'templates' field must be a mapping")

    normalized: dict[str, list[tuple[int, list[float]]]] = {}
    for digit, prototypes in templates.items():
        if not isinstance(digit, str) or digit not in {str(number) for number in range(10)}:
            raise ValueError("template keys must be digit strings from '0' to '9'")
        if not isinstance(prototypes, list):
            raise ValueError(f"templates[{digit!r}] must be a list")
        valid: list[tuple[int, list[float]]] = []
        for index, vector in enumerate(prototypes):
            if not isinstance(vector, (list, tuple)) or len(vector) != PATCH_DIM:
                continue
            if any(isinstance(value, bool) or not isinstance(value, (int, float)) for value in vector):
                continue
            numeric: list[float] = []
            overflow = False
            for value in vector:
                try:
                    fval = float(value)
                except OverflowError:
                    overflow = True
                    break
                if not math.isfinite(fval):
                    overflow = True
                    break
                numeric.append(fval)
            if overflow:
                continue
            max_abs = max((abs(x) for x in numeric), default=0.0)
            if max_abs > 1e100:
                numeric = [x / max_abs for x in numeric]
            valid.append((index, _zero_mean_unit_l2(numeric)))
        normalized[digit] = valid
    return normalized


def _centroid(vectors: list[list[float]]) -> list[float]:
    if not vectors:
        return []
    return _zero_mean_unit_l2([sum(vector[i] for vector in vectors) / len(vectors) for i in range(PATCH_DIM)])


def _similarity(left: list[float], right: list[float]) -> float:
    if not left or not right:
        return 0.0
    return max(-1.0, min(1.0, sum(a * b for a, b in zip(left, right))))


def audit_digit_templates(
    payload: Mapping[str, Any],
    *,
    cross_class_threshold: float = 0.90,
    margin: float = 0.05,
) -> dict[str, Any]:
    """Find prototypes that match another digit better than their own class."""
    _validate_float("cross_class_threshold", cross_class_threshold)
    _validate_float("margin", margin)
    templates = _validated_templates(payload)
    flagged: list[dict[str, Any]] = []
    total = sum(len(rows) for rows in templates.values())

    for digit, rows in templates.items():
        for position, (index, vector) in enumerate(rows):
            other_own = [candidate for candidate_position, (_, candidate) in enumerate(rows) if candidate_position != position]
            own_sim = _similarity(vector, _centroid(other_own)) if other_own else 0.0
            alternatives = []
            for other_digit, other_rows in templates.items():
                if other_digit == digit or not other_rows:
                    continue
                prototype_scores = [_similarity(vector, candidate) for _, candidate in other_rows]
                # A median avoids letting one contaminated prototype in another class
                # pull its whole class centroid toward the candidate.
                alternatives.append((statistics.median(prototype_scores), other_digit))
            if alternatives:
                best_other_sim, best_other_digit = max(alternatives, key=lambda item: (item[0], item[1]))
            else:
                best_other_sim, best_other_digit = 0.0, None

            reasons: list[str] = []
            if best_other_sim - own_sim >= margin:
                reasons.append("other_digit_margin")
            if best_other_sim >= cross_class_threshold and own_sim < 0.80:
                reasons.append("strong_cross_class_match")
            if reasons:
                flagged.append(
                    {
                        "digit": digit,
                        "index": index,
                        "own_sim": own_sim,
                        "best_other_digit": best_other_digit,
                        "best_other_sim": best_other_sim,
                        "reason": ";".join(reasons),
                    }
                )

    return {
        "schema": AUDIT_SCHEMA,
        "unknown_policy": UNKNOWN_POLICY,
        "total_prototypes": total,
        "flagged_count": len(flagged),
        "flagged": flagged,
    }


def prune_colliding_prototypes(
    payload: Mapping[str, Any],
    *,
    min_prototypes_per_digit: int = 2,
    cross_class_threshold: float = 0.90,
    margin: float = 0.05,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Remove highest-risk flagged prototypes while preserving each digit's floor."""
    if isinstance(min_prototypes_per_digit, bool) or not isinstance(min_prototypes_per_digit, int):
        raise ValueError("min_prototypes_per_digit must be an integer")
    if min_prototypes_per_digit < 0:
        raise ValueError("min_prototypes_per_digit must be non-negative")
    report = audit_digit_templates(
        payload,
        cross_class_threshold=cross_class_threshold,
        margin=margin,
    )
    cleaned = copy.deepcopy(dict(payload))
    templates = cleaned["templates"]
    original_templates = payload["templates"]

    flagged = sorted(
        report["flagged"],
        key=lambda row: (
            -(row["best_other_sim"] - row["own_sim"]),
            -row["best_other_sim"],
            row["digit"],
            row["index"],
        ),
    )
    removed: dict[str, set[int]] = {}
    removed_rows: list[dict[str, Any]] = []
    for row in flagged:
        digit = row["digit"]
        already_removed = removed.setdefault(digit, set())
        if len(original_templates[digit]) - len(already_removed) <= min_prototypes_per_digit:
            continue
        already_removed.add(row["index"])
        removed_rows.append({"digit": digit, "index": row["index"], "reason": row["reason"]})

    for digit, indices in removed.items():
        templates[digit] = [value for index, value in enumerate(templates[digit]) if index not in indices]

    if "counts" in cleaned:
        counts = cleaned["counts"]
        if not isinstance(counts, Mapping):
            raise ValueError("payload 'counts' field must be a mapping when present")
        cleaned["counts"] = dict(counts)
        for digit in templates:
            if digit in cleaned["counts"]:
                cleaned["counts"][digit] = len(templates[digit])

    report["pruned_count"] = len(removed_rows)
    report["pruned"] = removed_rows
    report["kept_due_to_floor"] = len(report["flagged"]) - len(removed_rows)
    cleaned["audit_pruned"] = {
        "schema": AUDIT_SCHEMA,
        "pruned_count": len(removed_rows),
        "pruned": removed_rows,
        "min_prototypes_per_digit": min_prototypes_per_digit,
    }
    return cleaned, report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="input digit template JSON")
    parser.add_argument("--output", help="write cleaned templates to this path")
    parser.add_argument("--report", help="write audit report to this path")
    parser.add_argument("--min-prototypes", type=int, default=2, help="minimum prototypes to keep per digit")
    args = parser.parse_args(argv)

    try:
        for path in (args.input, args.output, args.report):
            if path is not None:
                guard_template_path(path)
        payload = json.loads(Path(args.input).read_text(encoding="utf-8"))
        if not isinstance(payload, Mapping):
            raise ValueError("Digit template model JSON payload must be an object")
        if args.output:
            cleaned, report = prune_colliding_prototypes(
                payload,
                min_prototypes_per_digit=args.min_prototypes,
            )
            Path(args.output).write_text(json.dumps(cleaned, indent=2) + "\n", encoding="utf-8")
        else:
            report = audit_digit_templates(payload)
        rendered_report = json.dumps(report, indent=2) + "\n"
        if args.report:
            Path(args.report).write_text(rendered_report, encoding="utf-8")
        else:
            sys.stdout.write(rendered_report)
    except (OSError, json.JSONDecodeError, ValueError) as error:
        parser.error(str(error))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
