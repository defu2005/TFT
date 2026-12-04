"""A24 PREP_ONLY: finite-grid falsification on synthetic calibration data."""
import argparse
import hashlib
import json
import math
from pathlib import Path

VERSION = "a24.mock.v1"
REGISTRY = (("scale", (1, 2, 3, 4)), ("offset", (0, 1, 2, 3, 4, 5, 6)))
LIMIT = 10**9


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=True, allow_nan=False).encode()).hexdigest()


def check_seal(plan, seal):
    if plan.get("partition") != "calibration":
        raise PermissionError("only calibration partition allowed")
    if digest(plan) != seal:
        raise PermissionError("plan seal mismatch")
    if (plan.get("version"), plan.get("kind"), plan.get("patch")) != (VERSION, "synthetic", "mock-1"):
        raise ValueError("only versioned synthetic mock supported")
    if plan.get("registry_sha256") != digest(REGISTRY):
        raise PermissionError("registry hash mismatch")
    seeds = plan.get("seeds")
    if (not isinstance(seeds, list) or not 1 <= len(seeds) <= 1000 or
            any(type(s) is not int or not 0 <= s < 2**64 for s in seeds) or len(set(seeds)) != len(seeds)):
        raise ValueError("invalid predeclared seeds")


def number(x):
    if type(x) is not int or not 0 <= x <= LIMIT:
        raise ValueError("observable out of bounds")
    return x


def interval(x):
    if type(x) is int:
        return number(x), number(x)
    if isinstance(x, list) and len(x) == 2:
        lo, hi = map(number, x)
        if lo <= hi:
            return lo, hi
    raise ValueError("invalid interval")


def run(plan, seal, read_rows, seeds):
    check_seal(plan, seal)
    if seeds != plan["seeds"]:
        raise PermissionError("post-hoc seed selection refused")
    ids = plan.get("eligible")
    if (not isinstance(ids, list) or not 1 <= len(ids) <= 10000 or
            any(not isinstance(i, str) or not i for i in ids) or len(set(ids)) != len(ids)):
        raise ValueError("invalid eligible scope")
    data = read_rows()
    if data.get("partition") != "calibration":
        raise PermissionError("noncalibration payload refused")
    if digest(data) != plan["input_sha256"]:
        raise PermissionError("evidence hash mismatch")
    if (data.get("kind"), data.get("patch")) != (plan["kind"], plan["patch"]):
        raise ValueError("evidence identity mismatch")
    rows = data.get("rows")
    if not isinstance(rows, list) or any(not isinstance(r, dict) for r in rows):
        raise ValueError("invalid rows")
    if [r.get("id") for r in rows] != ids:
        raise ValueError("scope differs from predeclared eligible IDs")
    unknown = [r["id"] for r in rows if r.get("stats_known") is not True or
               r.get("raw") is None or r.get("label") is None]
    source_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    result = {"version": VERSION, "kind": "synthetic", "patch": plan["patch"],
              "plan_sha256": seal, "input_sha256": plan["input_sha256"],
              "source_sha256": source_sha, "registry_sha256": digest(REGISTRY),
              "eligible": ids, "unknown": len(unknown), "unknown_ids": unknown,
              "excluded": 0, "compared": 0, "candidates": [], "compatible": [],
              "selected": None, "model_sha256": None, "freeze": None}
    if unknown:
        return dict(result, status="BLOCKED")
    obs = [(number(r["raw"]), interval(r["label"])) for r in rows]
    result["compared"] = len(obs)
    for rule, grid in REGISTRY:
        for param in grid:
            predictions = [x * param if rule == "scale" else x + param for x, _ in obs]
            errors = [max(lo - y, y - hi, 0) for y, (_, (lo, hi)) in zip(predictions, obs)]
            key = {"rule": rule, "param": param}
            result["candidates"].append(dict(key, predictions=predictions, errors=errors,
                                             loss=sum(errors), mismatches=sum(e > 0 for e in errors),
                                             first_divergence=next((i for i, e in zip(ids, errors) if e), None)))
            if not any(errors):
                result["compatible"].append(key)
    matches = result["compatible"]
    if len(matches) != 1:
        return dict(result, status="NONIDENTIFIABLE" if matches else "FALSIFIED_ON_GRID")
    selected = matches[0]
    freeze = {"model": selected, "source_sha256": source_sha, "registry_sha256": digest(REGISTRY),
              "version": VERSION, "patch": plan["patch"], "plan_sha256": seal,
              "input_sha256": plan["input_sha256"], "kind": "synthetic"}
    return dict(result, status="IDENTIFIED_ON_GRID", selected=selected, freeze=freeze,
                model_sha256=digest(freeze))


def regression(old, new, model):
    for k in ("plan_sha256", "input_sha256", "eligible", "registry_sha256"):
        if old[k] != new[k]:
            raise ValueError("regression must use same frozen scope and registry")
    def errors(report):
        candidates = [c["errors"] for c in report["candidates"] if all(c[k] == model[k] for k in ("rule", "param"))]
        if len(candidates) != 1 or len(candidates[0]) != len(report["eligible"]):
            raise ValueError("candidate coverage mismatch")
        return candidates[0]
    a, b = errors(old), errors(new)
    return {"mismatch_delta": sum(x > 0 for x in b) - sum(x > 0 for x in a),
            "first_divergence": next((i for i, x, y in zip(old["eligible"], a, b) if x != y), None)}


def distribution(plan, seal, trials):
    """One Bernoulli observation per declared independent trial; independence is an assumption."""
    check_seal(plan, seal)
    if digest(trials) != plan.get("rng_sha256"):
        raise PermissionError("RNG observations changed")
    if (not isinstance(trials, list) or any(not isinstance(r, list) or len(r) != 2 or
            type(r[0]) is not int or type(r[1]) is not int or r[1] not in (0, 1) for r in trials) or
            [r[0] for r in trials] != plan["seeds"]):
        raise ValueError("one observation per predeclared trial required")
    bp = number(plan["rng_p_bp"])
    if bp > 10000:
        raise ValueError("invalid null probability")
    p = bp / 10000
    n = len(trials)
    k = sum(r[1] for r in trials)
    rate = k / n
    z = 1.959963984540054
    denom = 1 + z*z/n
    center = (rate + z*z/(2*n)) / denom
    half = z*math.sqrt(rate*(1-rate)/n + z*z/(4*n*n)) / denom
    # Exact two-sided binomial test, using integer probability weights (no underflow).
    weights = [math.comb(n, i)*bp**i*(10000-bp)**(n-i) for i in range(n+1)]
    p_value = sum(w for w in weights if w <= weights[k]) / 10000**n
    return {"n": n, "successes": k, "rate": rate, "null_p": p,
            "ci95": [max(0.0, center-half), min(1.0, center+half)],
            "p_value": p_value, "brier": sum((p-r[1])**2 for r in trials)/n,
            "plan_sha256": seal, "rng_sha256": plan["rng_sha256"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("calibration", type=Path)
    parser.add_argument("--plan-sha", required=True)
    parser.add_argument("--rng", type=Path)
    args = parser.parse_args()
    plan = json.loads(args.plan.read_text())
    result = run(plan, args.plan_sha, lambda: json.loads(args.calibration.read_text()), plan["seeds"])
    if args.rng:
        result["rng"] = distribution(plan, args.plan_sha, json.loads(args.rng.read_text()))
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
