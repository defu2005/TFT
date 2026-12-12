"""Synthetic preflight only. No TFT_GOAT reset or grid runs in this file."""
from dataclasses import replace
import json
from pathlib import Path
from random import Random

import pytest

from test_scout_env import _FakeChamp, _FakePlayer, _FakeTftEnv, _FakeUnit
from tft_sim.public_policy import Observation, candidates
from tft_sim.scout_comparison import budget, compare_arms, run_arm, seat_for, validate_counts
from tft_sim.scout_env import (PublicLobbyPlayer, ScoutBudgetConfig, ScoutObservation, ScoutRequest,
                               ScoutedBoardSnapshot, ScoutedUnit, SeatScoutStats, ScoutBoundarySession,
                               stateless_scout_factory)
from tft_sim.scout_phase_b import PRICES, ScoutMacroPolicyV1, digest, macro_action, opportunity, tempo_adapter


UNIT = "TFT17_Akali"
OTHER = "TFT17_Belveth"


def sample(seed, opponent, arm, gold=30, cost=2.0, step_observer=None):
    seat = seat_for(seed)
    players = {f"player_{i}": _FakePlayer(gold=0, level=6) for i in range(8)}
    players[seat].board = [_FakeUnit(UNIT)] + [_FakeUnit("TFT17_Aatrox") for _ in range(5)]
    players[seat].hp = 59
    enemy = next(key for key in players if key != seat)
    players[enemy].board = [_FakeUnit(opponent, star=2)]

    def unlock(state, step):
        if step == 10:
            players[seat].gold = gold
            players[seat].shop = [UNIT, OTHER, None, None, None]

    env = _FakeTftEnv(lambda _: players, {n: _FakeChamp(PRICES[n]) for n in (UNIT, OTHER, "TFT17_Aatrox")},
                      max_rounds=14, mutate_on_step=unlock)
    return run_arm(env, seed, arm, cost, step_observer=step_observer)


def obs():
    own = Observation(10, 24, 6, 0, 59, 0, False, ((UNIT, 2), (OTHER, 2)), (),
                      ((UNIT, 1, 0, ()),), (), (), (), ())
    lobby = tuple(PublicLobbyPlayer(f"player_{i}", 100, 6, 1, False, i == 0) for i in range(8))
    return ScoutObservation("TFTSet17", "player_0", 10, 450, 12, 12, True, own, lobby, (),
                            candidates(own), ("player_1",))


@pytest.mark.parametrize("seed", range(8))
def test_matched_prefix_actual_actions_and_neutral_control(seed):
    a, b, c = [sample(seed, UNIT, arm) for arm in "ABC"]
    assert compare_arms(a, b, c)["first_action_changed"]
    assert a["prefix_steps"] == 10
    assert [r["decisions"][0]["time_left"] for r in (a, b, c)] == [12, 10, 10]
    assert len({r["decisions"][0]["seed"] for r in (a, b, c)}) == 1
    assert [r["decisions"][0]["snapshots"] for r in (a, b, c)] == [0, 0, 1]
    assert [r["measured_seat"]["scouts_performed"] for r in (a, b, c)] == [0, 1, 1]
    assert [r["measured_seat"]["concealed_scouts_performed"] for r in (a, b, c)] == [0, 1, 0]
    assert b["actual_actions"][0][2] == 0
    assert c["actual_actions"][0][2] == 4
    assert c["evaluation_only"] == {"target_copies": 3, "hard": True}
    assert c["decisions"][0]["known"] == 3
    bn, cn = [sample(seed, OTHER, arm) for arm in "BC"]
    assert not compare_arms(bn, cn)["first_action_changed"]
    assert bn["actual_actions"] == b["actual_actions"]
    assert bn["evaluation_only"]["hard"] is False
    assert all(not run["measured_seat"]["rejected_actions"] for run in (a, b, c, bn, cn))


def test_no_opportunity_and_prefix_mismatch():
    b, c = [sample(70, OTHER, arm, gold=13) for arm in "BC"]
    assert compare_arms(b, c) == {"eligible": False, "action_changed": None}
    with pytest.raises(ValueError, match="prefix_sha256"):
        compare_arms(b, c | {"prefix_sha256": "tampered"})


def test_public_selection_missing_prices_and_tiebreaks():
    o = obs()
    x = replace(o.self_obs, bench=(("unknown", 3, 0, ()), (OTHER, 2, 0, ())))
    lobby = (o.public_lobby[0], PublicLobbyPlayer("dead", 0, 9, 9, True, False),
             PublicLobbyPlayer("b", 90, 7, 8, False, False),
             PublicLobbyPlayer("a", 90, 7, 2, False, False),
             PublicLobbyPlayer("c", 90, 6, 4, False, False))
    target = opportunity(replace(o, self_obs=x, public_lobby=lobby), 0)
    assert (target.opponent, target.champion, target.cost) == ("a", OTHER, 2)
    assert opportunity(replace(o, self_obs=replace(x, board=(), bench=x.bench[:1])), 0) is None
    assert opportunity(replace(o, self_obs=replace(x, bench=x.bench + (("TFT17_Bard", 1, 0, ()),))), 0).cost == 5
    assert opportunity(replace(o, remaining_budget_s=3.99), 0) is None
    assert opportunity(replace(o, remaining_budget_s=4), 0) is not None
    for change in ({"passed": True}, {"god_offer": ("g",)}, {"augment_offer": ("a",)}, {"gold": 15}):
        assert opportunity(replace(o, self_obs=replace(x, **change)), 0) is None
    assert opportunity(replace(o, round_index=9), 0) is None


def test_macros_respect_filtered_actions_including_fallback():
    x = obs()
    target = opportunity(x, 0)

    def pick(macro, legal, gold=24):
        frame = replace(x, self_obs=replace(x.self_obs, gold=gold), legal_engine_actions=legal)
        return macro_action(frame, macro, target, {}, Random(2))

    assert pick("hold_econ", (0, 1, 2), 49) == 0
    assert pick("hold_econ", (0, 1, 2), 50) == 2
    assert pick("level_up", (0, 2, 3), 14) == 2
    assert pick("level_up", (0, 2, 3), 13) == 3
    assert pick("roll_stabilize", (0, 1, 3)) == 3
    assert pick("roll_stabilize", (0, 1), 20) == 1
    assert pick("roll_stabilize", (0, 1), 19) == 0
    assert pick("pivot_line", (0, 3, 4)) == 4
    assert pick("pivot_line", (0, 3)) == 0


def test_pre_scout_invariance_and_zero_policy_rng_draws():
    rng = Random(0)
    start = rng.getstate()
    o = obs()
    yes = ScoutMacroPolicyV1(12)
    no = ScoutMacroPolicyV1(12)
    early = replace(o, round_index=9)
    disabled = replace(early, scouting_enabled=False, legal_scout_targets=())
    assert yes(early, {}, rng) == no(disabled, {}, rng)
    assert yes(o, {}, rng) == ScoutRequest("player_1")
    assert yes.step == 1
    no(replace(o, scouting_enabled=False, legal_scout_targets=()), {}, rng)
    yes(replace(o, now_s=452, remaining_budget_s=10), {}, rng)
    assert yes.target == no.target
    assert yes.decisions[0]["seed"] == no.decisions[0]["seed"]
    assert start == rng.getstate()


def test_expiry_ignores_stale_contents_even_though_snapshot_is_retained():
    outcomes = []
    for name in (UNIT, OTHER):
        o = obs()
        policy = ScoutMacroPolicyV1(101)
        assert policy(o, {}, None) == ScoutRequest("player_1")
        snap = ScoutedBoardSnapshot("player_1", 10, 451, (ScoutedUnit(name, 2, 0, ()),), (), ())
        for r in range(10, 14):
            seen = replace(o, scouted_boards=(snap,), round_index=r, now_s=max(452, 45*r),
                           self_obs=replace(o.self_obs, round_index=r))
            choice = policy(seen, {}, None)
            assert type(choice) is int
        if name == UNIT:
            assert [d["known"] for d in policy.decisions] == [3, 3, 3, 0]
        outcomes.append((choice, policy.decisions[-1]))
    assert outcomes[0] == outcomes[1]


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -1, True])
def test_budget_and_override_validation(bad):
    for key in ("planning_budget_s", "forced_choice_cost_s", "engine_action_cost_s",
                "round_duration_s", "scout_go_cost_s", "scout_return_cost_s", "max_staleness_s"):
        with pytest.raises(ValueError):
            ScoutBudgetConfig(**{key: bad})
    with pytest.raises(ValueError):
        ScoutBudgetConfig(action_type_costs_s=(("FIELD", bad),))


def test_no_second_trip_and_cost_grid():
    for cost in (1, 2, 4):
        assert budget("B", cost).scout_round_trip_cost_s == cost
    with pytest.raises(ValueError):
        validate_counts("C", 2, True, SeatScoutStats("seat", "A", scouts_performed=2), [], [])
    assert sorted([seat_for(seed) for seed in range(8)]) == [f"player_{i}" for i in range(8)]
    assert len(PRICES) == 67
    assert digest(dict(PRICES)) == json.loads(
        (Path(__file__).parents[1] / "src/tft_sim/set17-public-costs-v1.json").read_text()
    )["costs_sha256"]

def test_revealing_absence_can_also_change_the_decision():
    # At 24 gold the reduced uncertainty can change the level/roll ordering.
    # Keep this counterexample alongside the 30-gold neutral control.
    changed = []
    for seed in range(8):
        b, c = [sample(seed, OTHER, arm, gold=24) for arm in "BC"]
        if compare_arms(b, c)["first_action_changed"]:
            changed.append(seed)
        assert c["decisions"][0]["known"] == 0
        assert all(not r["measured_seat"]["rejected_actions"] for r in (b, c))
    assert changed == [0, 4, 5, 6]

def test_prices_match_public_set17_and_other_sets_fail_closed():
    content = Path(__file__).resolve().parents[2] / "src/data/set17.json"
    rows = json.loads(content.read_text(encoding="utf-8"))["champions"]
    assert {u["id"]: u["cost"] for u in rows if 1 <= u["cost"] <= 5} == PRICES
    with pytest.raises(ValueError, match="TFTSet17"):
        ScoutMacroPolicyV1(1)(replace(obs(), simulator_set="TFTSet19"), {}, None)

def test_four_seconds_left_allows_visit_but_only_pass_after_return():
    players = {f"player_{i}": _FakePlayer(gold=24, level=6, board=[_FakeUnit(UNIT)])
               for i in range(8)}
    env = _FakeTftEnv(lambda _: players, {UNIT: _FakeChamp(2)})
    _, infos = env.reset()
    env._state.round_index = 10
    policy = ScoutMacroPolicyV1(55)
    session = ScoutBoundarySession(
        lambda: policy, stateless_scout_factory(tempo_adapter), groups={"player_0": "A"},
        policy_seed=0, config_a=replace(budget("C", 4), planning_budget_s=4))
    mask = infos["player_0"]["action_mask"]
    assert session.decide_engine_action(env._state, "player_0", mask) == 0
    assert policy.decisions[0]["time_left"] == 0 and policy.decisions[0]["only_pass"]
    assert session.seat_stats["player_0"].scouts_performed == 1
    env._state.round_index += 1
    assert session.decide_engine_action(env._state, "player_0", mask) in (0, 1, 2)
    assert session.seat_stats["player_0"].scouts_performed == 1
    assert policy.decisions[-1]["time_left"] == 4

def test_v3_declaration_matches_costs_and_seat_rotation_without_running_grid():
    from collections import Counter
    from tft_sim.scout_phase_b import POLICY_SEED, PRICE_SHA
    spec = json.loads((Path(__file__).parents[1] / "docs/scout-phase-b-v3.json").read_text())
    assert spec["engine"]["public_costs_sha256"] == PRICE_SHA
    assert spec["policy"]["policy_seed"] == POLICY_SEED
    g = spec["proposed_grid"]
    assert g["approved"] is False
    seats = Counter(seat_for(seed) for seed in range(g["start_seed"], g["last_seed"] + 1))
    assert len(seats) == 8 and set(seats.values()) == {g["per_seat"]}
    assert spec["approved_smoke"]["seed"] < g["start_seed"]
    for trip in spec["timing"]["trip_costs_s"]:
        for arm in "ABC":
            cfg = budget(arm, trip["go"] + trip["back"])
            assert (cfg.scout_go_cost_s, cfg.scout_return_cost_s) == (trip["go"], trip["back"])
            for key, value in spec["timing"].items():
                if key != "trip_costs_s":
                    assert getattr(cfg, key) == value
