"""Read-only, deterministic belief-state rollout search over a TFT lobby."""

from __future__ import annotations

import math
import random
from collections.abc import Mapping
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from .opponent_tracker import OpponentTracker

VALID_EVIDENCE_KINDS = frozenset({"real", "synthetic", "unknown"})
POOL_SIZE_BY_COST = {1: 30, 2: 25, 3: 18, 4: 10, 5: 9}
SHOP_ODDS_BY_LEVEL = {
    4: (0.55, 0.30, 0.15, 0.00, 0.00),
    5: (0.45, 0.33, 0.20, 0.02, 0.00),
    6: (0.30, 0.40, 0.25, 0.05, 0.00),
    7: (0.19, 0.30, 0.35, 0.15, 0.01),
    8: (0.15, 0.20, 0.35, 0.25, 0.05),
    9: (0.10, 0.15, 0.30, 0.30, 0.15),
}
_ACTIONS = ("hold_econ", "roll_stabilize", "level_up", "pivot_line")
_SCHEMA = "tft.sim.belief_search.v1"


def _valid_int(value: Any, *, min_value: int | None = None) -> bool:
    if not isinstance(value, int) or isinstance(value, bool):
        return False
    if min_value is not None and value < min_value:
        return False
    return True


def _abstained_result(
    *,
    evidence_kind: str,
    missing: list[str],
    seed: int,
    recommended_scout_targets: list[str] | None = None,
    next_opponent_probs: dict[str, float] | None = None,
) -> dict[str, Any]:
    return {
        "schema": _SCHEMA,
        "evidence_kind": evidence_kind,
        "unknown_policy": "unknown != 0",
        "abstained": True,
        "best_action": "hold_unknown",
        "missing_fields": missing,
        "action_values": {},
        "contested_summary": None,
        "value_of_information": None,
        "recommended_scout_targets": recommended_scout_targets or [],
        "next_opponent_probs": next_opponent_probs or {},
        "seed": seed,
    }


def _simulate_action_evs(
    *,
    gold: int,
    level: int,
    hp: int,
    target_cost: int | None,
    copies_needed: int,
    known_taken: int,
    unknown_stars: int,
    stale_count: int,
    unscouted_count: int,
    contested_risk: str,
    rollouts: int,
    seed: int,
) -> dict[str, float]:
    """Run seeded Monte Carlo rollouts sampling hidden bag depletion and hit odds."""
    rng = random.Random(seed)
    sums = dict.fromkeys(_ACTIONS, 0.0)
    shop = SHOP_ODDS_BY_LEVEL.get(max(4, min(9, level)), SHOP_ODDS_BY_LEVEL[9])
    tier_odds = shop[target_cost - 1] if target_cost is not None else 0.0
    base_pool = POOL_SIZE_BY_COST[target_cost] if target_cost is not None else 0
    total_pools = max(1, base_pool * 12)
    uncertain_holders = unknown_stars + stale_count + unscouted_count if target_cost is not None else 0
    urgent = hp <= 25
    safe = hp >= 60
    reserve = 0 if urgent else min(10, gold)
    affordable_rolls = max(0, (gold - reserve) // 2)

    for _ in range(rollouts):
        extra_contested = sum(rng.randint(0, 3) for _ in range(uncertain_holders))
        remaining = max(0, base_pool - known_taken - extra_contested) if target_cost is not None else 0
        hit_prob_per_roll = 1.0 - (1.0 - (tier_odds * (remaining / max(1, remaining + 24.0)))) ** 5
        sampled_hits = sum(1 for _ in range(min(affordable_rolls, 12)) if rng.random() < hit_prob_per_roll)
        hit_success = 1.0 if (target_cost is not None and copies_needed > 0 and sampled_hits >= copies_needed) else (
            min(1.0, sampled_hits / max(1, copies_needed)) if target_cost is not None else 0.0
        )

        # Interest preservation & future flexibility.
        econ = min(gold, 50) * 0.11 + max(0, level - 6) * 0.45 + (1.4 if safe else 0.0) + (1.3 if gold >= 50 and not urgent else 0.0)
        if urgent:
            econ -= 7.0

        # Rolling into current line, penalized by depletion and uncertainty.
        roll = -1.2 if affordable_rolls == 0 else (
            0.8 + hit_success * (5.2 if urgent else 2.2) + tier_odds * min(remaining, 8) * 0.45 - extra_contested * 0.18
        )
        if urgent and remaining > copies_needed and affordable_rolls > 0:
            roll += 2.2

        # Leveling requires gold >= 4 and improves high-cost odds + board cap.
        can_buy_xp = gold >= 4 and level < 9
        level_value = -2.0 if not can_buy_xp else (
            (0.025 * min(gold, 50)) + (9 - level) * 0.45 + (0.9 if gold >= 24 else -0.4) + (0.8 if safe and gold >= 30 else 0.0)
        )

        # Pivoting gains EV whenever pool is contested/depleted/uncertain at any HP.
        depleted = target_cost is not None and remaining <= max(2, copies_needed)
        pivot = 0.9 + extra_contested * 0.14
        if contested_risk == "high":
            pivot += 5.2
            roll -= 3.6 if urgent else 2.2
            econ -= 1.8 if target_cost is not None and not urgent else 0.0
        elif contested_risk == "medium":
            pivot += 1.6
        if depleted:
            pivot += 3.6 if urgent else 3.2
            roll -= 2.5
            econ -= 1.2 if not urgent else 0.0

        noise = (rng.uniform(-0.15, 0.15) for _ in _ACTIONS)
        for action, val, eps in zip(_ACTIONS, (econ, roll, level_value, pivot), noise):
            sums[action] += val + eps

    return {action: round(sums[action] / rollouts, 6) for action in _ACTIONS}


def evaluate_macro_actions(
    state: Mapping[str, Any],
    tracker: OpponentTracker | None = None,
    *,
    self_player: str = "self",
    now_s: float = 0.0,
    max_staleness_s: float | None = None,
    seed: int = 42,
    rollouts: int = 64,
    evidence_kind: str = "synthetic",
) -> dict[str, Any]:
    """Estimate macro actions. A scout is fresh through the configured age, inclusive.

    An explicit age limit overrides the tracker's default (otherwise 120 seconds).
    """
    if not isinstance(state, Mapping):
        raise TypeError("state must be a mapping")
    if evidence_kind not in VALID_EVIDENCE_KINDS:
        raise ValueError(f"evidence_kind must be one of {sorted(VALID_EVIDENCE_KINDS)}")
    if not _valid_int(rollouts, min_value=1):
        raise ValueError("rollouts must be an integer >= 1")
    if not _valid_int(seed):
        raise ValueError("seed must be an integer (bool not allowed)")
    if isinstance(now_s, bool) or now_s is None or not isinstance(now_s, (int, float)) or not math.isfinite(float(now_s)):
        raise ValueError("now_s must be a finite number")
    if not isinstance(self_player, str) or not self_player.strip():
        raise ValueError("self_player must be a non-empty string")
    if max_staleness_s is None:
        max_staleness_s = getattr(tracker, "default_max_staleness_s", 120.0)
    if (isinstance(max_staleness_s, bool) or not isinstance(max_staleness_s, (int, float))
            or not math.isfinite(max_staleness_s) or max_staleness_s < 0):
        raise ValueError("max_staleness_s must be a finite non-negative number")

    missing: list[str] = []
    if not _valid_int(state.get("gold"), min_value=0):
        missing.append("gold")
    if not _valid_int(state.get("level"), min_value=1):
        missing.append("level")
    if not _valid_int(state.get("hp"), min_value=0):
        missing.append("hp")

    target = state.get("target_champion")
    has_target = isinstance(target, str) and bool(target.strip())
    raw_cost = state.get("target_cost")
    if has_target:
        if not _valid_int(raw_cost) or raw_cost not in POOL_SIZE_BY_COST:
            missing.append("target_cost")
    elif "target_cost" in state and raw_cost is not None:
        if not _valid_int(raw_cost) or raw_cost not in POOL_SIZE_BY_COST:
            missing.append("target_cost")

    if has_target and "target_copies_needed" in state:
        if not _valid_int(state.get("target_copies_needed"), min_value=1):
            missing.append("target_copies_needed")

    if missing:
        return _abstained_result(evidence_kind=evidence_kind, missing=missing, seed=seed)

    gold: int = state["gold"]
    level: int = state["level"]
    hp: int = state["hp"]
    target_cost: int | None = raw_cost if _valid_int(raw_cost) else None
    copies_needed: int = int(state.get("target_copies_needed", 1)) if has_target else 0

    raw_traits = state.get("self_traits", ())
    traits = list(raw_traits) if isinstance(raw_traits, (list, tuple)) else []
    raw_targets = state.get("self_targets", [target] if has_target else [])
    targets = [str(item) for item in raw_targets if isinstance(item, str) and item.strip()] if isinstance(raw_targets, (list, tuple)) else []
    if has_target and target not in targets:
        targets.insert(0, str(target))

    contested: dict[str, Any] | None = None
    pressure: dict[str, Any] = {
        "contested_risk": "low",
        "recommended_scout_targets": [],
        "next_opponent_probs": {},
        "contested_counts": [],
        "trait_overlap": [],
    }
    if tracker is not None:
        if has_target:
            contested = tracker.get_contested_counts(
                str(target), now_s=float(now_s), include_self=False, self_player=self_player,
                max_staleness_s=max_staleness_s,
            )
        pressure = tracker.summarize_lobby_pressure(
            self_player, traits, targets, now_s=float(now_s), max_staleness_s=max_staleness_s,
        )

    known = int((contested or {}).get("known_copies") or 0)
    minimum = int((contested or {}).get("min_total_copies") or 0)
    unknown_stars = int((contested or {}).get("star_unknown_count") or 0)
    risk = str(pressure.get("contested_risk") or "low")

    # Tracker stale_excluded includes never-seen players. Keep its public summary
    # intact, but charge each living opponent to at most one uncertainty group.
    stale = unscouted = 0
    if tracker is not None:
        self_key = self_player.strip().casefold()
        for key, row in tracker.players.items():
            if key == self_key or row.get("is_self") or row.get("eliminated"):
                continue
            seen = row.get("last_scouted_s")
            if seen is None:
                unscouted += 1
            elif float(now_s) - float(seen) > max_staleness_s:
                stale += 1

    action_values = _simulate_action_evs(
        gold=gold,
        level=level,
        hp=hp,
        target_cost=target_cost,
        copies_needed=copies_needed,
        known_taken=max(known, minimum),
        unknown_stars=unknown_stars,
        stale_count=stale,
        unscouted_count=unscouted,
        contested_risk=risk,
        rollouts=rollouts,
        seed=seed,
    )
    best_action = max(_ACTIONS, key=action_values.__getitem__)

    # Expected Value of Perfect Information (EVPI) over low vs high hidden contestation.
    voi = 0.0
    if tracker is not None and (unknown_stars > 0 or stale > 0 or unscouted > 0):
        ev_low = _simulate_action_evs(
            gold=gold, level=level, hp=hp, target_cost=target_cost, copies_needed=copies_needed,
            known_taken=known, unknown_stars=0, stale_count=0, unscouted_count=0,
            contested_risk="low" if risk != "high" else risk, rollouts=rollouts, seed=seed,
        )
        ev_high = _simulate_action_evs(
            gold=gold, level=level, hp=hp, target_cost=target_cost, copies_needed=copies_needed,
            known_taken=known + 2 * (unknown_stars + stale + unscouted),
            unknown_stars=0, stale_count=0, unscouted_count=0,
            contested_risk="high", rollouts=rollouts, seed=seed,
        )
        ev_with_info = 0.5 * (max(ev_low.values()) + max(ev_high.values()))
        ev_without_info = max(0.5 * (ev_low[a] + ev_high[a]) for a in _ACTIONS)
        evpi = max(0.0, ev_with_info - ev_without_info)
        voi = round(evpi + 0.15 * unscouted + 0.10 * (unknown_stars + stale), 6)

    contested_summary: dict[str, Any] | None = None
    if tracker is not None and has_target:
        contested_summary = dict(contested or {})
        contested_summary.update({
            "contested_risk": risk,
            "trait_overlap": list(pressure.get("trait_overlap") or []),
            "target_contested_counts": list(pressure.get("contested_counts") or []),
        })

    return {
        "schema": _SCHEMA,
        "evidence_kind": evidence_kind,
        "unknown_policy": "unknown != 0",
        "abstained": False,
        "best_action": best_action,
        "action_values": action_values,
        "contested_summary": contested_summary,
        "value_of_information": voi,
        "recommended_scout_targets": list(pressure.get("recommended_scout_targets") or []),
        "next_opponent_probs": dict(pressure.get("next_opponent_probs") or {}),
        "seed": seed,
    }
