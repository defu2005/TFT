"""Only synthetic streams, no game client, TFT_GOAT or experimental lobbies."""
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from itertools import product
import json

import pytest

from test_scout_phase_b import UNIT, obs, sample
from tft_sim import scout_receipts as sr
from tft_sim.scout_phase_b import ScoutMacroPolicyV1

REV = "a" * 40
SEEDS = (42,)


def examples(gold=30):
    return [sample(seed, UNIT, arm, gold, cost)
            for seed, cost, arm in product(SEEDS, sr.COSTS, "ABC")]


def read(directory):
    meta = json.loads((directory / "metadata.json").read_bytes())
    data = (directory / "reports.jsonl").read_bytes()
    assert sha256(data).hexdigest() == meta["reports_sha256"]
    return meta, [json.loads(s) for s in data.splitlines()]


def write(directory, rows):
    return sr.record_receipt(directory, REV, lambda observe: iter(rows), fixture_seeds=SEEDS)


def incomplete(directory, stream):
    with pytest.raises(SystemExit) as stop:
        sr.record_receipt(directory, REV, stream, fixture_seeds=SEEDS)
    assert stop.value.code == 1
    meta, rows = read(directory)
    assert meta["status"] == rows[-1]["status"] == "incomplete"
    assert meta["exit_code"] == 1 and meta["elapsed_s"] >= 0
    assert all(r["status"] == "ok" for r in rows[:-1])
    assert sum(meta["observed"].values()) == len(rows) - 1
    assert not {"score", "confidence", "ci"}.intersection(meta)
    with pytest.raises(sr.ReceiptError):
        sr.verify_receipt(directory, REV, fixture_seeds=SEEDS)
    return meta, rows


def test_pinned_plan_and_original_declaration():
    sr._pin(REV)
    v4 = json.loads(sr.MANIFEST.read_bytes())
    v3_bytes = sr.MANIFEST.with_name("scout-phase-b-v3.json").read_bytes().replace(b"\r\n", b"\n")
    v3 = json.loads(v3_bytes)
    assert v4["history"]["v3_sha256"] == sha256(v3_bytes).hexdigest()
    assert v4["history"]["completed_smoke"]["repeat"] is False
    for item in ("engine", "arms", "timing", "eligibility", "policy"):
        assert v4[item] == v3[item]
    grid = v4["proposed_grid"]
    assert grid["approved"] is False
    assert sr.SEEDS == range(grid["start_seed"], grid["last_seed"] + 1)
    assert tuple(t["go"] + t["back"] for t in v4["timing"]["trip_costs_s"]) == sr.COSTS
    assert len(set(product(sr.SEEDS, sr.COSTS, v4["arms"]))) == grid["unique_rows"] == 1080
    ev = v4["evaluation"]
    assert ev["primary_denominator"] == ev["path_change_denominator"] == len(sr.SEEDS) == 120
    assert ev["min_path_changes_at_primary_cost"] == 12 and ev["joint_bootstrap"]["unit"] == "lobby_seed"


def test_actual_abstention_has_fields_and_does_not_emit_pass(tmp_path):
    policy, frame = ScoutMacroPolicyV1(42), obs()
    policy(frame, {}, None)
    invalid = replace(frame, self_obs=replace(frame.self_obs, level=0))

    def stream(observe):
        yield policy(invalid, {}, None)

    meta, rows = incomplete(tmp_path / "case", stream)
    assert rows == [dict(status="incomplete", error_type="IncompleteMacroInput",
                         missing_fields=["level"], arm="A", seed=42, cost=1, round=10, step=0)]
    assert meta["errors"] == meta["abstentions"] == {
        "by_arm": {"A": 1}, "by_type": {"IncompleteMacroInput": 1}}
    assert not policy.decisions and policy.step == 0 and meta["observed"] == {}


@pytest.mark.parametrize("fail_at", [0, 1, 2, 4, 8])
def test_first_error_preserves_rows_and_stops_in_each_arm(tmp_path, fail_at):
    directory = tmp_path / "new"
    attempted = []

    def stream(observe):
        for seed, cost, arm in product(SEEDS, sr.COSTS, "ABC"):
            attempted.append(arm)
            if len(attempted) == fail_at + 1:
                observe(12, 13)
                raise RuntimeError("secret /home/private")
            yield sample(seed, UNIT, arm, cost=cost, step_observer=observe)

    meta, rows = incomplete(directory, stream)
    assert len(attempted) == len(rows) == fail_at + 1
    assert meta["errors"] == {"by_arm": {attempted[-1]: 1}, "by_type": {"RuntimeError": 1}}
    assert meta["abstentions"] == {"by_arm": {}, "by_type": {}}
    assert rows[-1] == dict(status="incomplete", seed=42, arm=attempted[-1], cost=sr.COSTS[fail_at // 3],
                            round=12, step=13, error_type="RuntimeError", missing_fields=[])
    assert "secret" not in str((meta, rows))
    with pytest.raises(FileExistsError):
        write(directory, [])
    assert read(directory) == (meta, rows)


def test_zero_rows_preflight_and_stale_position(tmp_path):
    def before(observe):
        raise OSError("unsafe path")

    meta, rows = incomplete(tmp_path / "empty", before)
    assert len(rows) == 1 and meta["errors"] == {"by_arm": {}, "by_type": {"OSError": 1}}
    assert all(rows[0][f] is None for f in ("seed", "arm", "cost", "round", "step"))

    def reset(observe):
        yield sample(42, UNIT, "A", cost=1, step_observer=observe)
        raise ValueError("before reset")

    _, rows = incomplete(tmp_path / "reset", reset)
    assert rows[-1]["arm"] == "B" and rows[-1]["round"] is rows[-1]["step"] is None


def test_synthetic_only_and_missing_opportunity_is_valid(tmp_path):
    directory = tmp_path / "none"
    rows = examples(13)
    meta = write(directory, rows)
    assert meta["synthetic"] and meta["observed"] == dict(A=3, B=3, C=3)
    result = sr.verify_receipt(directory, REV, fixture_seeds=SEEDS)
    assert len(result) == 3
    for (seed, cost), (triple, comparison) in result.items():
        assert comparison == {"eligible": False, "action_changed": None}
        assert [r["arm"] for r in triple] == list("ABC")
        assert all((r["seed"], r["cost"]) == (seed, cost) for r in triple)
        assert all(r["measured_seat"]["placement"] > 0 for r in triple)
    with pytest.raises(sr.ReceiptError):
        sr.verify_receipt(directory, REV)
    with pytest.raises(sr.ReceiptError):
        sr.verify_receipt(directory, "b" * 40, fixture_seeds=SEEDS)


@pytest.mark.parametrize(("hp", "hard"), [(50, True), (51, None)])
def test_unknown_copies_do_not_become_zero(tmp_path, hp, hard):
    rows = examples()
    for row in rows:
        row["opportunity"]["hp"] = hp
        row["evaluation_only"] = dict(target_copies=None, hard=hard)
    write(tmp_path / "ok", rows)
    checked = sr.verify_receipt(tmp_path / "ok", REV, fixture_seeds=SEEDS)
    assert all(c["eligible"] for _, c in checked.values())
    rows[0]["evaluation_only"]["hard"] = False
    _, invalid = incomplete(tmp_path / "bad", lambda observe: iter(rows))
    assert len(invalid) == 1


@pytest.mark.parametrize("defect", ["duplicate", "missing", "extra", "control", "prefix", "eligibility",
                                    "private", "bad_cost", "no_placement", "wrong_arm", "wrong_budget",
                                    "both_wrong_budgets"])
def test_corruption_is_terminal_even_if_row_count_looks_right(tmp_path, defect):
    rows = examples()
    if defect == "duplicate":
        rows[4] = deepcopy(rows[1])
    elif defect == "missing":
        rows.pop()
    elif defect == "extra":
        rows.append(rows[0])
    elif defect == "control":
        rows[3]["measured_seat"]["placement"] = 7
    elif defect == "prefix":
        rows[1]["prefix_sha256"] = "0" * 64
    elif defect == "eligibility":
        rows[2] = sample(42, UNIT, "C", gold=13, cost=1)
    elif defect == "private":
        rows[0]["measured_seat"]["user"] = "secret"
    elif defect == "bad_cost":
        rows[0]["cost"] = True
    elif defect == "no_placement":
        rows[2]["measured_seat"]["placement"] = None
    elif defect == "wrong_arm":
        rows[2]["arm"] = "B"
    else:
        rows[2]["decisions"][0]["time_left"] -= 1
        if defect == "both_wrong_budgets":
            rows[1]["decisions"][0]["time_left"] -= 1
    meta, recorded = incomplete(tmp_path / defect, lambda observe: iter(rows))
    assert "secret" not in str((meta, recorded))


def test_replay_rechecks_exact_keys_even_with_updated_digest(tmp_path):
    directory = tmp_path / "changed"
    meta = write(directory, examples())
    path = directory / "reports.jsonl"
    lines = path.read_bytes().splitlines(keepends=True)
    lines[-1] = lines[2]
    path.write_bytes(b"".join(lines))
    with pytest.raises(sr.ReceiptError, match="metadata"):
        sr.verify_receipt(directory, REV, fixture_seeds=SEEDS)
    meta["reports_sha256"] = sha256(path.read_bytes()).hexdigest()
    (directory / "metadata.json").write_text(json.dumps(meta))
    with pytest.raises(sr.ReceiptError, match="cell"):
        sr.verify_receipt(directory, REV, fixture_seeds=SEEDS)


def test_sensor_keeps_coordinates_without_reading_game_state():
    steps = []
    row = sample(42, UNIT, "B", step_observer=lambda r, i: steps.append((r, i)))
    assert [i for r, i in steps] == list(range(row["steps"]))
    assert (10, 10) in steps


def test_1080_mock_rows_duplicate_hiding_last_cell(tmp_path):
    # Copy one no-trip mock, no rollouts for the experimental seeds.
    template = sample(42, UNIT, "A", gold=13, cost=1)
    fixtures = range(120)

    def stream(observe):
        for seed, cost, arm in product(fixtures, sr.COSTS, "ABC"):
            seat = sr.seat_for(seed)
            yield dict(template, seed=seed, seat=seat, arm=arm, cost=cost,
                       measured_seat=dict(template["measured_seat"], seat=seat))

    out = tmp_path / "mock"
    meta = sr.record_receipt(out, REV, stream, fixture_seeds=fixtures)
    assert len(sr.verify_receipt(out, REV, fixture_seeds=fixtures)) == 360
    with pytest.raises(sr.ReceiptError, match="metadata"):
        sr.verify_receipt(out, REV)
    path = out / "reports.jsonl"
    lines = path.read_bytes().splitlines(keepends=True)
    assert len(lines) == 1080
    lines[-1] = lines[-10]
    data = b"".join(lines)
    path.write_bytes(data)
    meta["reports_sha256"] = sha256(data).hexdigest()
    (out / "metadata.json").write_text(json.dumps(meta))
    with pytest.raises(sr.ReceiptError, match="cell"):
        sr.verify_receipt(out, REV, fixture_seeds=fixtures)


def test_manifest_change_blocks_even_opening_stream(tmp_path, monkeypatch):
    bogus = tmp_path / "manifest"
    bogus.write_bytes(sr.MANIFEST.read_bytes() + b" ")
    monkeypatch.setattr(sr, "MANIFEST", bogus)
    opened = []
    _, rows = incomplete(tmp_path / "changed", lambda observe: opened.append(True))
    assert not opened and len(rows) == 1 and rows[0]["error_type"] == "ReceiptError"
