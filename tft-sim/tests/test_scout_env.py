"""Phase A precondition tests for partial-observability scouting in tft-sim.

Tests the exact three preconditions agreed for Work Item 3 Step 2 (Phase A):
  1. Before scouting, the exact observation object delivered to the measured policy
     contains zero opponent champion identities and zero references to ``env`` /
     ``env._state`` (verified by both invariance under opponent mutation and
     recursive object-graph inspection).
  2. After scouting one opponent, the policy sees ONLY that chosen opponent's
     frozen snapshot (not unscouted opponents and not un-scouted future mutations).
  3. Exhausting the per-seat planning time budget on scouting genuinely blocks
     subsequent planning actions in a paired comparison against scouting disabled,
     without prematurely sending PASS to the engine when budget remains.
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError, dataclass, field
from pathlib import Path
import sys
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tft_sim.scout_env import (  # noqa: E402
    PASS_ACTION,
    PublicLobbyPlayer,
    ScoutBudgetConfig,
    ScoutLobbyResult,
    ScoutObservation,
    ScoutRequest,
    ScoutedBoardSnapshot,
    play_scout_lobby,
    stateless_scout_factory,
)


@dataclass
class _FakeUnit:
    champion_api: str
    star: int = 1
    items: int = 0
    item_apis: list[str] = field(default_factory=list)


@dataclass
class _FakeChamp:
    cost: int
    traits: tuple[str, ...] = ()


@dataclass
class _FakePlayer:
    gold: int = 10
    level: int = 4
    xp: int = 0
    hp: int = 100
    streak: int = 0
    passed: bool = False
    shop: list[str | None] = field(default_factory=lambda: [None, None, None, None, None])
    bench: list[_FakeUnit] = field(default_factory=list)
    board: list[_FakeUnit] = field(default_factory=list)
    components: list[str] = field(default_factory=list)
    augment_offer: list[str] = field(default_factory=list)
    chosen_augments: list[str] = field(default_factory=list)
    god_offer: list[str] = field(default_factory=list)
    held_items: list[str] = field(default_factory=list)
    placement: int = 0


class _FakeTftEnv:
    """Minimal deterministic TftEnv protocol test double for Phase A unit verification."""

    def __init__(
        self,
        players_builder,
        champions: dict[str, _FakeChamp],
        *,
        max_rounds: int = 1,
        mutate_on_step=None,
    ) -> None:
        self._players_builder = players_builder
        self._champions = champions
        self._max_rounds = max_rounds
        self._mutate_on_step = mutate_on_step
        self.agents: list[str] = []
        self._state: Any = None
        self._step_count = 0
        self.action_log: list[dict[str, int]] = []

    def reset(self, seed: int = 0):
        players = self._players_builder(seed)
        self._state = type(
            "_State",
            (),
            {
                "round_index": 0,
                "players": players,
                "set_content": type("_Content", (), {"champions": self._champions})(),
            },
        )()
        self.agents = [seat for seat, p in players.items() if p.hp > 0]
        self._step_count = 0
        self.action_log = []
        return self._obs_and_infos()

    def _mask_for(self, seat: str) -> list[bool]:
        p = self._state.players[seat]
        mask = [False] * 43
        mask[PASS_ACTION] = True
        if p.passed:
            return mask
        if p.gold >= 2:
            mask[1] = True  # REROLL
        if p.gold >= 4 and p.level < 10:
            mask[2] = True  # BUY_XP
        for idx, api in enumerate(p.shop[:5]):
            if api is not None and api in self._champions:
                if p.gold >= self._champions[api].cost and len(p.bench) < 9:
                    mask[3 + idx] = True
        return mask

    def _obs_and_infos(self):
        obs = {seat: {} for seat in self.agents}
        infos = {seat: {"action_mask": self._mask_for(seat)} for seat in self.agents}
        return obs, infos

    def step(self, actions: dict[str, int]):
        self.action_log.append(dict(actions))
        self._step_count += 1
        for seat, act in actions.items():
            p = self._state.players[seat]
            if act == PASS_ACTION:
                p.passed = True
            elif 3 <= act <= 7:
                slot = act - 3
                api = p.shop[slot]
                assert api is not None
                cost = self._champions[api].cost
                assert p.gold >= cost
                p.gold -= cost
                p.shop[slot] = None
                p.bench.append(_FakeUnit(champion_api=api, star=1))
            elif act == 1:
                assert p.gold >= 2
                p.gold -= 2
            elif act == 2:
                assert p.gold >= 4
                p.gold -= 4
                p.xp += 4

        if self._mutate_on_step is not None:
            self._mutate_on_step(self._state, self._step_count)

        if all(self._state.players[s].passed for s in self.agents):
            self._state.round_index += 1
            if self._state.round_index >= self._max_rounds:
                for idx, seat in enumerate(sorted(self._state.players), start=1):
                    self._state.players[seat].placement = idx
                self.agents = []
            else:
                for seat in self.agents:
                    self._state.players[seat].passed = False

        obs, infos = self._obs_and_infos()
        rewards = {seat: 0.0 for seat in self.agents}
        terms = {seat: False for seat in self.agents}
        truncs = {seat: False for seat in self.agents}
        return obs, rewards, terms, truncs, infos


def _collect_object_graph_strings_and_types(root: Any) -> tuple[set[str], set[int]]:
    """Recursively walk everything reachable from the observation passed to a policy."""
    seen_ids: set[int] = set()
    strings: set[str] = set()

    def walk(obj: Any) -> None:
        oid = id(obj)
        if oid in seen_ids:
            return
        seen_ids.add(oid)
        if isinstance(obj, str):
            strings.add(obj)
            return
        if isinstance(obj, (int, float, bool, type(None))):
            return
        if isinstance(obj, dict):
            for k, v in obj.items():
                walk(k)
                walk(v)
            return
        if isinstance(obj, (list, tuple, set, frozenset)):
            for item in obj:
                walk(item)
            return
        # Dataclass with slots or standard object
        slots = getattr(type(obj), "__slots__", ())
        if isinstance(slots, str):
            slots = (slots,)
        for attr in slots:
            if hasattr(obj, attr):
                walk(getattr(obj, attr))
        if hasattr(obj, "__dict__"):
            walk(obj.__dict__)

    walk(root)
    return strings, seen_ids


def _base_champions() -> dict[str, _FakeChamp]:
    return {
        "SelfUnit": _FakeChamp(cost=1, traits=("OriginSelf",)),
        "ShopUnitA": _FakeChamp(cost=1, traits=("TraitA",)),
        "ShopUnitB": _FakeChamp(cost=1, traits=("TraitB",)),
        "ShopUnitC": _FakeChamp(cost=1, traits=("TraitC",)),
        "SecretOpp1Carry": _FakeChamp(cost=4, traits=("SecretTrait1",)),
        "SecretOpp1Bench": _FakeChamp(cost=3, traits=("SecretTrait1",)),
        "SecretOpp1Later": _FakeChamp(cost=5, traits=("SecretTraitLater",)),
        "SecretOpp2Carry": _FakeChamp(cost=4, traits=("SecretTrait2",)),
    }


def _three_seat_players(opp1_carry: str = "SecretOpp1Carry"):
    def build(_seed: int) -> dict[str, _FakePlayer]:
        return {
            "player_0": _FakePlayer(
                gold=10,
                level=4,
                hp=90,
                shop=["ShopUnitA", "ShopUnitB", "ShopUnitC", None, None],
                board=[_FakeUnit("SelfUnit", star=1)],
            ),
            "player_1": _FakePlayer(
                gold=20,
                level=5,
                hp=80,
                board=[_FakeUnit(opp1_carry, star=2, items=1, item_apis=["B.F. Sword"])],
                bench=[_FakeUnit("SecretOpp1Bench", star=1)],
            ),
            "player_2": _FakePlayer(
                gold=30,
                level=6,
                hp=70,
                board=[_FakeUnit("SecretOpp2Carry", star=2)],
            ),
        }

    return build


def test_precondition_1_no_opponent_identity_or_env_leak_before_scouting():
    """Precondition 1 (Claude & Codex): exact object delivered to policy leaks nothing."""
    observed_a: list[ScoutObservation] = []
    observed_b: list[ScoutObservation] = []

    def make_recorder(sink: list[ScoutObservation]):
        def policy(obs: ScoutObservation, memory: dict[str, Any], rng) -> int:
            sink.append(obs)
            return PASS_ACTION

        return stateless_scout_factory(policy)

    groups = {"player_0": "A", "player_1": "B", "player_2": "B"}
    env1 = _FakeTftEnv(_three_seat_players("SecretOpp1Carry"), _base_champions())
    play_scout_lobby(
        env1,
        seed=7,
        factory_a=make_recorder(observed_a),
        factory_b=stateless_scout_factory(lambda obs, mem, rng: PASS_ACTION),
        policy_seed=101,
        groups=groups,
    )

    # Mutate opponent 1's hidden champion identity completely (same board count = 1, same HP/level).
    env2 = _FakeTftEnv(_three_seat_players("SecretOpp1Later"), _base_champions())
    play_scout_lobby(
        env2,
        seed=7,
        factory_a=make_recorder(observed_b),
        factory_b=stateless_scout_factory(lambda obs, mem, rng: PASS_ACTION),
        policy_seed=101,
        groups=groups,
    )

    assert len(observed_a) == 1 and len(observed_b) == 1
    obs1, obs2 = observed_a[0], observed_b[0]

    # Exact observation invariance under hidden opponent identity mutation.
    assert obs1 == obs2
    assert obs1.simulator_set == "TFTSet17"
    assert obs1.scouted_boards == ()

    # Recursive walk of the exact object delivered to the policy callback:
    # zero env/_state references and zero opponent champion/trait strings.
    strings, obj_ids = _collect_object_graph_strings_and_types(obs1)
    assert id(env1) not in obj_ids
    assert id(env1._state) not in obj_ids
    for secret in ("SecretOpp1Carry", "SecretOpp1Bench", "SecretOpp2Carry", "SecretTrait1", "SecretTrait2"):
        assert secret not in strings

    # Public lobby fields ARE present (HP, level, board_unit_count) without identities.
    by_seat = {p.seat: p for p in obs1.public_lobby}
    assert by_seat["player_1"] == PublicLobbyPlayer(
        seat="player_1", hp=80, level=5, board_unit_count=1, eliminated=False, is_self=False
    )
    assert by_seat["player_2"] == PublicLobbyPlayer(
        seat="player_2", hp=70, level=6, board_unit_count=1, eliminated=False, is_self=False
    )

    # Immutability check.
    with pytest.raises(FrozenInstanceError):
        obs1.remaining_budget_s = 999.0  # type: ignore[misc]


def test_precondition_2_scouting_reveals_only_chosen_opponent_frozen_snapshot():
    """Precondition 2: scouting player_1 exposes ONLY player_1 at that timestamp, not player_2 or later edits."""
    seen: list[ScoutObservation] = []

    def mutate_after_first_engine_step(state: Any, step_count: int) -> None:
        if step_count == 1:
            # Opponent 1 pivots to SecretOpp1Later without player_0 re-scouting.
            state.players["player_1"].board = [_FakeUnit("SecretOpp1Later", star=2)]

    def policy_p0(obs: ScoutObservation, memory: dict[str, Any], rng) -> int | ScoutRequest:
        seen.append(obs)
        call_idx = memory.get("calls", 0)
        memory["calls"] = call_idx + 1
        if call_idx == 0:
            # First call: no snapshots yet -> scout player_1 only.
            assert obs.scouted_boards == ()
            assert obs.legal_scout_targets == ("player_1", "player_2")
            return ScoutRequest("player_1")
        if call_idx == 1:
            # Immediately after scouting player_1 (same engine step, NOT passed yet!):
            # buy slot 1 so the engine steps and triggers opponent_1's board mutation.
            return 3
        # Next step (without re-scouting): snapshot must still be frozen at SecretOpp1Carry.
        return PASS_ACTION

    groups = {"player_0": "A", "player_1": "B", "player_2": "B"}
    env = _FakeTftEnv(
        _three_seat_players("SecretOpp1Carry"),
        _base_champions(),
        mutate_on_step=mutate_after_first_engine_step,
    )
    cfg = ScoutBudgetConfig(
        planning_budget_s=10.0,
        engine_action_cost_s=1.0,
        scout_go_cost_s=1.25,
        scout_return_cost_s=0.75,
    )
    res = play_scout_lobby(
        env,
        seed=11,
        factory_a=stateless_scout_factory(policy_p0),
        factory_b=stateless_scout_factory(lambda obs, mem, rng: PASS_ACTION),
        policy_seed=202,
        config_a=cfg,
        config_b=cfg,
        groups=groups,
    )

    assert res.completed is True
    assert len(seen) == 3

    # Call 1 (after scouting player_1): ONLY player_1 is revealed; player_2 stays hidden.
    after_scout = seen[1]
    assert after_scout.remaining_budget_s == pytest.approx(8.0)
    assert after_scout.now_s == pytest.approx(2.0)
    assert [snap.seat for snap in after_scout.scouted_boards] == ["player_1"]
    snap = after_scout.scouted_boards[0]
    assert isinstance(snap, ScoutedBoardSnapshot)
    assert snap.scouted_at_s == pytest.approx(1.25)  # captured after go_cost_s, before return_cost_s
    assert [u.champion_api for u in snap.board] == ["SecretOpp1Carry"]
    assert [u.champion_api for u in snap.bench] == ["SecretOpp1Bench"]
    assert snap.traits == ("SecretTrait1",)

    strings_after_scout, _ = _collect_object_graph_strings_and_types(after_scout)
    assert "SecretOpp1Carry" in strings_after_scout
    assert "SecretOpp2Carry" not in strings_after_scout
    assert "SecretTrait2" not in strings_after_scout

    # OpponentTracker built from ScoutObservation reflects ONLY player_1.
    tracker = after_scout.to_opponent_tracker()
    contested_1 = tracker.get_contested_counts("SecretOpp1Carry", now_s=after_scout.now_s)
    contested_2 = tracker.get_contested_counts("SecretOpp2Carry", now_s=after_scout.now_s)
    assert contested_1["known_copies"] == 3  # 2-star = 3 copies
    assert contested_2["known_copies"] == 0
    assert "player_2" in contested_2["stale_players"]

    # Call 2 (after engine step mutated player_1 to SecretOpp1Later): frozen snapshot does NOT leak live change.
    later_obs = seen[2]
    assert later_obs.remaining_budget_s == pytest.approx(7.0)  # 8.0 - 1.0 for buy_1
    assert [u.champion_api for u in later_obs.scouted_boards[0].board] == ["SecretOpp1Carry"]
    assert later_obs.staleness_s("player_1") == pytest.approx(3.0 - 1.25)
    strings_later, _ = _collect_object_graph_strings_and_types(later_obs)
    assert "SecretOpp1Later" not in strings_later

    # Engine did NOT receive PASS when player_0 scouted: first engine action was buy_1 (3).
    assert env.action_log[0]["player_0"] == 3
    assert res.seat_stats["player_0"].scouts_performed == 1
    assert res.seat_stats["player_0"].scout_targets_visited == ["player_1"]


def test_precondition_3_exhausting_budget_on_scouting_genuinely_misses_actions():
    """Precondition 3: paired runs with identical seed/shop/budget; scouting costs real buy actions."""

    def greedy_buyer(*, scout_first: bool):
        def policy(obs: ScoutObservation, memory: dict[str, Any], rng) -> int | ScoutRequest:
            if scout_first and not memory.get("scouted") and obs.legal_scout_targets:
                memory["scouted"] = True
                return ScoutRequest(obs.legal_scout_targets[0])
            for buy_act in (3, 4, 5):
                if buy_act in obs.legal_engine_actions:
                    return buy_act
            return PASS_ACTION

        return stateless_scout_factory(policy)

    groups = {"player_0": "A", "player_1": "B", "player_2": "B"}
    # Budget = 4.0s; each buy = 1.0s; 1 scout round-trip = 1.0s go + 1.0s return = 2.0s.
    # Without scouting, 3 buys spend 3.0s (leaving 1.0s) and the policy passes voluntarily.
    # With 1 scout (2.0s), only 2.0s remain -> completes 2 buys and misses the 3rd buy.
    cfg_no_scout = ScoutBudgetConfig(
        planning_budget_s=4.0,
        engine_action_cost_s=1.0,
        scout_go_cost_s=1.0,
        scout_return_cost_s=1.0,
        allow_scouting=False,
    )
    cfg_with_scout = ScoutBudgetConfig(
        planning_budget_s=4.0,
        engine_action_cost_s=1.0,
        scout_go_cost_s=1.0,
        scout_return_cost_s=1.0,
        allow_scouting=True,
    )

    env_no_scout = _FakeTftEnv(_three_seat_players(), _base_champions())
    res_no_scout = play_scout_lobby(
        env_no_scout,
        seed=42,
        factory_a=greedy_buyer(scout_first=False),
        factory_b=stateless_scout_factory(lambda obs, mem, rng: PASS_ACTION),
        policy_seed=303,
        config_a=cfg_no_scout,
        config_b=cfg_no_scout,
        groups=groups,
    )

    env_with_scout = _FakeTftEnv(_three_seat_players(), _base_champions())
    res_with_scout = play_scout_lobby(
        env_with_scout,
        seed=42,
        factory_a=greedy_buyer(scout_first=True),
        factory_b=stateless_scout_factory(lambda obs, mem, rng: PASS_ACTION),
        policy_seed=303,
        config_a=cfg_with_scout,
        config_b=cfg_with_scout,
        groups=groups,
    )

    # Without scouting: completes all 3 shop buys (bench grows by 3, gold drops 10 -> 7) and passes with 1.0s left.
    assert len(env_no_scout._state.players["player_0"].bench) == 3
    assert env_no_scout._state.players["player_0"].gold == 7
    assert env_no_scout._state.players["player_0"].shop[:3] == [None, None, None]
    assert res_no_scout.seat_stats["player_0"].scouts_performed == 0
    assert res_no_scout.seat_stats["player_0"].budget_blocked_steps == 0
    assert res_no_scout.seat_stats["player_0"].budget_blocked_candidates == 0

    # With 1 scout (2.0s): only 2.0s remain -> completes ONLY 2 buys, then budget hits 0.0s
    # and forces PASS, genuinely missing the 3rd buy (ShopUnitC stays unbought).
    assert len(env_with_scout._state.players["player_0"].bench) == 2
    assert env_with_scout._state.players["player_0"].gold == 8
    assert env_with_scout._state.players["player_0"].shop[2] == "ShopUnitC"
    stats = res_with_scout.seat_stats["player_0"]
    assert stats.scouts_performed == 1
    assert stats.scout_time_spent_s == pytest.approx(2.0)
    assert stats.engine_actions_taken == 2
    assert stats.budget_blocked_steps == 1
    assert stats.budget_blocked_candidates >= 1

    # Higher scout cost (3.0s round-trip) reduces completed buys even further to 1/3 (missing 2 buys).
    cfg_expensive_scout = ScoutBudgetConfig(
        planning_budget_s=4.0,
        engine_action_cost_s=1.0,
        scout_go_cost_s=1.5,
        scout_return_cost_s=1.5,
        allow_scouting=True,
    )
    env_expensive = _FakeTftEnv(_three_seat_players(), _base_champions())
    res_expensive = play_scout_lobby(
        env_expensive,
        seed=42,
        factory_a=greedy_buyer(scout_first=True),
        factory_b=stateless_scout_factory(lambda obs, mem, rng: PASS_ACTION),
        policy_seed=303,
        config_a=cfg_expensive_scout,
        config_b=cfg_expensive_scout,
        groups=groups,
    )
    assert len(env_expensive._state.players["player_0"].bench) == 1
    assert env_expensive._state.players["player_0"].shop[1:3] == ["ShopUnitB", "ShopUnitC"]
    assert res_expensive.seat_stats["player_0"].budget_blocked_steps == 1


def test_illegal_scout_requests_fail_closed():
    """Scouting when disabled, targeting self, targeting eliminated, or over-budget raises ValueError."""
    groups = {"player_0": "A", "player_1": "B", "player_2": "B"}

    # 1. Scouting disabled.
    env = _FakeTftEnv(_three_seat_players(), _base_champions())
    with pytest.raises(ValueError, match="scouting is disabled"):
        play_scout_lobby(
            env,
            seed=1,
            factory_a=stateless_scout_factory(lambda obs, mem, rng: ScoutRequest("player_1")),
            factory_b=stateless_scout_factory(lambda obs, mem, rng: PASS_ACTION),
            policy_seed=1,
            config_a=ScoutBudgetConfig(allow_scouting=False),
            groups=groups,
        )

    # 2. Targeting self.
    env = _FakeTftEnv(_three_seat_players(), _base_champions())
    with pytest.raises(ValueError, match="illegal scout target"):
        play_scout_lobby(
            env,
            seed=1,
            factory_a=stateless_scout_factory(lambda obs, mem, rng: ScoutRequest("player_0")),
            factory_b=stateless_scout_factory(lambda obs, mem, rng: PASS_ACTION),
            policy_seed=1,
            groups=groups,
        )

    # 3. Insufficient remaining budget for scout round-trip.
    env = _FakeTftEnv(_three_seat_players(), _base_champions())
    with pytest.raises(ValueError, match="illegal scout target"):
        play_scout_lobby(
            env,
            seed=1,
            factory_a=stateless_scout_factory(lambda obs, mem, rng: ScoutRequest("player_1")),
            factory_b=stateless_scout_factory(lambda obs, mem, rng: PASS_ACTION),
            policy_seed=1,
            config_a=ScoutBudgetConfig(planning_budget_s=1.5, scout_go_cost_s=1.0, scout_return_cost_s=1.0),
            groups=groups,
        )


def test_budget_resets_across_rounds_and_tracks_cross_round_staleness():
    """Each new planning round refills planning_budget_s while keeping prior snapshots stale."""
    round_observations: list[tuple[int, float, float, float | None]] = []

    def policy_p0(obs: ScoutObservation, memory: dict[str, Any], rng) -> int | ScoutRequest:
        round_observations.append(
            (obs.round_index, obs.now_s, obs.remaining_budget_s, obs.staleness_s("player_1"))
        )
        if obs.round_index == 0 and not memory.get("scouted_r0"):
            memory["scouted_r0"] = True
            return ScoutRequest("player_1")
        return PASS_ACTION

    groups = {"player_0": "A", "player_1": "B", "player_2": "B"}
    env = _FakeTftEnv(_three_seat_players(), _base_champions(), max_rounds=2)
    cfg = ScoutBudgetConfig(
        planning_budget_s=10.0,
        scout_go_cost_s=1.0,
        scout_return_cost_s=1.0,
        round_duration_s=45.0,
    )
    res = play_scout_lobby(
        env,
        seed=5,
        factory_a=stateless_scout_factory(policy_p0),
        factory_b=stateless_scout_factory(lambda obs, mem, rng: PASS_ACTION),
        policy_seed=5,
        config_a=cfg,
        config_b=cfg,
        groups=groups,
    )
    assert res.completed is True
    # Round 0 before scout -> Round 0 after scout (budget 8.0) -> Round 1 refilled (budget 10.0, now_s 45.0, staleness 44.0).
    assert round_observations == [
        (0, 0.0, 10.0, None),
        (0, 2.0, 8.0, 1.0),
        (1, 45.0, 10.0, 44.0),
    ]


def test_seat_scouting_snapshots_and_callables_are_isolated_across_seats():
    """Scouting performed by seat A never leaks to seat B, and shared callables are rejected."""
    seen_by_seat: dict[str, list[ScoutObservation]] = {"player_0": [], "player_1": [], "player_2": []}

    def policy_a(obs: ScoutObservation, memory: dict[str, Any], rng) -> int | ScoutRequest:
        seen_by_seat[obs.seat].append(obs)
        if not memory.get("did_scout") and "player_2" in obs.legal_scout_targets:
            memory["did_scout"] = True
            return ScoutRequest("player_2")
        return PASS_ACTION

    def policy_b(obs: ScoutObservation, memory: dict[str, Any], rng) -> int:
        seen_by_seat[obs.seat].append(obs)
        return PASS_ACTION

    groups = {"player_0": "A", "player_1": "B", "player_2": "B"}
    env = _FakeTftEnv(_three_seat_players(), _base_champions())
    play_scout_lobby(
        env,
        seed=9,
        factory_a=stateless_scout_factory(policy_a),
        factory_b=stateless_scout_factory(policy_b),
        policy_seed=99,
        groups=groups,
    )
    assert [s.seat for s in seen_by_seat["player_0"][-1].scouted_boards] == ["player_2"]
    assert seen_by_seat["player_1"][-1].scouted_boards == ()
    assert seen_by_seat["player_2"][-1].scouted_boards == ()

    shared = lambda obs, mem, rng: PASS_ACTION
    env2 = _FakeTftEnv(_three_seat_players(), _base_champions())
    with pytest.raises(ValueError, match="fresh callable"):
        play_scout_lobby(
            env2,
            seed=9,
            factory_a=lambda: shared,
            factory_b=lambda: shared,
            policy_seed=99,
            groups=groups,
        )


def test_config_max_staleness_s_propagates_to_tracker_for_10s_old_snapshot():
    """A 10s-old snapshot is expired at max_staleness_s=5.0 and fresh at max_staleness_s=20.0."""
    from tft_sim.opponent_tracker import OpponentTracker

    def run_with_threshold(max_staleness_s: float) -> tuple[ScoutObservation, dict[str, Any], dict[str, Any]]:
        captured: list[ScoutObservation] = []

        def policy(obs: ScoutObservation, memory: dict[str, Any], rng) -> int | ScoutRequest:
            if obs.round_index == 0 and not memory.get("scouted"):
                memory["scouted"] = True
                return ScoutRequest("player_1")
            if obs.round_index == 1:
                captured.append(obs)
            return PASS_ACTION

        groups = {"player_0": "A", "player_1": "B", "player_2": "B"}
        env = _FakeTftEnv(_three_seat_players("SecretOpp1Carry"), _base_champions(), max_rounds=2)
        # Round 0 scout_go_cost_s=1.0 -> snapshot at t=1.0s; round_duration_s=11.0 -> round 1 starts at t=11.0s (age=10.0s).
        cfg = ScoutBudgetConfig(
            planning_budget_s=10.0,
            scout_go_cost_s=1.0,
            scout_return_cost_s=1.0,
            round_duration_s=11.0,
            max_staleness_s=max_staleness_s,
        )
        play_scout_lobby(
            env,
            seed=17,
            factory_a=stateless_scout_factory(policy),
            factory_b=stateless_scout_factory(lambda obs, mem, rng: PASS_ACTION),
            policy_seed=17,
            config_a=cfg,
            config_b=cfg,
            groups=groups,
        )
        assert len(captured) == 1
        obs = captured[0]
        assert obs.staleness_s("player_1") == pytest.approx(10.0)
        assert obs.max_staleness_s == pytest.approx(max_staleness_s)
        tracker = obs.to_opponent_tracker()
        assert isinstance(tracker, OpponentTracker)
        # Call without explicit max_staleness_s: must honor ScoutBudgetConfig.max_staleness_s.
        contested = tracker.get_contested_counts(
            "SecretOpp1Carry", now_s=obs.now_s, self_player="player_0"
        )
        pressure = tracker.summarize_lobby_pressure(
            "player_0", ["SecretTrait1"], ["SecretOpp1Carry"], now_s=obs.now_s
        )
        return obs, contested, pressure

    _, contested_strict, pressure_strict = run_with_threshold(5.0)
    assert contested_strict["known_copies"] == 0
    assert "player_1" in contested_strict["stale_players"]
    assert pressure_strict["contested_risk"] == "low"
    assert pressure_strict["trait_overlap"] == []

    _, contested_lenient, pressure_lenient = run_with_threshold(20.0)
    assert contested_lenient["known_copies"] == 3  # 2-star SecretOpp1Carry
    assert "player_1" not in contested_lenient["stale_players"]
    assert "player_2" in contested_lenient["stale_players"]
    assert pressure_lenient["contested_risk"] == "medium"
    assert pressure_lenient["trait_overlap"] == [{"player": "player_1", "traits": ["secrettrait1"]}]


def test_extract_traits_fails_loudly_on_unknown_board_champion():
    """Scouting an opponent whose board contains an unregistered champion raises KeyError."""
    def bad_players(_seed: int) -> dict[str, _FakePlayer]:
        players = _three_seat_players()(0)
        players["player_1"].board = [_FakeUnit("UnregisteredChampion", star=1)]
        return players

    groups = {"player_0": "A", "player_1": "B", "player_2": "B"}
    env = _FakeTftEnv(bad_players, _base_champions())
    with pytest.raises(KeyError, match="UnregisteredChampion"):
        play_scout_lobby(
            env,
            seed=3,
            factory_a=stateless_scout_factory(lambda obs, mem, rng: ScoutRequest("player_1")),
            factory_b=stateless_scout_factory(lambda obs, mem, rng: PASS_ACTION),
            policy_seed=3,
            groups=groups,
        )


def test_partial_budget_blocking_and_rejected_actions_reported_by_group():
    """Per-action-type partial budget blocking and engine mask rejections are tracked per group."""
    groups = {"player_0": "A", "player_1": "B", "player_2": "B"}

    # 1. Partial budget blocking: budget=2.0s; BUY_XP costs 3.0s (blocked), BUY_SHOP costs 1.0s (legal).
    cfg = ScoutBudgetConfig(
        planning_budget_s=2.0,
        engine_action_cost_s=1.0,
        action_type_costs_s=(("BUY_XP", 3.0),),
        allow_scouting=False,
    )

    def buy_one_then_pass(obs: ScoutObservation, memory: dict[str, Any], rng) -> int:
        assert 2 not in obs.legal_engine_actions  # BUY_XP blocked by 3.0s cost
        if not memory.get("bought") and 3 in obs.legal_engine_actions:
            memory["bought"] = True
            return 3
        return PASS_ACTION

    env = _FakeTftEnv(_three_seat_players(), _base_champions())
    res = play_scout_lobby(
        env,
        seed=21,
        factory_a=stateless_scout_factory(buy_one_then_pass),
        factory_b=stateless_scout_factory(lambda obs, mem, rng: PASS_ACTION),
        policy_seed=21,
        config_a=cfg,
        config_b=cfg,
        groups=groups,
    )
    summary = res.group_summary()
    assert summary["A"]["engine_actions_taken"] == 1
    assert summary["A"]["partial_budget_blocked_steps"] >= 1
    assert summary["A"]["partial_budget_blocked_candidates"] >= 1
    assert summary["A"]["rejected_action_count"] == 0

    # 2. Mask rejection fallback to PASS is recorded and exposed in group_summary().
    class _RejectBuyEnv(_FakeTftEnv):
        def _mask_for(self, seat: str) -> list[bool]:
            mask = super()._mask_for(seat)
            if seat == "player_0":
                mask[3] = False  # Reject buy_1 even though public candidates allow it
            return mask

    env_rej = _RejectBuyEnv(_three_seat_players(), _base_champions())
    res_rej = play_scout_lobby(
        env_rej,
        seed=22,
        factory_a=stateless_scout_factory(lambda obs, mem, rng: 3 if 3 in obs.legal_engine_actions else PASS_ACTION),
        factory_b=stateless_scout_factory(lambda obs, mem, rng: PASS_ACTION),
        policy_seed=22,
        config_a=ScoutBudgetConfig(allow_scouting=False),
        config_b=ScoutBudgetConfig(allow_scouting=False),
        groups=groups,
    )
    rej_summary = res_rej.group_summary()
    assert rej_summary["A"]["rejected_action_count"] == 1
    assert rej_summary["A"]["rejected_actions_by_seat"] == {"player_0": [(0, 3)]}
    assert rej_summary["B"]["rejected_action_count"] == 0
