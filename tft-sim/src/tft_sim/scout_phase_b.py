"""Phase B preparation: S1+S2 three-arm (A/B/C) scouting policy, harness, and bootstrap.

Implements Draft B v2 on simulator Set 17 (``TFTSet17``) without running the
120-lobby grid:
  - Frozen public champion cost table verification (SHA-256) with explicit
    missing-cost accounting (never defaults unknown cost to 0).
  - Three-argument ``ScoutPolicy`` adapter for ``public_policy.tempo_public``.
  - ``scout_macro_policy_v1`` handling all four exact ``belief_search._ACTIONS``
    (``hold_econ``, ``roll_stabilize``, ``level_up``, ``pivot_line``) with
    filtered fallbacks so ``tempo_public`` never overrides macro decisions.
  - Balanced Arm A activation from fields shared identically across A/B/C
    (never using ``legal_scout_targets``) and step-keyed deterministic RNG
    independent of callback count.
  - Post-hoc hard-spot classification using a read-only harness audit hook
    (never exposed to A/B policies; missing data stays ``None``).
  - Joint lobby-level bootstrap across all three arms and all scout cost levels.

Scope: simulator Set 17 evidence only; not Live Set 19 / Ranked measurements.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
from random import Random
from typing import Any, Callable, Mapping

import numpy as np

from tft_sim.belief_search import evaluate_macro_actions
from tft_sim.public_policy import Observation, tempo_public
from tft_sim.scout_env import (
    DEFAULT_SIMULATOR_SET,
    PASS_ACTION,
    PublicLobbyPlayer,
    ScoutBudgetConfig,
    ScoutLobbyResult,
    ScoutObservation,
    ScoutPolicy,
    ScoutPolicyFactory,
    ScoutRequest,
    play_scout_lobby,
    stateless_scout_factory,
)
from tft_sim.tftgoat import MAX_STEPS, action_type

ARM_A_NO_SCOUT = "arm_A_no_scout"
ARM_B_CONCEALED_SCOUT = "arm_B_concealed_scout"
ARM_C_REVEALED_SCOUT = "arm_C_revealed_scout"
ALL_ARMS = (ARM_A_NO_SCOUT, ARM_B_CONCEALED_SCOUT, ARM_C_REVEALED_SCOUT)

SET17_PUBLIC_COSTS_PATH = (
    Path(__file__).resolve().parents[2] / "docs" / "set17-public-costs-v1.json"
)
SET17_PUBLIC_COSTS_SHA256 = (
    "0da452cb04cf185c98d537e15ec4577b791ce165288491ee2cb10e5e9da0d754"
)


def canonical_cost_table_sha256(costs: Mapping[str, int]) -> str:
    """Compute a deterministic SHA-256 over a static champion_api -> cost mapping."""
    normalized: dict[str, int] = {}
    for api, raw_cost in costs.items():
        if not isinstance(api, str) or not api.strip():
            raise ValueError(f"Invalid champion api key: {api!r}")
        if isinstance(raw_cost, bool) or not isinstance(raw_cost, int) or not (1 <= raw_cost <= 5):
            raise ValueError(f"Invalid champion cost for {api!r}: {raw_cost!r}")
        normalized[api] = raw_cost
    payload = json.dumps(normalized, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def load_public_cost_table(
    path: Path | str | None = None,
    *,
    expected_sha256: str | None = SET17_PUBLIC_COSTS_SHA256,
) -> tuple[dict[str, int], str]:
    """Load and SHA-256-verify the frozen public Set 17 champion cost table."""
    target = Path(path) if path is not None else SET17_PUBLIC_COSTS_PATH
    data = json.loads(target.read_text(encoding="utf-8"))
    if data.get("schema") != "tft.sim.public_cost_table.v1":
        raise ValueError(f"Unexpected public cost table schema: {data.get('schema')!r}")
    raw_costs = data.get("costs")
    if not isinstance(raw_costs, dict) or not raw_costs:
        raise ValueError("Public cost table must contain a non-empty 'costs' mapping")
    costs = {str(k): int(v) for k, v in raw_costs.items()}
    digest = canonical_cost_table_sha256(costs)
    recorded = data.get("costs_sha256")
    if recorded != digest:
        raise ValueError(
            f"Public cost table internal sha256 mismatch: file={recorded!r} computed={digest!r}"
        )
    if expected_sha256 is not None and digest != expected_sha256:
        raise ValueError(
            f"Public cost table expected sha256 mismatch: expected={expected_sha256!r} got={digest!r}"
        )
    return costs, digest


def build_public_cost_table_from_content(set_content: Any) -> tuple[dict[str, int], str]:
    """Extract playable (1..5 cost) static champion costs and SHA-256 from SetContent."""
    costs: dict[str, int] = {}
    for api, champ in set_content.champions.items():
        cost = int(champ.cost)
        if 1 <= cost <= 5:
            costs[str(api)] = cost
    if not costs:
        raise ValueError("SetContent contains no playable 1..5 cost champions")
    return costs, canonical_cost_table_sha256(costs)


def derive_deterministic_seed(*parts: Any) -> int:
    """Derive a deterministic 31-bit integer seed independent of callback counts."""
    joined = "|".join(str(p) for p in parts).encode("utf-8")
    return int.from_bytes(hashlib.sha256(joined).digest()[:4], "big") & 0x7FFFFFFF


@dataclass(frozen=True, slots=True)
class PhaseBSpec:
    """Preregistered Phase B v2 configuration (simulator Set 17, virtual clock)."""

    lobby_seeds: tuple[int, ...] = tuple(range(500000, 500120))
    policy_seed: int = 20261212
    planning_budget_s: float = 12.0
    engine_action_cost_s: float = 1.0
    forced_choice_cost_s: float = 0.0
    round_duration_s: float = 45.0
    max_staleness_s: float = 120.0
    primary_scout_cost_s: float = 2.0
    sensitivity_scout_costs_s: tuple[float, ...] = (1.0, 4.0)
    min_trigger_round: int = 10
    min_trigger_gold: int = 16
    min_trigger_budget_s: float = 4.0
    belief_rollouts: int = 64
    bootstrap_resamples: int = 2000
    bootstrap_seed: int = 0
    simulator_set: str = DEFAULT_SIMULATOR_SET

    @property
    def all_scout_costs_s(self) -> tuple[float, ...]:
        return tuple(sorted({self.primary_scout_cost_s, *self.sensitivity_scout_costs_s}))

    def budget_config_for_arm(self, arm_name: str, scout_round_trip_cost_s: float) -> ScoutBudgetConfig:
        half = float(scout_round_trip_cost_s) / 2.0
        if arm_name == ARM_A_NO_SCOUT:
            return ScoutBudgetConfig(
                planning_budget_s=self.planning_budget_s,
                engine_action_cost_s=self.engine_action_cost_s,
                scout_go_cost_s=half,
                scout_return_cost_s=half,
                round_duration_s=self.round_duration_s,
                allow_scouting=False,
                conceal_scout_snapshots=False,
                forced_choice_cost_s=self.forced_choice_cost_s,
                max_scouts_per_round=1,
                max_staleness_s=self.max_staleness_s,
                simulator_set=self.simulator_set,
            )
        if arm_name == ARM_B_CONCEALED_SCOUT:
            return ScoutBudgetConfig(
                planning_budget_s=self.planning_budget_s,
                engine_action_cost_s=self.engine_action_cost_s,
                scout_go_cost_s=half,
                scout_return_cost_s=half,
                round_duration_s=self.round_duration_s,
                allow_scouting=True,
                conceal_scout_snapshots=True,
                forced_choice_cost_s=self.forced_choice_cost_s,
                max_scouts_per_round=1,
                max_staleness_s=self.max_staleness_s,
                simulator_set=self.simulator_set,
            )
        if arm_name == ARM_C_REVEALED_SCOUT:
            return ScoutBudgetConfig(
                planning_budget_s=self.planning_budget_s,
                engine_action_cost_s=self.engine_action_cost_s,
                scout_go_cost_s=half,
                scout_return_cost_s=half,
                round_duration_s=self.round_duration_s,
                allow_scouting=True,
                conceal_scout_snapshots=False,
                forced_choice_cost_s=self.forced_choice_cost_s,
                max_scouts_per_round=1,
                max_staleness_s=self.max_staleness_s,
                simulator_set=self.simulator_set,
            )
        raise ValueError(f"Unknown arm_name: {arm_name!r}")

    def fixed_opponent_budget_config(self) -> ScoutBudgetConfig:
        return ScoutBudgetConfig(
            planning_budget_s=self.planning_budget_s,
            engine_action_cost_s=self.engine_action_cost_s,
            scout_go_cost_s=1.0,
            scout_return_cost_s=1.0,
            round_duration_s=self.round_duration_s,
            allow_scouting=False,
            conceal_scout_snapshots=False,
            forced_choice_cost_s=self.forced_choice_cost_s,
            max_staleness_s=self.max_staleness_s,
            simulator_set=self.simulator_set,
        )


def tempo_public_scout_adapter(
    obs: ScoutObservation,
    memory: dict[str, Any],
    rng: Random,
) -> int:
    """Three-argument ScoutPolicy adapter wrapping four-argument public_policy.tempo_public."""
    return int(tempo_public(obs.self_obs, obs.legal_engine_actions, memory, rng))


def select_target_champion(
    self_obs: Observation,
    cost_table: Mapping[str, int],
) -> tuple[str | None, int | None, list[str]]:
    """Select the highest-cost owned unit from board+bench using the frozen public cost table.

    Unknown champion APIs are returned in ``unknown_champions`` and are NEVER defaulted to cost 0.
    """
    unknown: list[str] = []
    known_candidates: list[tuple[int, int, str]] = []
    for unit in (*self_obs.board, *self_obs.bench):
        api = str(unit[0])
        star = int(unit[1])
        cost = cost_table.get(api)
        if cost is None:
            if api not in unknown:
                unknown.append(api)
            continue
        known_candidates.append((cost, star, api))
    if not known_candidates:
        return None, None, sorted(unknown)
    # Highest cost, then highest star, then lexicographically first api_name.
    known_candidates.sort(key=lambda item: (-item[0], -item[1], item[2]))
    best_cost, _, best_api = known_candidates[0]
    return best_api, best_cost, sorted(unknown)


def select_target_seat(public_lobby: tuple[PublicLobbyPlayer, ...]) -> str | None:
    """Choose the target opponent strictly from public_lobby before any board is inspected."""
    living = [p for p in public_lobby if not p.is_self and not p.eliminated]
    if not living:
        return None
    living.sort(key=lambda p: (-p.hp, -p.level, p.seat))
    return living[0].seat


def _copies_needed_for_next_star(self_obs: Observation, champion_api: str) -> int:
    total = 0
    for unit in (*self_obs.board, *self_obs.bench):
        if str(unit[0]) == champion_api:
            star = int(unit[1])
            total += {1: 1, 2: 3, 3: 9}.get(star, 1)
    if total >= 9:
        return 0
    if total >= 3:
        return max(1, 9 - total)
    return max(1, 3 - total)


def apply_macro_action(
    macro: str,
    obs: ScoutObservation,
    *,
    target_champion: str,
    target_cost: int,
    cost_table: Mapping[str, int],
) -> int:
    """Map one of belief_search._ACTIONS to a legal engine action with filtered fallback."""
    legal = obs.legal_engine_actions
    self_obs = obs.self_obs

    # 1. Forced choices (augment / god) take absolute precedence so engine never stalls.
    if self_obs.augment_offer or self_obs.god_offer:
        for act in legal:
            if action_type(act) in ("PICK_AUGMENT", "PICK_GOD"):
                return act
        return legal[0]

    legal_set = set(legal)

    def _first_field_action(*, avoid_target: bool = False) -> int | None:
        if len(self_obs.board) >= self_obs.level:
            return None
        fallback: int | None = None
        for act in legal:
            if 17 <= act < 26:
                bench_idx = act - 17
                if bench_idx < len(self_obs.bench):
                    api = str(self_obs.bench[bench_idx][0])
                    if avoid_target and api == target_champion:
                        if fallback is None:
                            fallback = act
                        continue
                return act
        return None if avoid_target else fallback

    def _shop_buy_candidates(*, exclude_target: bool = False, only_target: bool = False) -> list[tuple[int, int]]:
        """Return list of (cost, action_id) for legal shop buys matching filter."""
        found: list[tuple[int, int]] = []
        for idx, slot in enumerate(self_obs.shop[:5]):
            act = 3 + idx
            if act not in legal_set or slot is None:
                continue
            api, price = str(slot[0]), int(slot[1])
            if only_target and api != target_champion:
                continue
            if exclude_target and api == target_champion:
                continue
            known_cost = cost_table.get(api, price)
            found.append((known_cost, act))
        found.sort(key=lambda item: (-item[0], item[1]))
        return found

    if macro == "hold_econ":
        field_act = _first_field_action(avoid_target=False)
        if field_act is not None:
            return field_act
        # Never reroll (1), and never buy XP (2) below 50 gold.
        if self_obs.gold >= 50 and 2 in legal_set:
            return 2
        return PASS_ACTION

    if macro == "level_up":
        field_act = _first_field_action(avoid_target=False)
        if field_act is not None:
            return field_act
        if 2 in legal_set and self_obs.gold >= 14:
            return 2
        if len(self_obs.board) < self_obs.level:
            buys = _shop_buy_candidates()
            if buys:
                return buys[0][1]
        return PASS_ACTION

    if macro == "roll_stabilize":
        field_act = _first_field_action(avoid_target=False)
        if field_act is not None:
            return field_act
        target_buys = _shop_buy_candidates(only_target=True)
        if target_buys:
            return target_buys[0][1]
        if len(self_obs.board) < self_obs.level:
            buys = _shop_buy_candidates()
            if buys:
                return buys[0][1]
        if 1 in legal_set and self_obs.gold >= 20:
            return 1
        return PASS_ACTION

    if macro == "pivot_line":
        # Strictly exclude target_champion from BOTH main path and fallback.
        field_act = _first_field_action(avoid_target=True)
        if field_act is not None:
            return field_act
        alt_buys = _shop_buy_candidates(exclude_target=True)
        high_tier_alts = [item for item in alt_buys if item[0] >= target_cost]
        if high_tier_alts:
            return high_tier_alts[0][1]
        if len(self_obs.board) < self_obs.level and alt_buys:
            return alt_buys[0][1]
        if 1 in legal_set and self_obs.gold >= 20:
            return 1
        return PASS_ACTION

    raise ValueError(f"Unsupported macro action {macro!r}; expected one of hold_econ/roll_stabilize/level_up/pivot_line")


@dataclass
class PolicyDecisionEvent:
    """One recorded post-trigger engine decision by the measured seat."""

    round_index: int
    engine_step_index: int
    now_s: float
    remaining_budget_s: float
    macro_action: str
    engine_action: int
    macro_seed: int
    scouted_seats: tuple[str, ...]
    known_target_copies: int
    stale_excluded: int


@dataclass
class MeasuredSeatTrace:
    """Per-arm diagnostic trace for the single measured seat in one lobby."""

    arm_name: str
    lobby_seed: int
    measured_seat: str
    cost_table_sha256: str
    triggered: bool = False
    trigger_round: int | None = None
    trigger_engine_step: int | None = None
    trigger_now_s: float | None = None
    trigger_hp: int | None = None
    trigger_gold: int | None = None
    target_champion: str | None = None
    target_cost: int | None = None
    target_seat: str | None = None
    missing_cost_champions: list[str] = field(default_factory=list)
    prefix_actions: list[tuple[int, int, int]] = field(default_factory=list)
    post_trigger_events: list[PolicyDecisionEvent] = field(default_factory=list)
    engine_actions: list[tuple[int, int, int]] = field(default_factory=list)


def make_scout_macro_policy_v1(
    *,
    spec: PhaseBSpec,
    lobby_seed: int,
    arm_name: str,
    cost_table: Mapping[str, int],
    cost_table_sha256: str,
    trace_out: MeasuredSeatTrace,
) -> ScoutPolicyFactory:
    """Build a fresh-callable factory for ``scout_macro_policy_v1``.

    The policy inspects ONLY ``ScoutObservation`` fields. Arm A and Arm B/C share
    the exact same trigger eligibility check (independent of ``legal_scout_targets``),
    the same target selection, and step-keyed RNG seeds independent of callback count.
    """

    def factory() -> ScoutPolicy:
        def policy(obs: ScoutObservation, memory: dict[str, Any], rng: Random) -> int | ScoutRequest:
            engine_step_idx = int(memory.get("engine_step_index", 0))

            # 1. Check the single preregistered scout/macro opportunity (shared across A/B/C).
            if not memory.get("opportunity_triggered"):
                can_check = (
                    obs.round_index >= spec.min_trigger_round
                    and obs.self_obs.gold >= spec.min_trigger_gold
                    and not obs.self_obs.passed
                    and not obs.self_obs.augment_offer
                    and not obs.self_obs.god_offer
                    and obs.remaining_budget_s + 1e-9 >= spec.min_trigger_budget_s
                )
                if can_check:
                    target_champ, target_cost, unknown = select_target_champion(
                        obs.self_obs, cost_table
                    )
                    for u in unknown:
                        if u not in trace_out.missing_cost_champions:
                            trace_out.missing_cost_champions.append(u)
                    target_seat = select_target_seat(obs.public_lobby)
                    # Do NOT trigger when any owned champion cost is unknown or no valid target exists.
                    if target_champ is not None and target_cost is not None and target_seat is not None and not unknown:
                        memory["opportunity_triggered"] = True
                        memory["target_champion"] = target_champ
                        memory["target_cost"] = target_cost
                        memory["target_seat"] = target_seat
                        trace_out.triggered = True
                        trace_out.trigger_round = obs.round_index
                        trace_out.trigger_engine_step = engine_step_idx
                        trace_out.trigger_now_s = obs.now_s
                        trace_out.trigger_hp = obs.self_obs.hp
                        trace_out.trigger_gold = obs.self_obs.gold
                        trace_out.target_champion = target_champ
                        trace_out.target_cost = target_cost
                        trace_out.target_seat = target_seat
                        if obs.scouting_enabled:
                            memory["scout_dispatched"] = True
                            # Do NOT consume rng or advance engine_step_index when requesting scout.
                            return ScoutRequest(target_seat)

            # 2. Pre-trigger baseline: identical tempo_public across A, B, and C.
            if not memory.get("opportunity_triggered"):
                act = tempo_public_scout_adapter(obs, memory, rng)
                trace_out.prefix_actions.append((obs.round_index, engine_step_idx, act))
                trace_out.engine_actions.append((obs.round_index, engine_step_idx, act))
                memory["engine_step_index"] = engine_step_idx + 1
                return act

            # 3. Post-trigger macro decision (identical code path for A, B, and C).
            target_champ = str(memory["target_champion"])
            target_cost = int(memory["target_cost"])
            tracker = obs.to_opponent_tracker()
            macro_seed = derive_deterministic_seed(
                spec.policy_seed, lobby_seed, obs.seat, obs.round_index, engine_step_idx
            )
            macro_state = {
                "gold": obs.self_obs.gold,
                "level": obs.self_obs.level,
                "hp": obs.self_obs.hp,
                "target_champion": target_champ,
                "target_cost": target_cost,
                "target_copies_needed": max(1, _copies_needed_for_next_star(obs.self_obs, target_champ)),
            }
            eval_out = evaluate_macro_actions(
                macro_state,
                tracker,
                self_player=obs.seat,
                now_s=obs.now_s,
                seed=macro_seed,
                rollouts=spec.belief_rollouts,
                evidence_kind="synthetic",
            )
            macro = str(eval_out["best_action"])
            act = apply_macro_action(
                macro,
                obs,
                target_champion=target_champ,
                target_cost=target_cost,
                cost_table=cost_table,
            )
            summary = eval_out.get("contested_summary") or {}
            trace_out.post_trigger_events.append(
                PolicyDecisionEvent(
                    round_index=obs.round_index,
                    engine_step_index=engine_step_idx,
                    now_s=obs.now_s,
                    remaining_budget_s=obs.remaining_budget_s,
                    macro_action=macro,
                    engine_action=act,
                    macro_seed=macro_seed,
                    scouted_seats=tuple(s.seat for s in obs.scouted_boards),
                    known_target_copies=int(summary.get("known_copies") or 0),
                    stale_excluded=int(summary.get("stale_excluded") or 0),
                )
            )
            trace_out.engine_actions.append((obs.round_index, engine_step_idx, act))
            memory["engine_step_index"] = engine_step_idx + 1
            return act

        return policy

    return factory


@dataclass
class ArmLobbyOutcome:
    """Outcome of one arm inside a paired three-arm lobby."""

    arm_name: str
    scout_round_trip_cost_s: float
    completed: bool
    steps: int
    measured_seat: str
    measured_placement: int
    score: float  # -placement (higher is better)
    measured_role_stats: dict[str, Any]
    fixed_opponents_role_stats: dict[str, Any]
    trace: MeasuredSeatTrace


@dataclass
class ThreeArmLobbyRecord:
    """Paired A/B/C record for one lobby seed at one scout round-trip cost."""

    lobby_seed: int
    measured_seat: str
    scout_round_trip_cost_s: float
    arms: dict[str, ArmLobbyOutcome]
    prefix_identical_abc: bool
    opportunity_triggered: bool
    action_switched_c_vs_b: bool
    post_hoc_target_copies_at_trigger: int | None
    post_hoc_hard_spot: bool | None


def _count_copies_in_player(player: Any, champion_api: str) -> int:
    total = 0
    for unit in (*player.board, *player.bench):
        if str(unit.champion_api) == champion_api:
            star = int(unit.star)
            total += {1: 1, 2: 3, 3: 9}.get(star, 1)
    return total


def _role_stats_from_result(result: ScoutLobbyResult) -> tuple[dict[str, Any], dict[str, Any]]:
    """Separate role names (measured_seat vs fixed_opponents) from arm names (A/B/C)."""
    grouped = result.group_summary()
    return grouped["A"], grouped["B"]


def run_three_arm_lobby(
    env_factory: Callable[[], Any],
    *,
    lobby_seed: int,
    scout_round_trip_cost_s: float,
    spec: PhaseBSpec,
    cost_table: Mapping[str, int],
    cost_table_sha256: str,
    seats: tuple[str, ...] | None = None,
    measured_seat: str | None = None,
    arms_to_run: tuple[str, ...] = ALL_ARMS,
    max_steps: int = MAX_STEPS,
) -> ThreeArmLobbyRecord:
    """Run paired arms on one lobby seed with strict harness invariants and post-hoc audit."""
    seat_tuple = seats if seats is not None else tuple(f"player_{i}" for i in range(8))
    target_measured = (
        measured_seat
        if measured_seat is not None
        else seat_tuple[lobby_seed % len(seat_tuple)]
    )
    if target_measured not in seat_tuple:
        raise ValueError(f"measured_seat {target_measured!r} not in seats {seat_tuple!r}")

    # Role map for play_scout_lobby: "A" = measured_seat, "B" = fixed_opponents (renamed in output).
    role_groups = {s: ("A" if s == target_measured else "B") for s in seat_tuple}
    lobby_policy_seed = derive_deterministic_seed(spec.policy_seed, lobby_seed)
    opp_cfg = spec.fixed_opponent_budget_config()

    arm_outcomes: dict[str, ArmLobbyOutcome] = {}
    post_hoc_copies_by_arm: dict[str, int | None] = {}

    for arm_name in arms_to_run:
        trace = MeasuredSeatTrace(
            arm_name=arm_name,
            lobby_seed=lobby_seed,
            measured_seat=target_measured,
            cost_table_sha256=cost_table_sha256,
        )
        captured_pre_intervention: dict[str, int | None] = {"target_copies": None}

        def audit_hook(_step: int, state: Any, _actions: Mapping[str, int]) -> None:
            if (
                captured_pre_intervention["target_copies"] is None
                and trace.triggered
                and trace.target_seat is not None
                and trace.target_champion is not None
                and trace.target_seat in state.players
            ):
                captured_pre_intervention["target_copies"] = _count_copies_in_player(
                    state.players[trace.target_seat], trace.target_champion
                )

        arm_cfg = spec.budget_config_for_arm(arm_name, scout_round_trip_cost_s)
        env = env_factory()
        res = play_scout_lobby(
            env,
            seed=lobby_seed,
            factory_a=make_scout_macro_policy_v1(
                spec=spec,
                lobby_seed=lobby_seed,
                arm_name=arm_name,
                cost_table=cost_table,
                cost_table_sha256=cost_table_sha256,
                trace_out=trace,
            ),
            factory_b=stateless_scout_factory(tempo_public_scout_adapter),
            policy_seed=lobby_policy_seed,
            config_a=arm_cfg,
            config_b=opp_cfg,
            groups=role_groups,
            max_steps=max_steps,
            step_audit_hook=audit_hook,
        )
        measured_stats, opp_stats = _role_stats_from_result(res)

        # Enforce strict harness scout invariants.
        scouts_done = int(measured_stats["scouts_performed"])
        concealed_done = int(measured_stats["concealed_scouts_performed"])
        if scouts_done > 1:
            raise AssertionError(f"{arm_name} seed={lobby_seed} exceeded scouts_performed <= 1: {scouts_done}")
        if arm_name == ARM_A_NO_SCOUT and (scouts_done != 0 or concealed_done != 0):
            raise AssertionError(f"{arm_name} seed={lobby_seed} must perform 0 scouts")
        if arm_name == ARM_B_CONCEALED_SCOUT and concealed_done != scouts_done:
            raise AssertionError(f"{arm_name} seed={lobby_seed} concealed_scouts != scouts_performed")
        if arm_name == ARM_C_REVEALED_SCOUT and concealed_done != 0:
            raise AssertionError(f"{arm_name} seed={lobby_seed} had concealed scouts: {concealed_done}")
        if len(res.placements_a) != 1:
            raise AssertionError(f"{arm_name} seed={lobby_seed} expected 1 measured placement, got {res.placements_a}")

        placement = int(res.placements_a[0])
        arm_outcomes[arm_name] = ArmLobbyOutcome(
            arm_name=arm_name,
            scout_round_trip_cost_s=float(scout_round_trip_cost_s),
            completed=res.completed,
            steps=res.steps,
            measured_seat=target_measured,
            measured_placement=placement,
            score=float(-placement),
            measured_role_stats=measured_stats,
            fixed_opponents_role_stats=opp_stats,
            trace=trace,
        )
        post_hoc_copies_by_arm[arm_name] = captured_pre_intervention["target_copies"]

    prefixes = [arm_outcomes[a].trace.prefix_actions for a in arms_to_run]
    prefix_identical = all(p == prefixes[0] for p in prefixes[1:]) if len(prefixes) >= 2 else True
    triggered = any(arm_outcomes[a].trace.triggered for a in arms_to_run)

    switched_c_vs_b = False
    if ARM_B_CONCEALED_SCOUT in arm_outcomes and ARM_C_REVEALED_SCOUT in arm_outcomes:
        b_post = [
            (ev.round_index, ev.engine_step_index, ev.engine_action)
            for ev in arm_outcomes[ARM_B_CONCEALED_SCOUT].trace.post_trigger_events
        ]
        c_post = [
            (ev.round_index, ev.engine_step_index, ev.engine_action)
            for ev in arm_outcomes[ARM_C_REVEALED_SCOUT].trace.post_trigger_events
        ]
        switched_c_vs_b = b_post != c_post

    # Post-hoc hard-spot classification (missing stays None, NEVER defaulted to 0).
    ref_arm = next(iter(arms_to_run))
    ref_trace = arm_outcomes[ref_arm].trace
    post_hoc_copies = post_hoc_copies_by_arm.get(ref_arm)
    if not triggered or ref_trace.trigger_hp is None or post_hoc_copies is None:
        hard_spot: bool | None = None
    else:
        hard_spot = (ref_trace.trigger_hp <= 50) or (post_hoc_copies >= 3)

    return ThreeArmLobbyRecord(
        lobby_seed=lobby_seed,
        measured_seat=target_measured,
        scout_round_trip_cost_s=float(scout_round_trip_cost_s),
        arms=arm_outcomes,
        prefix_identical_abc=prefix_identical,
        opportunity_triggered=triggered,
        action_switched_c_vs_b=switched_c_vs_b,
        post_hoc_target_copies_at_trigger=post_hoc_copies,
        post_hoc_hard_spot=hard_spot,
    )


def joint_bootstrap_phase_b(
    records_by_cost: Mapping[float, list[ThreeArmLobbyRecord]],
    *,
    primary_cost_s: float = 2.0,
    resamples: int = 2000,
    seed: int = 0,
) -> dict[str, Any]:
    """Joint lobby-level bootstrap keeping all 3 arms and all costs aligned per draw."""
    costs = sorted(float(c) for c in records_by_cost)
    if not costs:
        raise ValueError("records_by_cost must be non-empty")
    seed_order = [r.lobby_seed for r in records_by_cost[costs[0]]]
    n_lobbies = len(seed_order)
    if n_lobbies == 0:
        raise ValueError("At least one lobby record is required")
    for c in costs[1:]:
        if [r.lobby_seed for r in records_by_cost[c]] != seed_order:
            raise ValueError(f"Lobby seed alignment mismatch at cost {c}")

    rng = np.random.default_rng(seed)
    idx_matrix = rng.integers(0, n_lobbies, size=(resamples, n_lobbies))

    by_cost: dict[str, dict[str, Any]] = {}
    for c in costs:
        recs = records_by_cost[c]
        s_a = np.array([r.arms[ARM_A_NO_SCOUT].score for r in recs], dtype=np.float64)
        s_b = np.array([r.arms[ARM_B_CONCEALED_SCOUT].score for r in recs], dtype=np.float64)
        s_c = np.array([r.arms[ARM_C_REVEALED_SCOUT].score for r in recs], dtype=np.float64)

        def _ci(diff: np.ndarray) -> dict[str, Any]:
            boot_means = diff[idx_matrix].mean(axis=1)
            lo, hi = np.percentile(boot_means, [2.5, 97.5])
            return {
                "mean": float(diff.mean()),
                "ci95": [float(lo), float(hi)],
            }

        hard_recs = [r for r in recs if r.post_hoc_hard_spot is True]
        missing_hard = sum(1 for r in recs if r.post_hoc_hard_spot is None)
        by_cost[f"{c:.1f}s"] = {
            "n_lobbies": n_lobbies,
            "n_triggered": sum(1 for r in recs if r.opportunity_triggered),
            "n_scouts_arm_B": sum(
                int(r.arms[ARM_B_CONCEALED_SCOUT].measured_role_stats["scouts_performed"])
                for r in recs
            ),
            "n_scouts_arm_C": sum(
                int(r.arms[ARM_C_REVEALED_SCOUT].measured_role_stats["scouts_performed"])
                for r in recs
            ),
            "n_action_switched_C_vs_B": sum(1 for r in recs if r.action_switched_c_vs_b),
            "n_hard_spot": len(hard_recs),
            "n_hard_spot_missing": missing_hard,
            "C_minus_A": _ci(s_c - s_a),
            "B_minus_A": _ci(s_b - s_a),
            "C_minus_B": _ci(s_c - s_b),
            "bot2_rate_all": {
                arm: float(np.mean([r.arms[arm].measured_placement >= 7 for r in recs]))
                for arm in ALL_ARMS
            },
            "bot2_rate_hard_spot": (
                {
                    arm: float(np.mean([r.arms[arm].measured_placement >= 7 for r in hard_recs]))
                    for arm in ALL_ARMS
                }
                if hard_recs
                else None
            ),
            "rejected_actions_by_arm": {
                arm: sum(int(r.arms[arm].measured_role_stats["rejected_action_count"]) for r in recs)
                for arm in ALL_ARMS
            },
            "budget_blocked_steps_by_arm": {
                arm: sum(int(r.arms[arm].measured_role_stats["budget_blocked_steps"]) for r in recs)
                for arm in ALL_ARMS
            },
            "partial_budget_blocked_steps_by_arm": {
                arm: sum(int(r.arms[arm].measured_role_stats["partial_budget_blocked_steps"]) for r in recs)
                for arm in ALL_ARMS
            },
        }

    primary_key = f"{float(primary_cost_s):.1f}s"
    return {
        "n_lobbies": n_lobbies,
        "resamples": resamples,
        "bootstrap_seed": seed,
        "primary_endpoint": {
            "cost": primary_key,
            "metric": "C_minus_A",
            "result": by_cost[primary_key]["C_minus_A"] if primary_key in by_cost else None,
        },
        "by_cost": by_cost,
    }
