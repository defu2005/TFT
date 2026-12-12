"""Phase A scouting boundary and per-seat planning clock for TFT_GOAT (Set 17).

Enforces three invariants required before any paired scouting placement experiment:
  1. Partial observability at the policy boundary: measured policies never receive
     ``env`` or ``env._state``; they receive only an immutable ``ScoutObservation``
     with strictly separated public lobby scoreboard fields and scout-gated board
     snapshots.
  2. Targeted snapshot isolation: scouting one opponent reveals only that opponent's
     board/bench/traits frozen at the inspection timestamp (never unscouted seats
     and never live pointers to future state).
  3. Explicit per-seat time budget: scouting consumes round-trip time (go + return)
     without sending ``PASS`` to the engine, reducing remaining planning budget so
     exhausted seats genuinely miss subsequent planning actions.

Scope: simulator evidence for Set 17 (``TFTSet17``) only; not Live Set 19 measurements.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import partial
import math
from random import Random
from types import MappingProxyType
from typing import Any, Callable, Mapping

from tft_sim.opponent_tracker import OpponentTracker
from tft_sim.public_policy import Observation, candidates, observe
from tft_sim.tftgoat import MAX_STEPS, action_type, seat_groups

PASS_ACTION = 0
DEFAULT_SIMULATOR_SET = "TFTSet17"
FORCED_ACTION_TYPES = frozenset({"PICK_AUGMENT", "PICK_GOD", "REROLL_AUGMENT"})


@dataclass(frozen=True, slots=True)
class ScoutRequest:
    """Explicit policy decision to visit one opponent board and return."""

    target_seat: str


@dataclass(frozen=True, slots=True)
class PublicLobbyPlayer:
    """Public scoreboard fields visible without scouting (no champion identities)."""

    seat: str
    hp: int
    level: int
    board_unit_count: int
    eliminated: bool
    is_self: bool


@dataclass(frozen=True, slots=True)
class ScoutedUnit:
    """Frozen unit summary captured during an explicit scout visit."""

    champion_api: str
    star: int
    items: int
    item_apis: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ScoutedBoardSnapshot:
    """Frozen board and bench snapshot captured when scouting one opponent."""

    seat: str
    scouted_round: int
    scouted_at_s: float
    board: tuple[ScoutedUnit, ...]
    bench: tuple[ScoutedUnit, ...]
    traits: tuple[str, ...]


def _validate_finite_non_negative(name: str, value: Any) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value < 0
    ):
        raise ValueError(f"{name} must be a finite non-negative number")
    return float(value)


@dataclass(frozen=True, slots=True)
class ScoutBudgetConfig:
    """Per-seat planning time budget and action/scouting time costs (in seconds)."""

    planning_budget_s: float = 30.0
    engine_action_cost_s: float = 1.0
    scout_go_cost_s: float = 1.0
    scout_return_cost_s: float = 1.0
    round_duration_s: float = 45.0
    allow_scouting: bool = True
    conceal_scout_snapshots: bool = False
    action_type_costs_s: tuple[tuple[str, float], ...] = ()
    forced_choice_cost_s: float = 0.0
    max_scouts_per_step: int = 8
    max_scouts_per_round: int | None = None
    max_staleness_s: float = 120.0
    simulator_set: str = DEFAULT_SIMULATOR_SET

    def __post_init__(self) -> None:
        _validate_finite_non_negative("planning_budget_s", self.planning_budget_s)
        _validate_finite_non_negative("engine_action_cost_s", self.engine_action_cost_s)
        _validate_finite_non_negative("scout_go_cost_s", self.scout_go_cost_s)
        _validate_finite_non_negative("scout_return_cost_s", self.scout_return_cost_s)
        _validate_finite_non_negative("round_duration_s", self.round_duration_s)
        if self.round_duration_s < self.planning_budget_s:
            raise ValueError("round_duration_s must be >= planning_budget_s")
        _validate_finite_non_negative("forced_choice_cost_s", self.forced_choice_cost_s)
        if isinstance(self.max_scouts_per_step, bool) or not isinstance(self.max_scouts_per_step, int) or self.max_scouts_per_step < 1:
            raise ValueError("max_scouts_per_step must be an integer >= 1")
        if self.max_scouts_per_round is not None and (
            isinstance(self.max_scouts_per_round, bool)
            or not isinstance(self.max_scouts_per_round, int)
            or self.max_scouts_per_round < 1
        ):
            raise ValueError("max_scouts_per_round must be None or an integer >= 1")
        _validate_finite_non_negative("max_staleness_s", self.max_staleness_s)
        for name, cost in self.action_type_costs_s:
            _validate_finite_non_negative(f"action_type_costs_s[{name!r}]", cost)

    @property
    def scout_round_trip_cost_s(self) -> float:
        return self.scout_go_cost_s + self.scout_return_cost_s

    def cost_for_engine_action(self, action_id: int) -> float:
        if action_id == PASS_ACTION:
            return 0.0
        kind = action_type(action_id)
        if kind in FORCED_ACTION_TYPES:
            return self.forced_choice_cost_s
        for override_kind, cost in self.action_type_costs_s:
            if override_kind == kind:
                return cost
        return self.engine_action_cost_s


class ConfiguredOpponentTracker(OpponentTracker):
    """OpponentTracker bound to ScoutBudgetConfig.max_staleness_s by default."""

    def __init__(self, *, default_max_staleness_s: float = 120.0) -> None:
        super().__init__()
        if (
            isinstance(default_max_staleness_s, bool)
            or not isinstance(default_max_staleness_s, (int, float))
            or not math.isfinite(default_max_staleness_s)
            or default_max_staleness_s < 0
        ):
            raise ValueError("default_max_staleness_s must be a finite non-negative number")
        self.default_max_staleness_s = float(default_max_staleness_s)

    def get_contested_counts(
        self,
        champion_id: str,
        *,
        now_s: float,
        max_staleness_s: float | None = None,
        include_self: bool = False,
        self_player: str | None = None,
    ) -> dict[str, Any]:
        threshold = self.default_max_staleness_s if max_staleness_s is None else max_staleness_s
        return super().get_contested_counts(
            champion_id,
            now_s=now_s,
            max_staleness_s=threshold,
            include_self=include_self,
            self_player=self_player,
        )

    def summarize_lobby_pressure(
        self,
        self_player: str,
        self_traits: Any,
        self_targets: Any,
        *,
        now_s: float,
        max_staleness_s: float | None = None,
    ) -> dict[str, Any]:
        threshold = self.default_max_staleness_s if max_staleness_s is None else max_staleness_s
        return super().summarize_lobby_pressure(
            self_player,
            self_traits,
            self_targets,
            now_s=now_s,
            max_staleness_s=threshold,
        )


@dataclass(frozen=True, slots=True)
class ScoutObservation:
    """Exact immutable observation passed to measured policies (no env reference)."""

    simulator_set: str
    seat: str
    round_index: int
    now_s: float
    planning_budget_s: float
    remaining_budget_s: float
    scouting_enabled: bool
    self_obs: Observation
    public_lobby: tuple[PublicLobbyPlayer, ...]
    scouted_boards: tuple[ScoutedBoardSnapshot, ...]
    legal_engine_actions: tuple[int, ...]
    legal_scout_targets: tuple[str, ...]
    max_staleness_s: float = 120.0

    def scouted_map(self) -> dict[str, ScoutedBoardSnapshot]:
        return {snap.seat: snap for snap in self.scouted_boards}

    def staleness_s(self, target_seat: str) -> float | None:
        snap = self.scouted_map().get(target_seat)
        if snap is None:
            return None
        return max(0.0, self.now_s - snap.scouted_at_s)

    def to_opponent_tracker(self) -> ConfiguredOpponentTracker:
        """Build a fresh OpponentTracker from strictly permitted HUD + scout fields."""
        tracker = ConfiguredOpponentTracker(default_max_staleness_s=self.max_staleness_s)
        tracker.ingest_lobby_hp(
            [
                {"player": p.seat, "hp": p.hp, "is_self": p.is_self}
                for p in self.public_lobby
            ],
            t_sec=self.now_s,
            stage=str(self.round_index),
        )
        for snap in self.scouted_boards:
            tracker.ingest_scout_observation(
                snap.seat,
                t_sec=snap.scouted_at_s,
                stage=str(snap.scouted_round),
                units=[
                    {
                        "champion": u.champion_api,
                        "star": u.star,
                        "items": list(u.item_apis),
                    }
                    for u in snap.board
                ],
                bench_units=[
                    {
                        "champion": u.champion_api,
                        "star": u.star,
                        "items": list(u.item_apis),
                    }
                    for u in snap.bench
                ],
                traits=[{"name": trait} for trait in snap.traits],
            )
        return tracker


@dataclass
class SeatScoutStats:
    """Per-seat accounting of scouting activity and budget-blocked planning steps."""

    seat: str
    group: str
    scouts_performed: int = 0
    concealed_scouts_performed: int = 0
    scout_targets_visited: list[str] = field(default_factory=list)
    scout_time_spent_s: float = 0.0
    engine_actions_taken: int = 0
    action_time_spent_s: float = 0.0
    budget_blocked_steps: int = 0
    budget_blocked_candidates: int = 0
    partial_budget_blocked_steps: int = 0
    partial_budget_blocked_candidates: int = 0
    rejected_actions: list[tuple[int, int]] = field(default_factory=list)


@dataclass
class ScoutLobbyResult:
    """Result of one bounded-observability lobby rollout."""

    seed: int
    simulator_set: str
    placements_a: list[int] = field(default_factory=list)
    placements_b: list[int] = field(default_factory=list)
    completed: bool = False
    steps: int = 0
    seat_stats: dict[str, SeatScoutStats] = field(default_factory=dict)

    def group_summary(self) -> dict[str, dict[str, Any]]:
        """Aggregate scouting, budget-blocking, and mask-rejection stats by group."""
        summary: dict[str, dict[str, Any]] = {}
        for group in ("A", "B"):
            seats = [st for st in self.seat_stats.values() if st.group == group]
            summary[group] = {
                "seats": len(seats),
                "scouts_performed": sum(st.scouts_performed for st in seats),
                "concealed_scouts_performed": sum(st.concealed_scouts_performed for st in seats),
                "scout_time_spent_s": sum(st.scout_time_spent_s for st in seats),
                "engine_actions_taken": sum(st.engine_actions_taken for st in seats),
                "action_time_spent_s": sum(st.action_time_spent_s for st in seats),
                "budget_blocked_steps": sum(st.budget_blocked_steps for st in seats),
                "budget_blocked_candidates": sum(st.budget_blocked_candidates for st in seats),
                "partial_budget_blocked_steps": sum(st.partial_budget_blocked_steps for st in seats),
                "partial_budget_blocked_candidates": sum(st.partial_budget_blocked_candidates for st in seats),
                "rejected_action_count": sum(len(st.rejected_actions) for st in seats),
                "rejected_actions_by_seat": {
                    st.seat: list(st.rejected_actions) for st in seats if st.rejected_actions
                },
            }
        return summary


ScoutPolicy = Callable[[ScoutObservation, dict[str, Any], Random], int | ScoutRequest]
ScoutPolicyFactory = Callable[[], ScoutPolicy]


def _extract_public_lobby(state: Any, self_seat: str) -> tuple[PublicLobbyPlayer, ...]:
    rows: list[PublicLobbyPlayer] = []
    for seat in sorted(state.players):
        player = state.players[seat]
        hp = int(player.hp)
        rows.append(
            PublicLobbyPlayer(
                seat=seat,
                hp=hp,
                level=int(player.level),
                board_unit_count=len(player.board),
                eliminated=hp <= 0,
                is_self=(seat == self_seat),
            )
        )
    return tuple(rows)


def _extract_unit_tuple(group: Any) -> tuple[ScoutedUnit, ...]:
    return tuple(
        ScoutedUnit(
            champion_api=str(u.champion_api),
            star=int(u.star),
            items=int(getattr(u, "items", len(getattr(u, "item_apis", ())))),
            item_apis=tuple(str(item) for item in getattr(u, "item_apis", ())),
        )
        for u in group
    )


def _extract_traits(state: Any, player: Any) -> tuple[str, ...]:
    champions = state.set_content.champions
    found: set[str] = set()
    for unit in player.board:
        champ = champions[unit.champion_api]
        for trait in champ.traits:
            found.add(str(trait))
    return tuple(sorted(found))


def _capture_opponent_snapshot(
    state: Any,
    target_seat: str,
    *,
    now_s: float,
) -> ScoutedBoardSnapshot:
    player = state.players[target_seat]
    return ScoutedBoardSnapshot(
        seat=target_seat,
        scouted_round=int(state.round_index),
        scouted_at_s=float(now_s),
        board=_extract_unit_tuple(player.board),
        bench=_extract_unit_tuple(player.bench),
        traits=_extract_traits(state, player),
    )


def _is_forced_choice(self_obs: Observation) -> bool:
    return bool(self_obs.augment_offer or self_obs.god_offer)


def _filter_engine_actions(
    raw_candidates: tuple[int, ...],
    remaining_budget_s: float,
    config: ScoutBudgetConfig,
) -> tuple[tuple[int, ...], int]:
    """Keep actions affordable under remaining_budget_s; return (legal, blocked_non_pass_count)."""
    allowed: list[int] = []
    blocked_non_pass = 0
    eps = 1e-9
    for act in raw_candidates:
        cost = config.cost_for_engine_action(act)
        if act == PASS_ACTION or cost <= remaining_budget_s + eps:
            allowed.append(act)
        else:
            blocked_non_pass += 1
    return tuple(allowed), blocked_non_pass


def _legal_scout_targets(
    self_obs: Observation,
    public_lobby: tuple[PublicLobbyPlayer, ...],
    remaining_budget_s: float,
    config: ScoutBudgetConfig,
    *,
    scouts_this_round: int = 0,
) -> tuple[str, ...]:
    if not config.allow_scouting or self_obs.passed or _is_forced_choice(self_obs):
        return ()
    if config.max_scouts_per_round is not None and scouts_this_round >= config.max_scouts_per_round:
        return ()
    if remaining_budget_s + 1e-9 < config.scout_round_trip_cost_s:
        return ()
    return tuple(
        p.seat for p in public_lobby if not p.is_self and not p.eliminated
    )


@dataclass
class _SeatRuntime:
    seat: str
    group: str
    config: ScoutBudgetConfig
    policy: ScoutPolicy
    memory: dict[str, Any]
    rng: Random
    stats: SeatScoutStats
    snapshots: dict[str, ScoutedBoardSnapshot] = field(default_factory=dict)
    last_round_index: int | None = None
    remaining_budget_s: float = 0.0
    now_s: float = 0.0
    scouts_this_round: int = 0

    def sync_round(self, round_index: int) -> None:
        if self.last_round_index != round_index:
            self.last_round_index = round_index
            self.remaining_budget_s = float(self.config.planning_budget_s)
            self.now_s = float(round_index) * float(self.config.round_duration_s)
            self.scouts_this_round = 0


class ScoutBoundarySession:
    """Seat-isolated partial-observability + planning-clock controller around a TftEnv."""

    def __init__(
        self,
        factory_a: ScoutPolicyFactory,
        factory_b: ScoutPolicyFactory,
        *,
        groups: Mapping[str, str],
        policy_seed: int,
        config_a: ScoutBudgetConfig | None = None,
        config_b: ScoutBudgetConfig | None = None,
    ) -> None:
        self._groups = dict(groups)
        self._factory_by_group = {"A": factory_a, "B": factory_b}
        self._config_by_group = {
            "A": config_a if config_a is not None else ScoutBudgetConfig(),
            "B": config_b if config_b is not None else ScoutBudgetConfig(),
        }
        self._policy_seed = int(policy_seed)
        self._instances: dict[int, ScoutPolicy] = {}
        self._runtimes: dict[str, _SeatRuntime] = {}

    def _runtime(self, seat: str) -> _SeatRuntime:
        if seat not in self._runtimes:
            group = self._groups[seat]
            policy = self._factory_by_group[group]()
            if not callable(policy) or id(policy) in self._instances:
                raise ValueError("A policy factory must return a fresh callable per seat")
            self._instances[id(policy)] = policy
            config = self._config_by_group[group]
            self._runtimes[seat] = _SeatRuntime(
                seat=seat,
                group=group,
                config=config,
                policy=policy,
                memory={},
                rng=Random(f"{self._policy_seed}/{seat}"),
                stats=SeatScoutStats(seat=seat, group=group),
            )
        return self._runtimes[seat]

    @property
    def seat_stats(self) -> dict[str, SeatScoutStats]:
        return {seat: rt.stats for seat, rt in self._runtimes.items()}

    def build_observation(self, state: Any, seat: str) -> tuple[ScoutObservation, int]:
        rt = self._runtime(seat)
        rt.sync_round(int(state.round_index))
        self_obs = observe(state, seat)
        raw_cands = candidates(self_obs)
        legal_engine, blocked_non_pass = _filter_engine_actions(
            raw_cands, rt.remaining_budget_s, rt.config
        )
        public_lobby = _extract_public_lobby(state, seat)
        legal_scouts = _legal_scout_targets(
            self_obs,
            public_lobby,
            rt.remaining_budget_s,
            rt.config,
            scouts_this_round=rt.scouts_this_round,
        )
        scouted_boards = tuple(rt.snapshots[k] for k in sorted(rt.snapshots))
        obs = ScoutObservation(
            simulator_set=rt.config.simulator_set,
            seat=seat,
            round_index=int(state.round_index),
            now_s=rt.now_s,
            planning_budget_s=rt.config.planning_budget_s,
            remaining_budget_s=rt.remaining_budget_s,
            scouting_enabled=rt.config.allow_scouting,
            self_obs=self_obs,
            public_lobby=public_lobby,
            scouted_boards=scouted_boards,
            legal_engine_actions=legal_engine,
            legal_scout_targets=legal_scouts,
            max_staleness_s=rt.config.max_staleness_s,
        )
        return obs, blocked_non_pass

    def decide_engine_action(self, state: Any, seat: str, mask: Any) -> int:
        """Resolve zero or more ScoutRequests within this step, then return one engine action."""
        rt = self._runtime(seat)
        scouts_this_step = 0
        while True:
            obs, blocked_non_pass = self.build_observation(state, seat)
            choice = rt.policy(obs, rt.memory, rt.rng)

            if isinstance(choice, ScoutRequest):
                if not rt.config.allow_scouting:
                    raise ValueError(f"Seat {seat} attempted to scout while scouting is disabled")
                if choice.target_seat not in obs.legal_scout_targets:
                    raise ValueError(
                        f"Seat {seat} requested illegal scout target {choice.target_seat!r}; "
                        f"legal={obs.legal_scout_targets!r}"
                    )
                if scouts_this_step >= rt.config.max_scouts_per_step:
                    raise ValueError(
                        f"Seat {seat} exceeded max_scouts_per_step={rt.config.max_scouts_per_step}"
                    )
                # Travel to target board -> capture (or conceal in Branch B) -> return to own board.
                inspect_t = rt.now_s + rt.config.scout_go_cost_s
                if rt.config.conceal_scout_snapshots:
                    rt.stats.concealed_scouts_performed += 1
                else:
                    rt.snapshots[choice.target_seat] = _capture_opponent_snapshot(
                        state, choice.target_seat, now_s=inspect_t
                    )
                trip_cost = rt.config.scout_round_trip_cost_s
                rt.now_s += trip_cost
                rt.remaining_budget_s = max(0.0, rt.remaining_budget_s - trip_cost)
                rt.stats.scouts_performed += 1
                rt.stats.scout_targets_visited.append(choice.target_seat)
                rt.stats.scout_time_spent_s += trip_cost
                rt.scouts_this_round += 1
                scouts_this_step += 1
                continue

            if type(choice) is not int or choice not in obs.legal_engine_actions:
                raise ValueError(
                    f"Seat {seat} returned action {choice!r} outside legal_engine_actions "
                    f"{obs.legal_engine_actions!r}"
                )

            if blocked_non_pass > 0:
                if choice == PASS_ACTION and len(obs.legal_engine_actions) == 1:
                    rt.stats.budget_blocked_steps += 1
                    rt.stats.budget_blocked_candidates += blocked_non_pass
                elif len(obs.legal_engine_actions) > 1:
                    rt.stats.partial_budget_blocked_steps += 1
                    rt.stats.partial_budget_blocked_candidates += blocked_non_pass

            if not mask[choice]:
                rt.stats.rejected_actions.append((obs.round_index, choice))
                if not mask[PASS_ACTION]:
                    raise ValueError(f"Seat {seat} rejected forced choice {choice}")
                return PASS_ACTION

            cost = rt.config.cost_for_engine_action(choice)
            if choice != PASS_ACTION:
                rt.now_s += cost
                rt.remaining_budget_s = max(0.0, rt.remaining_budget_s - cost)
                rt.stats.engine_actions_taken += 1
                rt.stats.action_time_spent_s += cost
            return choice


def play_scout_lobby(
    env: Any,
    seed: int,
    factory_a: ScoutPolicyFactory,
    factory_b: ScoutPolicyFactory,
    *,
    policy_seed: int,
    config_a: ScoutBudgetConfig | None = None,
    config_b: ScoutBudgetConfig | None = None,
    groups: Mapping[str, str] | None = None,
    max_steps: int = MAX_STEPS,
    step_observer: Callable[[int, int], None] | None = None,
    action_observer: Callable[[int, Mapping[str, int]], None] | None = None,
) -> ScoutLobbyResult:
    """Run one 8-seat lobby enforcing partial observability and per-seat planning budgets.

    Works with ``tft_goat.env.tft_env.TftEnv`` (Set 17) as well as deterministic test
    doubles implementing the same ``reset``/``step``/``agents``/``_state`` protocol.
    """
    seat_map = dict(groups) if groups is not None else seat_groups(seed)
    cfg_a = config_a if config_a is not None else ScoutBudgetConfig()
    cfg_b = config_b if config_b is not None else ScoutBudgetConfig()
    session = ScoutBoundarySession(
        factory_a,
        factory_b,
        groups=seat_map,
        policy_seed=policy_seed,
        config_a=cfg_a,
        config_b=cfg_b,
    )

    _, infos = env.reset(seed=seed)
    result = ScoutLobbyResult(seed=seed, simulator_set=cfg_a.simulator_set)
    step = 0
    while env.agents and step < max_steps:
        if step_observer is not None:
            # Two scalar coordinates for failures before a full action map exists.
            step_observer(env._state.round_index, step)
        actions: dict[str, int] = {}
        for seat in list(env.agents):
            mask = infos[seat]["action_mask"]
            actions[seat] = session.decide_engine_action(env._state, seat, mask)
        if action_observer is not None:
            # The evaluator sees final choices only. No mutable state crosses this API.
            action_observer(step, MappingProxyType(dict(actions)))
        _, _, _, _, infos = env.step(actions)
        step += 1

    result.steps = step
    result.completed = not env.agents
    result.seat_stats = session.seat_stats
    for seat, group in seat_map.items():
        if seat in env._state.players:
            pl = int(env._state.players[seat].placement)
            (result.placements_a if group == "A" else result.placements_b).append(pl)
    return result


def stateless_scout_factory(policy: ScoutPolicy) -> ScoutPolicyFactory:
    """Wrap a stateless callback into a fresh-callable factory per seat."""
    return lambda: partial(policy)
