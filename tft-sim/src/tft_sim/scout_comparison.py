"""Matched scouting controls. Only the evaluator can inspect pre-step ground truth."""
from __future__ import annotations

from dataclasses import asdict
from math import isclose

from .scout_env import ScoutBudgetConfig, play_scout_lobby, stateless_scout_factory
from .scout_phase_b import POLICY_SEED, PRICE_SHA, ScoutMacroPolicyV1, digest, tempo_adapter


def seat_for(seed):
    return f"player_{seed % 8}"


def budget(arm, cost):
    if arm not in ("A", "B", "C") or isinstance(cost, bool) or cost not in (1, 2, 4):
        raise ValueError("Unknown arm or trip cost")
    return ScoutBudgetConfig(
        planning_budget_s=12.0, engine_action_cost_s=1.0, forced_choice_cost_s=0.0,
        round_duration_s=45.0, max_staleness_s=120.0, max_scouts_per_round=1,
        scout_go_cost_s=cost / 2, scout_return_cost_s=cost / 2,
        allow_scouting=arm != "A", conceal_scout_snapshots=arm == "B",
    )


def validate_counts(arm, cost, eligible, measured, opponents, decisions):
    expected = int(eligible and arm != "A")
    if (measured.scouts_performed != expected
            or measured.concealed_scouts_performed != (expected if arm == "B" else 0)
            or not isclose(measured.scout_time_spent_s, expected * cost)
            or any(other.scouts_performed for other in opponents)):
        raise ValueError("Scout count, concealment or time mismatch")
    if eligible != bool(decisions) or any(d["snapshots"] != int(arm == "C") for d in decisions):
        raise ValueError("Unexpected scout observation")


def run_arm(env, seed: int, arm: str, cost: float, *, step_observer=None):
    """Return an evaluator-only report. Each call constructs fresh policies and memory."""
    cfg = budget(arm, cost)
    seat = seat_for(seed)
    roles = {f"player_{i}": ("A" if f"player_{i}" == seat else "B") for i in range(8)}
    policy = ScoutMacroPolicyV1(seed)
    history, after, hard_data = [], [], []

    def record(step, actions):
        # Invoked after all decisions and mask checks, before applying them.
        if policy.target is None:
            history.append((step, sorted(actions.items())))
        elif seat in actions:
            if not after:
                enemy = env._state.players.get(policy.target.opponent)
                if enemy is not None:
                    hard_data.extend((u.champion_api, u.star)
                                     for group in (enemy.board, enemy.bench) for u in group)
                else:
                    hard_data.append((None, None))
            after.append((step, env._state.round_index, actions[seat]))

    result = play_scout_lobby(
        env, seed, lambda: policy, stateless_scout_factory(tempo_adapter),
        policy_seed=int(digest([POLICY_SEED, seed])[:16], 16),
        config_a=cfg, config_b=budget("A", cost), groups=roles, action_observer=record,
        step_observer=step_observer,
    )
    if not result.completed or set(result.seat_stats) != set(roles):
        raise ValueError("Incomplete eight-seat lobby")
    measured = result.seat_stats[seat]
    others = [s for k, s in result.seat_stats.items() if k != seat]
    target = policy.target
    validate_counts(arm, cost, target is not None, measured, others, policy.decisions)
    if target and (target.step != len(history) or policy.decisions[0]["step"] != target.step):
        raise ValueError("Scout callback shifted the engine step index")
    if target and arm != "A" and measured.scout_targets_visited != [target.opponent]:
        raise ValueError("Wrong opponent")
    # Only now, after the trajectory is closed, derive the evaluator's subgroup.
    copies = hard = None
    if target is not None:
        if not after or after[0][0] != len(history):
            raise ValueError("Missing intervention step")
        if all(name is not None and star in (1, 2, 3) for name, star in hard_data):
            copies = sum(3 ** (star - 1) for name, star in hard_data if name == target.champion)
        if target.hp <= 50:
            hard = True
        elif copies is not None:
            hard = copies >= 3
    measured_stats = asdict(measured)
    measured_stats.pop("group")  # S2 group A/B is a seat role, not an experimental arm.
    return dict(
        arm=arm, cost=cost, seed=seed, seat=seat, steps=result.steps, prices=PRICE_SHA,
        opportunity=asdict(target) if target else None,
        prefix_sha256=digest(history), prefix_steps=len(history),
        measured_seat=measured_stats | {"placement": result.placements_a[0]},
        fixed_opponents={"count": len(others), "scouts": sum(s.scouts_performed for s in others),
                         "rejected": sum(len(s.rejected_actions) for s in others)},
        actual_actions=after, decisions=policy.decisions, unknown_units=sorted(policy.unknown_units),
        evaluation_only={"target_copies": copies, "hard": hard},
    )


def compare_arms(*runs):
    """Reject unmatched interventions even if both arms reached a final placement."""
    arms = {r["arm"]: r for r in runs}
    if len(arms) != len(runs) or set(arms) not in ({"B", "C"}, {"A", "B", "C"}):
        raise ValueError("Expected a B/C pair or A/B/C triple")
    b, c = arms["B"], arms["C"]
    for key in ("seed", "cost", "seat", "prices", "opportunity", "prefix_sha256",
                "prefix_steps", "evaluation_only"):
        if any(r[key] != b[key] for r in runs):
            raise ValueError(f"Pre-intervention mismatch: {key}")
    if not b["opportunity"]:
        return {"eligible": False, "action_changed": None}
    if b["decisions"][0]["time_left"] != c["decisions"][0]["time_left"]:
        raise ValueError("Unequal post-scout budget")
    first_round = b["opportunity"]["round"]

    def window(run):
        return [(r - first_round, a) for _, r, a in run["actual_actions"] if r < first_round + 3]
    # Compare actual executed actions. Extra or missing decisions in the
    # fixed observation window are also path differences, reported separately.
    return dict(eligible=True, action_changed=window(b) != window(c),
                window_length_changed=len(window(b)) != len(window(c)),
                only_pass_after_trip=b["decisions"][0]["only_pass"],
                first_action_changed=b["actual_actions"][0][2] != c["actual_actions"][0][2])
