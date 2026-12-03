"""Compare a scoped, ordered trace against independently annotated observations.
Unknown fields are omitted, never treated as zero. No auto-alignment or fitting.
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path

FIELDS = {"raw_mhp", "damage_mhp", "shield_mhp", "hp_before_mhp", "hp_after_mhp", "actor_mana_m", "critical", "col", "row"}
KINDS = {"move", "wait", "cast", "attack_start", "attack_hit", "spell_hit", "cancel", "death"}

def compare(trace, evidence, scenario, video=None, allow_synthetic=False):
    doc = json.loads(Path(evidence).read_text())
    if doc.get("schema") != "tft.combat.evidence.v1":
        raise ValueError("unsupported schema")
    source = doc["source"]
    kind = source["kind"]
    if kind not in {"synthetic", "video"}:
        raise ValueError("invalid source kind")
    if kind == "synthetic" and not allow_synthetic:
        raise ValueError("synthetic evidence requires --allow-synthetic")
    if hashlib.sha256(Path(scenario).read_bytes()).hexdigest() != doc["scenario_sha256"]:
        raise ValueError("scenario hash mismatch")
    if kind == "video":
        for key in ("set", "patch", "url", "rights", "annotator", "sha256"):
            if not source.get(key):
                raise ValueError("missing video provenance: " + key)
        if video is None:
            raise ValueError("video missing")
        with open(video, "rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != source["sha256"]:
                raise ValueError("video hash mismatch")
    scope = doc["scope"]
    start, end = scope["start_ms"], scope["end_ms"]
    actors = scope["actors"]
    kinds = set(scope["kinds"])
    if not (0 <= start <= end and actors and kinds and kinds <= KINDS):
        raise ValueError("invalid scope")
    def in_scope(e):
        return start <= int(e["ms"]) <= end and int(e["actor"]) in actors and e["kind"] in kinds
    with open(trace, newline="") as f:
        observed = [r for r in csv.DictReader(f, delimiter="\t") if in_scope(r)]
    labels = doc["events"]
    errors, compared, unknown = [], 0, 0
    if not labels:
        raise ValueError("no labels")
    if len(labels) != len(observed):
        errors.append({"event_count_expected": len(labels), "event_count_actual": len(observed)})
    last = -1
    for i, e in enumerate(labels):
        lo, hi = e["min_ms"], e["max_ms"]
        if not (start <= lo <= hi <= end and lo >= last and e["actor"] in actors and e["kind"] in kinds):
            raise ValueError(f"invalid label {i}")
        last = lo
        if kind == "video" and (not isinstance(e.get("frame"), int) or e["frame"] < 0):
            raise ValueError(f"missing frame index on label {i}")
        fields = e.get("fields", {})
        if not set(fields) <= FIELDS:
            raise ValueError(f"unknown label fields {i}")
        unknown += len(FIELDS - set(fields))
        if i >= len(observed):
            continue
        a = observed[i]
        for key in ("actor", "target", "kind"):
            actual = a[key] if key == "kind" else int(a[key])
            if actual != e[key]:
                errors.append({"index": i, "field": key, "expected": e[key], "actual": actual})
        if not lo <= int(a["ms"]) <= hi:
            errors.append({"index": i, "field": "ms", "expected": [lo, hi], "actual": int(a["ms"])})
        for key, value in fields.items():
            bounds = [value, value] if isinstance(value, int) else value
            if not (isinstance(bounds, list) and len(bounds) == 2 and all(isinstance(v, int) for v in bounds) and bounds[0] <= bounds[1]):
                raise ValueError(f"invalid bounds {i}: {key}")
            compared += 1
            if not bounds[0] <= int(a[key]) <= bounds[1]:
                errors.append({"index": i, "field": key, "expected": bounds, "actual": int(a[key])})
    if compared == 0:
        errors.append({"reason": "no numeric fields compared"})
    return {"schema": "tft.combat.comparison.v1", "source_kind": kind, "status": "fail" if errors else "match_within_declared_scope", "expected_events": len(labels), "actual_events": len(observed), "numeric_fields_compared": compared, "unlabelled_field_slots": unknown, "errors": errors}

def main():
    p = argparse.ArgumentParser()
    p.add_argument("trace"); p.add_argument("evidence"); p.add_argument("scenario")
    p.add_argument("--video"); p.add_argument("--allow-synthetic", action="store_true")
    a = p.parse_args()
    try:
        report = compare(a.trace, a.evidence, a.scenario, a.video, a.allow_synthetic)
    except (ValueError, KeyError, TypeError, OSError) as e:
        report = {"status": "invalid", "error": str(e)}
    print(json.dumps(report, indent=2))
    return 0 if report["status"] == "match_within_declared_scope" else 1

if __name__ == "__main__":
    raise SystemExit(main())
