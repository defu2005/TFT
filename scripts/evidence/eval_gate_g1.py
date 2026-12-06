#!/usr/bin/env python3
"""Evaluate Gate G1 on a sealed real holdout and write a JSON receipt.

Holdout rows use sha256, split, evidence_kind and an expected telemetry object.
Prediction rows use the same sha256 and a prediction telemetry object. Files
may be arrays or objects containing entries (holdout) or predictions. A field
can be a scalar (null for unknown) or a {status, value} object. Accuracy is the
fraction of holdout rows with every expected field correct.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from tempfile import NamedTemporaryFile
from pathlib import Path

SPLIT = "holdout-sealed"
DIGEST = re.compile(r"[0-9a-f]{64}", re.IGNORECASE)
STATUSES = ("unknown", "candidate", "known", "verified")


class PolicyViolationError(ValueError):
    """The evidence or telemetry violates the sealed holdout policy."""


class UnknownCoercionError(PolicyViolationError):
    """One or more numeric predictions replaced unknown telemetry."""

    def __init__(self, message, count):
        super().__init__(message)
        self.count = count


def is_numeric(value):
    if type(value) in (int, float):
        return math.isfinite(value)
    if isinstance(value, str):
        try:
            return math.isfinite(float(value))
        except ValueError:
            return False
    return False


def validate_provenance(row, *, required=False):
    for key, expected in (("split", SPLIT), ("evidence_kind", "real")):
        if (required or key in row) and row.get(key) != expected:
            raise PolicyViolationError(f"Gate G1 requires {key}={expected!r}, got {row.get(key)!r}.")


def read_rows(path, key):
    document = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(document, dict):
        validate_provenance(document)
        document = document.get(key)
    if not isinstance(document, list) or any(not isinstance(row, dict) for row in document):
        raise ValueError(f"{path}: expected a list of objects or an object with a {key} list.")
    return document


def index_rows(rows, *, holdout):
    indexed = {}
    for row in rows:
        validate_provenance(row, required=holdout)
        digest = row.get("sha256")
        if not isinstance(digest, str) or DIGEST.fullmatch(digest) is None:
            raise ValueError("Each sample must contain a 64-character sha256.")
        digest = digest.lower()
        if digest in indexed:
            raise ValueError(f"Duplicate sample sha256: {digest}.")
        indexed[digest] = row
    return indexed


def field_state(field, value, unknown, *, defer_numeric_coercion=False):
    status = None
    if isinstance(value, dict):
        status = value.get("status")
        if status not in STATUSES or "value" not in value:
            raise ValueError(f"{field}: expected a valid status and value.")
        value = value["value"]

    if value is not None and type(value) not in (bool, int, float, str):
        raise ValueError(f"{field}: expected a scalar telemetry value.")
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError(f"{field}: expected a finite telemetry value.")

    if unknown is False and (value is None or status == "unknown"):
        raise PolicyViolationError(f"{field}: conflicting unknown flag and telemetry state.")
    if unknown or status == "unknown":
        if defer_numeric_coercion and status in (None, "unknown") and is_numeric(value):
            return "unknown", value
        if value is not None:
            raise PolicyViolationError(f"{field}: unknown telemetry must remain null, got {value!r}.")
        if status not in (None, "unknown"):
            raise PolicyViolationError(f"{field}: unknown telemetry cannot have status {status!r}.")
    if value is None:
        if status not in (None, "unknown"):
            raise ValueError(f"{field}: status {status!r} requires a value.")
        status = "unknown"
    return status, value


def unknown_flag_field(key):
    if key.endswith("_unknown"):
        return key.removesuffix("_unknown")
    return {"hudGoldUnknown": "gold", "hudLevelUnknown": "level"}.get(key)


def telemetry_status(row, key):
    top_status = row.get("status")
    if top_status is not None and top_status not in STATUSES:
        raise ValueError(f"{key}: invalid status {top_status!r}.")
    telemetry = row.get(key)
    nested_status = None
    if isinstance(telemetry, dict) and "status" in telemetry:
        raw_nested = telemetry["status"]
        if not isinstance(raw_nested, dict):
            if raw_nested not in STATUSES:
                raise ValueError(f"{key}.status: invalid status {raw_nested!r}.")
            nested_status = raw_nested
    if top_status is not None and nested_status is not None and top_status != nested_status:
        raise PolicyViolationError(
            f"{key}: conflicting status metadata {top_status!r} vs {nested_status!r}."
        )
    return top_status if top_status is not None else nested_status


def telemetry_fields(row, key):
    telemetry = row.get(key)
    if not isinstance(telemetry, dict):
        raise ValueError(f"Sample {row['sha256']} requires a {key} object.")

    unknown_flags = {}
    for source in (row, telemetry):
        for name, flag in source.items():
            field = unknown_flag_field(name)
            if not field:
                continue
            if not isinstance(flag, bool):
                raise ValueError(f"{name}: expected a boolean unknown flag.")
            if unknown_flags.setdefault(field, flag) != flag:
                raise PolicyViolationError(f"{field}: conflicting unknown flags.")

    result = {
        field: field_state(field, value, unknown_flags.get(field),
                           defer_numeric_coercion=key == "prediction")
        for field, value in telemetry.items()
        if unknown_flag_field(field) is None
        and not (field == "status" and not isinstance(value, dict))
    }
    for field, flag in unknown_flags.items():
        if flag:
            result.setdefault(field, ("unknown", None))
    return result


def score_sample(expected, predicted, *, row_status=None, prediction_status=None):
    coercions = [
        field for field, (status, value) in predicted.items()
        if (status == "unknown" or expected.get(field, (None, None))[0] == "unknown")
        and is_numeric(value)
    ]
    if coercions:
        raise UnknownCoercionError(
            f"{', '.join(coercions)}: unknown telemetry was coerced to a numeric value.",
            len(coercions),
        )

    candidate = row_status == "candidate" or any(
        status == "candidate" for status, _ in expected.values()
    )
    if candidate and (prediction_status == "verified" or any(
            status == "verified" for status, _ in predicted.values())):
        raise PolicyViolationError("candidate telemetry was labeled verified.")

    correct = bool(expected)
    for field, (reference_status, reference_value) in expected.items():
        if field not in predicted:
            correct = False
            continue
        status, value = predicted[field]
        if (reference_value != value
                or isinstance(reference_value, bool) != isinstance(value, bool)
                or (reference_status is not None and reference_status != status)):
            correct = False
    return correct


def evaluate(holdout_manifest, predictions, *, min_accuracy=0.90, max_unknown_coercion=0,
             min_samples=50, require_ruleset_isolation=False):
    if not 0 <= min_accuracy <= 1 or not 0 <= max_unknown_coercion <= 1 or min_samples < 1:
        raise ValueError("Accuracy and coercion thresholds must be in [0, 1] and min_samples must be positive.")

    holdout_doc = json.loads(holdout_manifest.read_text(encoding="utf-8"))
    prediction_doc = json.loads(predictions.read_text(encoding="utf-8"))
    holdout_v2 = isinstance(holdout_doc, dict) and holdout_doc.get("schema") == "tft.evidence.manifest.v2"
    for label, document in (("holdout", holdout_doc), ("prediction", prediction_doc)):
        if not isinstance(document, dict):
            continue
        if document.get("evidence_kind") == "synthetic":
            raise PolicyViolationError(f"Gate G1 rejects synthetic {label} documents.")
        declared_split = document.get("split")
        if declared_split is not None and declared_split != SPLIT:
            raise PolicyViolationError(f"Gate G1 requires {label} document split={SPLIT!r}, got {declared_split!r}.")
    holdout_rows = holdout_doc.get("entries") if isinstance(holdout_doc, dict) else holdout_doc
    prediction_rows = prediction_doc.get("predictions") if isinstance(prediction_doc, dict) else prediction_doc
    if not isinstance(holdout_rows, list) or not isinstance(prediction_rows, list):
        raise ValueError("Expected entries and predictions lists")
    if any(not isinstance(row, dict) for row in holdout_rows):
        raise ValueError("Every holdout row must be a JSON object.")
    if any(not isinstance(row, dict) for row in prediction_rows):
        raise ValueError("Every prediction row must be a JSON object.")
    if holdout_v2:
        for row in holdout_rows:
            if row.get("patch_status") not in {"resolved", "pinned"}:
                raise PolicyViolationError(
                    f"tft.evidence.manifest.v2 holdout requires patch_status='resolved' or 'pinned', got {row.get('patch_status')!r}."
                )
    holdout = index_rows(holdout_rows, holdout=True)
    predicted_rows = index_rows(prediction_rows, holdout=False)
    isolation = require_ruleset_isolation or (isinstance(holdout_doc, dict) and holdout_doc.get("schema") == "tft.evidence.manifest.v2") or any(
        isinstance(row, dict) and row.get("ruleset_id") for row in holdout_rows
    )
    if isolation:
        for digest, row in holdout.items():
            if row.get("patch_status") in {"ambiguous", "unresolved", "conflict", "rejected_mode"}:
                raise PolicyViolationError(f"ruleset isolation rejects patch_status={row.get('patch_status')!r} for {digest}")
            if not isinstance(row.get("ruleset_id"), str) or not row["ruleset_id"].strip():
                raise PolicyViolationError(f"ruleset isolation requires ruleset_id for {digest}")
            prediction = predicted_rows.get(digest)
            if prediction is not None:
                if prediction.get("patch_status") in {"ambiguous", "unresolved", "conflict", "rejected_mode"}:
                    raise PolicyViolationError(f"ruleset isolation rejects prediction patch_status for {digest}")
                if prediction.get("ruleset_id") != row["ruleset_id"]:
                    raise PolicyViolationError(f"cross_ruleset_mismatch: {digest} ground truth={row['ruleset_id']!r} prediction={prediction.get('ruleset_id')!r}")
    extra = predicted_rows.keys() - holdout.keys()
    if extra:
        raise PolicyViolationError(f"Prediction sha256 {min(extra)} is outside the sealed holdout.")

    count = len(holdout)
    correct = 0
    unknown_coercion = 0
    first_coercion = None
    strata = {}
    for digest, row in holdout.items():
        if isolation:
            rid = row["ruleset_id"]
            strata.setdefault(rid, {"samples": 0, "correct_count": 0, "unknown_coercions": 0})["samples"] += 1
        row_status = telemetry_status({"expected": {}, **row}, "expected")
        expected = telemetry_fields({"expected": {}, **row}, "expected")
        if count >= min_samples and not expected:
            raise ValueError(f"Holdout sample {digest} requires expected telemetry for scoring.")
        if digest in predicted_rows:
            prediction = predicted_rows[digest]
            predicted = telemetry_fields(prediction, "prediction")
            prediction_status = telemetry_status(prediction, "prediction")
            try:
                scored = score_sample(
                    expected, predicted, row_status=row_status,
                    prediction_status=prediction_status,
                )
                correct += scored
                if isolation and scored:
                    strata[row["ruleset_id"]]["correct_count"] += 1
            except UnknownCoercionError as exc:
                unknown_coercion += exc.count
                if isolation: strata[row["ruleset_id"]]["unknown_coercions"] += exc.count
                if first_coercion is None:
                    first_coercion = f"Sample {digest}: {exc}"
            except PolicyViolationError as exc:
                raise PolicyViolationError(f"Sample {digest}: {exc}") from exc

    if unknown_coercion:
        message = first_coercion
        if unknown_coercion > max_unknown_coercion:
            message += f" Coercion count {unknown_coercion} exceeds {max_unknown_coercion:g}."
        raise UnknownCoercionError(message, unknown_coercion)

    accuracy = correct / count if count >= min_samples else None
    per_ruleset = {}
    if isolation:
        for rid, metrics in sorted(strata.items()):
            samples = metrics["samples"]
            ruleset_accuracy = metrics["correct_count"] / samples if samples else None
            ruleset_passed = samples >= min_samples and ruleset_accuracy is not None and ruleset_accuracy >= min_accuracy and metrics["unknown_coercions"] == 0
            per_ruleset[rid] = {**metrics, "accuracy": ruleset_accuracy, "passed": ruleset_passed}
    if isolation and per_ruleset:
        failed_stratum = any(row["samples"] >= min_samples and not row["passed"] for row in per_ruleset.values())
        all_strata_passed = all(row["samples"] >= min_samples and row["passed"] for row in per_ruleset.values())
        if failed_stratum:
            decision = "FAIL"
        elif all_strata_passed and accuracy is not None and accuracy >= min_accuracy and unknown_coercion == 0:
            decision = "PASS"
        else:
            decision = "INSUFFICIENT_REAL_DATA"
    elif accuracy is None:
        decision = "INSUFFICIENT_REAL_DATA"
    elif accuracy >= min_accuracy and (not isolation or (per_ruleset and all(row["passed"] for row in per_ruleset.values()))):
        decision = "PASS"
    elif isolation and per_ruleset and any(row["accuracy"] is None for row in per_ruleset.values()):
        decision = "INSUFFICIENT_REAL_DATA"
    else:
        decision = "FAIL"

    receipt = {
        "gate": "G1",
        "decision": decision,
        "order1_a06_a10_unwired": decision != "PASS",
        "evidence_kind": "real",
        "split": SPLIT,
        "sample_count": count,
        "prediction_count": len(predicted_rows),
        "correct_count": correct if accuracy is not None else None,
        "accuracy": accuracy,
        "unknown_coercion": unknown_coercion,
        "min_samples": min_samples,
        "min_accuracy": min_accuracy,
        "max_unknown_coercion": max_unknown_coercion,
    }
    if isolation:
        receipt["per_ruleset"] = per_ruleset
    return receipt


def write_receipt(path, receipt):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8") as handle:
            temporary = Path(handle.name)
            json.dump(receipt, handle, indent=2)
            handle.write("\n")
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--holdout-manifest", required=True, type=Path)
    parser.add_argument("--predictions", required=True, type=Path)
    parser.add_argument("--min-accuracy", type=float, default=0.90)
    parser.add_argument("--max-unknown-coercion", type=float, default=0,
                        help="Receipt threshold. Any actual coercion is a policy error.")
    parser.add_argument("--min-samples", type=int, default=50)
    parser.add_argument("--strict-pass", action="store_true",
                        help="Exit with status 1 unless the decision is PASS.")
    parser.add_argument("--require-ruleset-isolation", action="store_true")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)

    try:
        if args.output.resolve() in (args.holdout_manifest.resolve(), args.predictions.resolve()):
            raise ValueError("--output must be separate from both inputs.")
        try:
            receipt = evaluate(
                args.holdout_manifest, args.predictions, min_accuracy=args.min_accuracy,
                max_unknown_coercion=args.max_unknown_coercion, min_samples=args.min_samples,
                require_ruleset_isolation=args.require_ruleset_isolation,
            )
        except (OSError, ValueError) as exc:
            print(f"Gate G1 rejected: {exc}", file=sys.stderr)
            receipt = {
                "gate": "G1",
                "decision": "FAIL",
                "order1_a06_a10_unwired": True,
                "error": str(exc),
            }
            if isinstance(exc, UnknownCoercionError):
                receipt["unknown_coercion"] = exc.count
                receipt["max_unknown_coercion"] = args.max_unknown_coercion
        write_receipt(args.output, receipt)
    except (OSError, ValueError) as exc:
        print(f"Gate G1 receipt error: {exc}", file=sys.stderr)
        return 1
    if args.strict_pass:
        return int(receipt["decision"] != "PASS")
    return int(receipt["decision"] == "FAIL")


if __name__ == "__main__":
    sys.exit(main())
