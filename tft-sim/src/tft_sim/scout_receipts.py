"""Offline, append-only Phase B receipts. No environment, launcher, scoring or resume."""
from __future__ import annotations

from collections import Counter
from contextlib import ExitStack
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import re
from time import monotonic

from .scout_comparison import compare_arms, seat_for
from .scout_phase_b import IncompleteMacroInput, PRICE_SHA, PRICES

MANIFEST = Path(__file__).resolve().parents[2] / "docs/scout-phase-b-v4.json"
MANIFEST_SHA = "536ce9fcfd61144e31dd183b0f36bca2b98febcfa87b7d8bea6a9496c64c7388"
SEEDS = range(500000, 500120)
COSTS = (1, 2, 4)
FIELDS = {"gold", "level", "hp", "target_cost", "target_copies_needed"}
MACROS = {"hold_econ", "level_up", "roll_stabilize", "pivot_line"}
STATS = ("scouts_performed concealed_scouts_performed scout_time_spent_s engine_actions_taken "
         "action_time_spent_s budget_blocked_steps budget_blocked_candidates "
         "partial_budget_blocked_steps partial_budget_blocked_candidates placement").split()


class ReceiptError(ValueError):
    pass


def _require(condition, reason):
    if not condition:
        raise ReceiptError(reason)


def _json(obj):
    return json.dumps(obj, sort_keys=True, allow_nan=False, separators=(",", ":"))


def _pin(revision):
    _require(re.fullmatch("[0-9a-f]{40}", revision), "revision")
    # Same bytes as the Git blob on both CRLF and LF checkouts.
    digest = sha256(MANIFEST.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    _require(digest == MANIFEST_SHA, "manifest")


def _seeds(fixtures):
    if fixtures is None:
        return SEEDS
    seeds = tuple(fixtures)
    _require(seeds and all(type(s) is int and 0 <= s < 499999 for s in seeds)
             and list(seeds) == sorted(set(seeds)), "fixture seeds")
    return seeds


def _nat(x):
    return type(x) is int and x >= 0


def _shape(obj, keys):
    _require(isinstance(obj, dict) and set(obj) == set(keys.split()), "unexpected fields")


def _validate(r, key):
    """Check the public report shape before persisting any supplied data."""
    _shape(r, "seed arm cost seat steps prices prefix_steps prefix_sha256 opportunity "
           "measured_seat fixed_opponents decisions actual_actions unknown_units evaluation_only")
    seed, cost, arm = key
    _require(_nat(r["seed"]) and type(r["cost"]) in (int, float)
             and (r["seed"], r["cost"], r["arm"]) == key, "unexpected or duplicate cell")
    seat = seat_for(seed)
    _require(r["seat"] == seat and r["prices"] == PRICE_SHA
             and re.fullmatch("[0-9a-f]{64}", r["prefix_sha256"])
             and _nat(r["steps"]) and _nat(r["prefix_steps"])
             and 0 <= r["prefix_steps"] <= r["steps"] and r["steps"] > 0, "prefix")
    _require(isinstance(r["unknown_units"], list) and all(
        re.fullmatch(r"TFT[0-9A-Za-z_]+", u) for u in r["unknown_units"]), "unit ids")
    m, others = r["measured_seat"], r["fixed_opponents"]
    _shape(m, "seat scout_targets_visited rejected_actions " + " ".join(STATS))
    _shape(others, "count scouts rejected")
    _require(m["seat"] == seat and _nat(m["placement"]) and 1 <= m["placement"] <= 8
             and others["count"] == 7 and _nat(others["scouts"]) and others["scouts"] == 0
             and _nat(others["rejected"]), "seat or opponents")
    for name in STATS:
        val = m[name]
        _require(_nat(val) or (name.endswith("_s") and type(val) is float and val >= 0), "stats")
    for name, rows, size in (("rejections", m["rejected_actions"], 2),
                             ("actions", r["actual_actions"], 3)):
        _require(isinstance(rows, list) and all(isinstance(row, list) and len(row) == size
                 and all(map(_nat, row)) for row in rows), name)

    t, ev = r["opportunity"], r["evaluation_only"]
    _shape(ev, "target_copies hard")
    copies = ev["target_copies"]
    _require(copies is None or _nat(copies), "copies")
    decisions, actions = r["decisions"], r["actual_actions"]
    _require(isinstance(decisions, list), "decisions")
    if t is None:
        _require(not actions and not decisions and r["prefix_steps"] == r["steps"]
                 and copies is None and ev["hard"] is None, "no opportunity")
    else:
        _shape(t, "step round champion cost hp opponent before")
        _require(_nat(t["step"]) and t["step"] == r["prefix_steps"] and _nat(t["round"])
                 and t["round"] >= 10 and _nat(t["hp"]) and _nat(t["cost"])
                 and t["champion"] in PRICES and PRICES[t["champion"]] == t["cost"]
                 and t["opponent"] != seat and re.fullmatch("player_[0-7]", t["opponent"])
                 and re.fullmatch("[0-9a-f]{64}", t["before"]), "opportunity")
        hard = True if t["hp"] <= 50 else (None if copies is None else copies >= 3)
        _require(ev["hard"] is hard, "hard")
        _require(actions and decisions and actions[0][:2] == [t["step"], t["round"]]
                 and [a[0] for a in actions] == list(range(t["step"], t["step"] + len(actions)))
                 and actions[-1][0] < r["steps"], "action window")
        for d in decisions:
            _shape(d, "step round seed macro snapshots time_left known only_pass")
            _require(all(_nat(d[k]) for k in ("step", "round", "seed", "snapshots", "known"))
                     and d["macro"] in MACROS and d["snapshots"] == int(arm == "C")
                     and type(d["only_pass"]) is bool and type(d["time_left"]) in (int, float)
                     and 0 <= d["time_left"] <= 12, "decision")
        _require((decisions[0]["step"], decisions[0]["round"]) == (t["step"], t["round"]),
                 "first decision")
    trips = int(t is not None and arm != "A")
    _require(m["scouts_performed"] == trips and m["scout_time_spent_s"] == trips * cost
             and m["concealed_scouts_performed"] == (trips if arm == "B" else 0)
             and m["scout_targets_visited"] == ([t["opponent"]] if trips else []), "trip")


class _Check:
    """Same incremental integrity check during writing and independent replay."""

    def __init__(self):
        self.triple = []
        self.control = None

    def accept(self, r, key):
        _validate(r, key)
        _, cost, arm = key
        if arm == "A":
            self.triple = []
            control = {k: v for k, v in r.items() if k != "cost"}
            if cost == COSTS[0]:
                self.control = control
            _require(control == self.control, "control drift")
        else:
            for field in ("opportunity", "prefix_sha256", "prefix_steps", "evaluation_only"):
                _require(r[field] == self.triple[0][field], "pre-intervention mismatch")
            if r["opportunity"] is not None:
                a = self.triple[0]["decisions"][0]
                d = r["decisions"][0]
                _require(d["seed"] == a["seed"] and a["time_left"] >= max(COSTS)
                         and d["time_left"] == a["time_left"] - cost, "unmatched trip")
        self.triple.append(r)
        if arm == "C":
            return compare_arms(*self.triple)
        return None


def _failure(exc, key, position):
    seed, cost, arm = key or (None, None, None)
    fields = []
    if isinstance(exc, IncompleteMacroInput):
        position = (exc.round_index, exc.step)
        fields = [field for field in exc.missing_fields if field in FIELDS]
    rnd, step = position
    # No str(exc), traceback, local paths, or arbitrary diagnostic fields.
    kind = type(exc).__name__
    return dict(status="incomplete", error_type=kind if re.fullmatch("[A-Za-z_][A-Za-z_0-9]*", kind)
                else "Exception", seed=seed, arm=arm, cost=cost, round=rnd if _nat(rnd) else None,
                step=step if _nat(step) else None, missing_fields=fields)


def _counts(error):
    if not error:
        return {"by_arm": {}, "by_type": {}}
    return {"by_arm": {error["arm"]: 1} if error["arm"] else {},
            "by_type": {error["error_type"]: 1}}


def record_receipt(directory, revision, open_reports, *, fixture_seeds=None):
    """Drain an external iterator into a NEW directory. Never starts a simulator.

    open_reports(step_observer) performs preflight and returns a lazy report
    stream. Forward the observer to run_arm for in-flight error coordinates.
    An exception is terminal, including a producer failure after the last row.
    """
    directory = Path(directory)
    directory.mkdir(exist_ok=False)
    start = monotonic()
    observed = Counter()
    check = _Check()
    key, error, position = None, None, (None, None)
    path = directory / "reports.jsonl"

    def observe(rnd, step):
        nonlocal position
        position = (rnd, step)

    with path.open("xb") as out:
        try:
            _pin(revision)
            seeds = _seeds(fixture_seeds)
            with ExitStack() as stack:
                stream = iter(open_reports(observe))
                if hasattr(stream, "close"):
                    stack.callback(stream.close)
                for key in product(seeds, COSTS, "ABC"):
                    position = (None, None)
                    line = _json({"status": "ok", "report": next(stream)})
                    check.accept(json.loads(line)["report"], key)
                    out.write((line + "\n").encode())
                    out.flush()
                    observed[key[2]] += 1
                key, position = None, (None, None)
                sentinel = object()
                _require(next(stream, sentinel) is sentinel, "extra report")
        except (Exception, KeyboardInterrupt, SystemExit) as exc:
            error = _failure(exc, key, position)
            out.write((_json(error) + "\n").encode())
    exit_code = int(error is not None)
    meta = dict(schema="tft.scout.receipt.v4", synthetic=fixture_seeds is not None,
                revision=revision if isinstance(revision, str) and re.fullmatch("[0-9a-f]{40}", revision) else None,
                manifest_sha256=MANIFEST_SHA, elapsed_s=monotonic() - start, exit_code=exit_code,
                reports_sha256=sha256(path.read_bytes()).hexdigest(), observed=dict(observed),
                errors=_counts(error), abstentions=_counts(error if error and
                    error["error_type"] == "IncompleteMacroInput" else None),
                status="incomplete" if error else "complete")
    with (directory / "metadata.json").open("x", encoding="utf-8") as out:
        out.write(_json(meta) + "\n")
    if error:
        raise SystemExit(exit_code)
    return meta


def verify_receipt(directory, revision, *, fixture_seeds=None):
    """Return matched triplets only after checking the *entire* receipt."""
    _pin(revision)
    seeds = _seeds(fixture_seeds)
    directory = Path(directory)
    data = (directory / "reports.jsonl").read_bytes()
    meta = json.loads((directory / "metadata.json").read_bytes())
    _require(meta["status"] == "complete" and meta["schema"] == "tft.scout.receipt.v4"
             and meta["exit_code"] == 0 and meta["revision"] == revision
             and meta["synthetic"] is (fixture_seeds is not None)
             and meta["manifest_sha256"] == MANIFEST_SHA
             and meta["errors"] == meta["abstentions"] == _counts(None)
             and meta["observed"] == {arm: len(seeds) * len(COSTS) for arm in "ABC"}
             and meta["reports_sha256"] == sha256(data).hexdigest(), "receipt metadata")
    check, matched = _Check(), {}
    for key, line in zip(product(seeds, COSTS, "ABC"), data.splitlines(), strict=True):
        row = json.loads(line)
        _shape(row, "status report")
        _require(row["status"] == "ok" and _json(row).encode() == line, "invalid row")
        comparison = check.accept(row["report"], key)
        if comparison is not None:
            seed, cost, _ = key
            matched[seed, cost] = (tuple(check.triple), comparison)
    return matched
