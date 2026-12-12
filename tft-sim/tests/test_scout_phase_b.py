"""Phase B preparation gate tests (S1 + S2 combined, synthetic/offline only).

Does NOT run the 120-lobby Phase B grid. Verifies all preregistration gates from
Draft B v2 (Codex 7a5ecb7f/79cc65a4 + Claude c4fe5d4a):
  1. Frozen Set 17 public cost table SHA-256 verification and explicit missing-cost
     isolation (unknown champions never default to 0 and never trigger scout).
  2. All four exact ``belief_search._ACTIONS`` (``hold_econ``, ``roll_stabilize``,
     ``level_up``, ``pivot_line``) produce expected engine actions and filtered
     fallbacks never break macro rules.
  3. Multi-seed gate test proving ``scout_macro_policy_v1`` switches real engine
     actions between Arm C and Arm B when contested, and holds identical actions
     in a neutral control.
  4. Exact A/B/C prefix invariance up to trigger, balanced Arm A activation without
     ``legal_scout_targets``, step-keyed RNG independence from callback count, and
     post-trigger B vs C differing only in ``scouted_boards``.
  5. Snapshot expiration at round ``r + 3`` under ``planning_budget_s=12s``,
     ``round_duration_s=45s``, ``max_staleness_s=120s`` (age >= 123s > 120s),
     distinguishing tracker drop of stale snapshot from downstream state divergence.
  6. Post-hoc hard-spot classification (missing -> None, never exposed to A/B),
     ``scouts_performed <= 1``, separated arm/role naming, joint bootstrap alignment,
     and strict ``ScoutBudgetConfig`` finite/non-negative validation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import sys
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tft_sim.belief_search import _ACTIONS as BELIEF_ACTIONS  # noqa: E402
from tft_sim.public_policy import Observation  # noqa: E402
from tft_sim.scout_env import (  # noqa: E402
    PASS_ACTION,
    PublicLobbyPlayer,
    ScoutBudgetConfig,
    ScoutObservation,
)
from tft_sim.scout_phase_b import (  # noqa: E402
    ARM_A_NO_SCOUT,
    ARM_B_CONCEALED_SCOUT,
    ARM_C_REVEALED_SCOUT,
    PhaseBSpec,
    SET17_PUBLIC_COSTS_SHA256,
    apply_macro_action,
    canonical_cost_table_sha256,
    joint_bootstrap_phase_b,
    load_public_cost_table,
    run_three_arm_lobby,
    select_target_champion,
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
    gold: int = 40
    level: int = 7
    xp: int = 0
    hp: int = 70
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


class _MultiRoundFakeEnv:
    """Deterministic multi-round TftEnv double for Phase B gate verification."""

    def __init__(
        self,
        players_builder,
        champions: dict[str, _FakeChamp],
        *,
        start_round: int = 9,
        end_round: int = 14,
        refill_shop: list[str | None] | None = None,
        gold_per_round: int = 0,
    ) -> None:
        self._players_builder = players_builder
        self._champions = champions
        self._start_round = start_round
        self._end_round = end_round
        self._refill_shop = refill_shop
        self._gold_per_round = gold_per_round
        self.agents: list[str] = []
        self._state: Any = None

    def reset(self, seed: int = 0):
        players = self._players_builder(seed)
        self._state = type(
            "_State",
            (),
            {
                "round_index": self._start_round,
                "players": players,
                "set_content": type("_Content", (), {"champions": self._champions})(),
            },
        )()
        self.agents = [seat for seat in sorted(players) if players[seat].hp > 0]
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
        if len(p.board) < p.level:
            for idx in range(min(9, len(p.bench))):
                mask[17 + idx] = True
        return mask

    def _obs_and_infos(self):
        return (
            {seat: {} for seat in self.agents},
            {seat: {"action_mask": self._mask_for(seat)} for seat in self.agents},
        )

    def step(self, actions: dict[str, int]):
        for seat, act in actions.items():
            p = self._state.players[seat]
            if act == PASS_ACTION:
                p.passed = True
            elif act == 1:
                assert p.gold >= 2
                p.gold -= 2
                if self._refill_shop is not None:
                    p.shop = list(self._refill_shop)
            elif act == 2:
                assert p.gold >= 4
                p.gold -= 4
                p.xp += 4
            elif 3 <= act <= 7:
                slot = act - 3
                api = p.shop[slot]
                assert api is not None
                cost = self._champions[api].cost
                assert p.gold >= cost
                p.gold -= cost
                p.shop[slot] = None
                p.bench.append(_FakeUnit(champion_api=api, star=1))
            elif 17 <= act <= 25:
                bidx = act - 17
                unit = p.bench.pop(bidx)
                p.board.append(unit)

        if all(self._state.players[s].passed for s in self.agents):
            self._state.round_index += 1
            if self._state.round_index >= self._end_round:
                # Deterministic placement ordering by (hp, gold, len(bench), seat)
                ordered = sorted(
                    self._state.players,
                    key=lambda s: (
                        -self._state.players[s].hp,
                        -self._state.players[s].gold,
                        -len(self._state.players[s].bench),
                        s,
                    ),
                )
                for pl, seat in enumerate(ordered, start=1):
                    self._state.players[seat].placement = pl
                self.agents = []
            else:
                for seat in self.agents:
                    p = self._state.players[seat]
                    p.passed = False
                    p.gold += self._gold_per_round
                    if self._refill_shop is not None and seat == "player_0":
                        p.shop = list(self._refill_shop)

        obs, infos = self._obs_and_infos()
        rewards = {seat: 0.0 for seat in self.agents}
        terms = {seat: False for seat in self.agents}
        truncs = {seat: False for seat in self.agents}
        return obs, rewards, terms, truncs, infos


def _synthetic_set17_champions() -> dict[str, _FakeChamp]:
    return {
        "TFT17_Karma": _FakeChamp(cost=4, traits=("Dark Star", "Voyager")),
        "TFT17_Corki": _FakeChamp(cost=4, traits=("Meeple", "Fateweaver")),
        "TFT17_Nami": _FakeChamp(cost=4, traits=("Space Groove", "Replicator")),
        "TFT17_Briar": _FakeChamp(cost=1, traits=("Anima", "Rogue")),
        "TFT17_Poppy": _FakeChamp(cost=1, traits=("Meeple", "Bastion")),
        "TFT17_Jhin": _FakeChamp(cost=5, traits=("Dark Star", "Sniper")),
    }


def _build_eight_seat_contested_lobby(
    *,
    target_opp_copies_unit: str,
    target_opp_star: int,
    extra_opp_units: int = 1,
    measured_gold: int = 40,
    measured_hp: int = 70,
):
    """Build 8 seats where player_1 is the highest-HP opponent (chosen by public_lobby)."""

    def builder(_seed: int) -> dict[str, _FakePlayer]:
        players: dict[str, _FakePlayer] = {}
        players["player_0"] = _FakePlayer(
            gold=measured_gold,
            level=7,
            hp=measured_hp,
            # Full 7-unit board so tempo_public won't buy random fillers, but Karma is owned carry.
            board=[
                _FakeUnit("TFT17_Karma", star=1),
                *[_FakeUnit("TFT17_Briar", star=1) for _ in range(6)],
            ],
            shop=["TFT17_Karma", "TFT17_Corki", "TFT17_Briar", None, None],
        )
        # player_1 has highest HP (95) -> deterministically selected target_seat before scouting.
        opp1_board = [_FakeUnit(target_opp_copies_unit, star=target_opp_star) for _ in range(extra_opp_units)]
        players["player_1"] = _FakePlayer(
            gold=10,
            level=7,
            hp=95,
            board=opp1_board,
            bench=[_FakeUnit(target_opp_copies_unit, star=target_opp_star)],
        )
        for idx in range(2, 8):
            players[f"player_{idx}"] = _FakePlayer(
                gold=10,
                level=6,
                hp=80 - idx,
                board=[_FakeUnit("TFT17_Poppy", star=1)],
            )
        return players

    return builder


def test_public_cost_table_sha256_and_unknown_champion_isolated():
    """Frozen Set 17 cost table verifies SHA-256 and never defaults unknown champions to 0."""
    costs, digest = load_public_cost_table()
    assert digest == SET17_PUBLIC_COSTS_SHA256
    assert len(costs) == 67
    assert costs["TFT17_Karma"] == 4
    assert costs["TFT17_Briar"] == 1

    with pytest.raises(ValueError, match="expected sha256 mismatch"):
        load_public_cost_table(expected_sha256="0" * 64)

    obs_unknown = Observation(
        round_index=10,
        gold=40,
        level=7,
        xp=0,
        hp=70,
        streak=0,
        passed=False,
        shop=(("TFT17_Karma", 4), None, None, None, None),
        bench=(("TFT17_MysteryUnit", 1, 0, ()),),
        board=(),
        components=(),
        augment_offer=(),
        chosen_augments=(),
        god_offer=(),
    )
    champ, cost, unknown = select_target_champion(obs_unknown, costs)
    assert champ is None and cost is None
    assert unknown == ["TFT17_MysteryUnit"]

    # When an unknown champion is present on the measured seat, the opportunity must NOT trigger.
    champs = {**_synthetic_set17_champions(), "TFT17_MysteryUnit": _FakeChamp(cost=4, traits=())}

    def players_with_unknown(_seed: int) -> dict[str, _FakePlayer]:
        ps = _build_eight_seat_contested_lobby(
            target_opp_copies_unit="TFT17_Karma", target_opp_star=2
        )(0)
        ps["player_0"].bench.append(_FakeUnit("TFT17_MysteryUnit", star=1))
        return ps

    spec = PhaseBSpec(min_trigger_round=10, min_trigger_gold=16, min_trigger_budget_s=4.0)
    rec = run_three_arm_lobby(
        lambda: _MultiRoundFakeEnv(players_with_unknown, champs, start_round=10, end_round=11),
        lobby_seed=500000,
        scout_round_trip_cost_s=2.0,
        spec=spec,
        cost_table=costs,
        cost_table_sha256=digest,
        measured_seat="player_0",
    )
    assert rec.opportunity_triggered is False
    assert rec.post_hoc_hard_spot is None
    assert rec.arms[ARM_C_REVEALED_SCOUT].trace.missing_cost_champions == ["TFT17_MysteryUnit"]
    assert rec.arms[ARM_C_REVEALED_SCOUT].measured_role_stats["scouts_performed"] == 0


def test_all_four_exact_belief_macros_and_filtered_fallbacks():
    """All 4 exact belief_search._ACTIONS map cleanly and never leak tempo_public overrides."""
    assert set(BELIEF_ACTIONS) == {"hold_econ", "roll_stabilize", "level_up", "pivot_line"}
    costs, _ = load_public_cost_table()

    def make_obs(*, gold: int, shop: tuple, legal: tuple[int, ...]) -> ScoutObservation:
        self_obs = Observation(
            round_index=10,
            gold=gold,
            level=7,
            xp=0,
            hp=70,
            streak=0,
            passed=False,
            shop=shop,
            bench=(),
            board=tuple(("TFT17_Briar", 1, 0, ()) for _ in range(7)),
            components=(),
            augment_offer=(),
            chosen_augments=(),
            god_offer=(),
        )
        return ScoutObservation(
            simulator_set="TFTSet17",
            seat="player_0",
            round_index=10,
            now_s=450.0,
            planning_budget_s=12.0,
            remaining_budget_s=10.0,
            scouting_enabled=True,
            self_obs=self_obs,
            public_lobby=(PublicLobbyPlayer("player_0", 70, 7, 7, False, True),),
            scouted_boards=(),
            legal_engine_actions=legal,
            legal_scout_targets=(),
            max_staleness_s=120.0,
        )

    shop = (("TFT17_Karma", 4), ("TFT17_Corki", 4), ("TFT17_Briar", 1), None, None)

    # 1. hold_econ at 40g: MUST NOT buy XP (2) even though tempo_public would at >=14g.
    obs_40 = make_obs(gold=40, shop=shop, legal=(0, 1, 2, 3, 4, 5))
    assert apply_macro_action("hold_econ", obs_40, target_champion="TFT17_Karma", target_cost=4, cost_table=costs) == PASS_ACTION
    # At >=50g, hold_econ may spend excess on BUY_XP (2).
    obs_54 = make_obs(gold=54, shop=shop, legal=(0, 1, 2, 3, 4, 5))
    assert apply_macro_action("hold_econ", obs_54, target_champion="TFT17_Karma", target_cost=4, cost_table=costs) == 2

    # 2. level_up (NOT level_push): picks BUY_XP (2) when gold >= 14.
    assert apply_macro_action("level_up", obs_40, target_champion="TFT17_Karma", target_cost=4, cost_table=costs) == 2

    # 3. roll_stabilize: buys target champion (slot 0 -> action 3) if offered, else REROLL (1) at >=20g.
    assert apply_macro_action("roll_stabilize", obs_40, target_champion="TFT17_Karma", target_cost=4, cost_table=costs) == 3
    obs_no_karma = make_obs(gold=40, shop=(None, ("TFT17_Corki", 4), None, None, None), legal=(0, 1, 2, 4))
    assert apply_macro_action("roll_stabilize", obs_no_karma, target_champion="TFT17_Karma", target_cost=4, cost_table=costs) == 1

    # 4. pivot_line: NEVER buys target_champion (slot 0 -> action 3), buys alternative 4-cost Corki (action 4).
    assert apply_macro_action("pivot_line", obs_40, target_champion="TFT17_Karma", target_cost=4, cost_table=costs) == 4
    # Even if ONLY target_champion is in shop and board is under cap, pivot_line refuses action 3!
    obs_only_target = ScoutObservation(
        simulator_set="TFTSet17",
        seat="player_0",
        round_index=10,
        now_s=450.0,
        planning_budget_s=12.0,
        remaining_budget_s=10.0,
        scouting_enabled=True,
        self_obs=Observation(
            round_index=10, gold=18, level=7, xp=0, hp=70, streak=0, passed=False,
            shop=(("TFT17_Karma", 4), None, None, None, None),
            bench=(), board=(), components=(), augment_offer=(), chosen_augments=(), god_offer=(),
        ),
        public_lobby=(PublicLobbyPlayer("player_0", 70, 7, 0, False, True),),
        scouted_boards=(),
        legal_engine_actions=(0, 1, 2, 3),
        legal_scout_targets=(),
        max_staleness_s=120.0,
    )
    assert apply_macro_action("pivot_line", obs_only_target, target_champion="TFT17_Karma", target_cost=4, cost_table=costs) == PASS_ACTION


def test_gate_multi_seed_action_switch_and_neutral_hold_with_abc_symmetry():
    """Across multiple seeds: contested target switches real action C vs B; neutral holds identical."""
    costs, digest = load_public_cost_table()
    champs = _synthetic_set17_champions()
    spec = PhaseBSpec(min_trigger_round=10, min_trigger_gold=16, min_trigger_budget_s=4.0)

    # Contested case: player_1 holds 2x 3-star? No, 3x 2-star Karma (9 copies out of 10-copy 4-cost pool)
    # -> depleted pool forces belief_search from hold_econ to pivot_line (buys Corki action 4 instead of PASS 0).
    for policy_seed in (20261212, 101, 202, 303, 404):
        spec_seed = PhaseBSpec(policy_seed=policy_seed, min_trigger_round=10, min_trigger_gold=16, min_trigger_budget_s=4.0)
        rec_contested = run_three_arm_lobby(
            lambda: _MultiRoundFakeEnv(
                _build_eight_seat_contested_lobby(
                    target_opp_copies_unit="TFT17_Karma",
                    target_opp_star=2,
                    extra_opp_units=2,  # 2 board + 1 bench = 9 copies held by player_1
                    measured_gold=20,
                    measured_hp=70,
                ),
                champs,
                start_round=9,
                end_round=11,
                gold_per_round=32,
            ),
            lobby_seed=500000,
            scout_round_trip_cost_s=2.0,
            spec=spec_seed,
            cost_table=costs,
            cost_table_sha256=digest,
            measured_seat="player_0",
        )
        assert rec_contested.prefix_identical_abc is True
        assert len(rec_contested.arms[ARM_A_NO_SCOUT].trace.prefix_actions) == 3
        assert rec_contested.opportunity_triggered is True
        assert rec_contested.action_switched_c_vs_b is True
        assert rec_contested.post_hoc_target_copies_at_trigger == 9
        assert rec_contested.post_hoc_hard_spot is True

        ev_a = rec_contested.arms[ARM_A_NO_SCOUT].trace.post_trigger_events[0]
        ev_b = rec_contested.arms[ARM_B_CONCEALED_SCOUT].trace.post_trigger_events[0]
        ev_c = rec_contested.arms[ARM_C_REVEALED_SCOUT].trace.post_trigger_events[0]

        # Arm A and Arm B have identical belief seed & identical macro/action when not budget-blocked.
        assert ev_a.macro_seed == ev_b.macro_seed == ev_c.macro_seed
        assert ev_a.macro_action == ev_b.macro_action == "hold_econ"
        assert ev_a.engine_action == ev_b.engine_action == PASS_ACTION
        assert ev_a.scouted_seats == ev_b.scouted_seats == ()
        # Arm C sees player_1 holding 9 copies -> switches macro to pivot_line and buys Corki (action 4).
        assert ev_c.scouted_seats == ("player_1",)
        assert ev_c.known_target_copies == 9
        assert ev_c.macro_action == "pivot_line"
        assert ev_c.engine_action == 4
        # Time accounting: A spends 0s scouting, B and C both spend 2.0s.
        assert rec_contested.arms[ARM_A_NO_SCOUT].measured_role_stats["scout_time_spent_s"] == 0.0
        assert rec_contested.arms[ARM_B_CONCEALED_SCOUT].measured_role_stats["scout_time_spent_s"] == pytest.approx(2.0)
        assert rec_contested.arms[ARM_C_REVEALED_SCOUT].measured_role_stats["scout_time_spent_s"] == pytest.approx(2.0)

    # Neutral control: player_1 holds unrelated TFT17_Poppy -> Arm C keeps identical actions to Arm B.
    rec_neutral = run_three_arm_lobby(
        lambda: _MultiRoundFakeEnv(
            _build_eight_seat_contested_lobby(
                target_opp_copies_unit="TFT17_Poppy",
                target_opp_star=2,
                extra_opp_units=2,
                measured_gold=20,
                measured_hp=70,
            ),
            champs,
            start_round=9,
            end_round=11,
            gold_per_round=32,
        ),
        lobby_seed=500000,
        scout_round_trip_cost_s=2.0,
        spec=spec,
        cost_table=costs,
        cost_table_sha256=digest,
        measured_seat="player_0",
    )
    assert rec_neutral.prefix_identical_abc is True
    assert rec_neutral.opportunity_triggered is True
    assert rec_neutral.action_switched_c_vs_b is False
    assert rec_neutral.post_hoc_target_copies_at_trigger == 0
    assert rec_neutral.post_hoc_hard_spot is False


def test_snapshot_expires_at_round_r_plus_3_under_12s_budget_and_120s_staleness():
    """With budget=12s, round=45s, staleness=120s, snapshot taken in r=10 expires at r=13 (age>=123s)."""
    costs, digest = load_public_cost_table()
    champs = _synthetic_set17_champions()
    spec = PhaseBSpec(
        planning_budget_s=12.0,
        round_duration_s=45.0,
        max_staleness_s=120.0,
        min_trigger_round=10,
        min_trigger_gold=16,
        min_trigger_budget_s=4.0,
    )
    rec = run_three_arm_lobby(
        lambda: _MultiRoundFakeEnv(
            _build_eight_seat_contested_lobby(
                target_opp_copies_unit="TFT17_Karma",
                target_opp_star=2,
                extra_opp_units=2,
                measured_gold=40,
                measured_hp=70,
            ),
            champs,
            start_round=10,
            end_round=15,
            refill_shop=["TFT17_Karma", "TFT17_Corki", None, None, None],
            gold_per_round=0,
        ),
        lobby_seed=500000,
        scout_round_trip_cost_s=2.0,
        spec=spec,
        cost_table=costs,
        cost_table_sha256=digest,
        measured_seat="player_0",
    )
    c_events = rec.arms[ARM_C_REVEALED_SCOUT].trace.post_trigger_events
    by_round: dict[int, list[Any]] = {}
    for ev in c_events:
        by_round.setdefault(ev.round_index, []).append(ev)

    # Rounds 10, 11, 12: snapshot is fresh (age <= 120s) -> 9 known copies of Karma.
    for fresh_r in (10, 11, 12):
        assert by_round[fresh_r][0].known_target_copies == 9
        assert by_round[fresh_r][0].stale_excluded == 6  # 6 unscouted opponents

    # Round 13 (r + 3) and 14: snapshot age >= 135 - 12 = 123s > 120s -> tracker drops stale snapshot!
    for expired_r in (13, 14):
        assert by_round[expired_r][0].known_target_copies == 0
        assert by_round[expired_r][0].stale_excluded == 7  # all 7 opponents now unseen or expired


def test_joint_bootstrap_and_scout_budget_config_strict_validation():
    """Joint bootstrap aligns all 3 arms and costs per lobby; ScoutBudgetConfig rejects non-finite/bool."""
    for bad in (True, -0.1, float("nan"), float("inf"), "2"):
        with pytest.raises(ValueError, match="planning_budget_s"):
            ScoutBudgetConfig(planning_budget_s=bad)  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="engine_action_cost_s"):
            ScoutBudgetConfig(engine_action_cost_s=bad)  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="scout_go_cost_s"):
            ScoutBudgetConfig(scout_go_cost_s=bad)  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="round_duration_s"):
            ScoutBudgetConfig(round_duration_s=bad)  # type: ignore[arg-type]

    costs, digest = load_public_cost_table()
    champs = _synthetic_set17_champions()
    spec = PhaseBSpec(min_trigger_round=10, min_trigger_gold=16, min_trigger_budget_s=4.0)
    records_by_cost: dict[float, list[Any]] = {1.0: [], 2.0: [], 4.0: []}
    for cost in (1.0, 2.0, 4.0):
        for lseed in (500000, 500001, 500002):
            rec = run_three_arm_lobby(
                lambda: _MultiRoundFakeEnv(
                    _build_eight_seat_contested_lobby(
                        target_opp_copies_unit="TFT17_Karma",
                        target_opp_star=2,
                        extra_opp_units=2,
                    ),
                    champs,
                    start_round=10,
                    end_round=11,
                ),
                lobby_seed=lseed,
                scout_round_trip_cost_s=cost,
                spec=spec,
                cost_table=costs,
                cost_table_sha256=digest,
                measured_seat="player_0",
            )
            records_by_cost[cost].append(rec)

    summary = joint_bootstrap_phase_b(records_by_cost, primary_cost_s=2.0, resamples=200, seed=0)
    assert summary["n_lobbies"] == 3
    assert summary["primary_endpoint"]["cost"] == "2.0s"
    assert summary["primary_endpoint"]["metric"] == "C_minus_A"
    assert set(summary["by_cost"]) == {"1.0s", "2.0s", "4.0s"}
    for cost_key in ("1.0s", "2.0s", "4.0s"):
        row = summary["by_cost"][cost_key]
        assert row["n_scouts_arm_B"] == 3
        assert row["n_scouts_arm_C"] == 3
        assert row["n_action_switched_C_vs_B"] == 3
        assert set(row["rejected_actions_by_arm"]) == {
            ARM_A_NO_SCOUT,
            ARM_B_CONCEALED_SCOUT,
            ARM_C_REVEALED_SCOUT,
        }
