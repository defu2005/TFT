"""Fixed scout policy for the Set 17 simulator. No private game state in this module."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from hashlib import sha256
import json
from pathlib import Path
from types import MappingProxyType

from .belief_search import evaluate_macro_actions
from .public_policy import tempo_public
from .scout_env import ScoutObservation, ScoutRequest

PRICE_SHA = "0da452cb04cf185c98d537e15ec4577b791ce165288491ee2cb10e5e9da0d754"
POLICY_SEED = 20261212


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                             ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def load_prices():
    data = Path(__file__).with_name("set17-public-costs-v1.json")
    table = json.loads(data.read_text(encoding="utf-8"))
    if (table["simulator_set"] != "TFTSet17" or table["champion_count"] != 67
            or table["costs_sha256"] != PRICE_SHA or digest(table["costs"]) != PRICE_SHA):
        raise ValueError("Set 17 public pool mismatch")
    return MappingProxyType(table["costs"])


PRICES = load_prices()


class IncompleteMacroInput(ValueError):
    """A missing observation stops the arm before an engine action is emitted."""

    def __init__(self, missing_fields, round_index: int, step: int):
        super().__init__("Incomplete macro input")
        self.missing_fields = tuple(missing_fields)
        self.round_index = round_index
        self.step = step


@dataclass(frozen=True)
class Opportunity:
    step: int
    round: int
    champion: str
    cost: int
    opponent: str
    hp: int
    before: str


def opportunity(obs: ScoutObservation, step: int) -> Opportunity | None:
    """Identical pre-intervention eligibility in all three arms."""
    own = obs.self_obs
    if (obs.round_index < 10 or own.passed or own.augment_offer or own.god_offer
            or own.gold < 16 or obs.remaining_budget_s < 4.0):
        return None
    opponents = [p for p in obs.public_lobby if not p.is_self and not p.eliminated and p.hp > 0]
    units = [(name, star) for name, star, *_ in own.board + own.bench if name in PRICES]
    if not opponents or not units:
        return None
    champion, _ = min(units, key=lambda x: (-PRICES[x[0]], -x[1], x[0]))
    opponent = min(opponents, key=lambda p: (-p.hp, -p.level, p.seat))
    before = digest([obs.seat, asdict(own), [asdict(p) for p in obs.public_lobby],
                     obs.legal_engine_actions, obs.now_s, obs.remaining_budget_s])
    return Opportunity(step, obs.round_index, champion, PRICES[champion], opponent.seat, own.hp, before)


def tempo_adapter(obs, memory, rng):
    return tempo_public(obs.self_obs, obs.legal_engine_actions, memory, rng)


def macro_action(obs, macro, target, memory, rng):
    own, legal = obs.self_obs, obs.legal_engine_actions
    if own.passed or own.augment_offer or own.god_offer:
        return tempo_adapter(obs, memory, rng)
    buys = {a: own.shop[a - 3] for a in legal if 3 <= a < 8}
    copies = [a for a, unit in buys.items() if unit[0] == target.champion]
    if macro == "hold_econ":
        if own.gold < 50:
            legal = tuple(a for a in legal if a not in (1, 2))
    elif macro == "level_up":
        if own.gold >= 14 and 2 in legal:
            return 2
    elif macro == "roll_stabilize":
        if copies:
            return copies[0]
        if own.gold >= 20 and 1 in legal:
            return 1
    elif macro == "pivot_line":
        legal = tuple(a for a in legal if a not in copies)
        for a, unit in buys.items():
            if a in legal and unit[1] >= target.cost:
                return a
    else:
        raise ValueError(f"Unexpected macro {macro}")
    return tempo_public(own, legal, memory, rng)


@dataclass
class ScoutMacroPolicyV1:
    """One instance per seat per match. A scout callback is not an engine step."""
    lobby_seed: int
    target: Opportunity | None = None
    step: int = 0
    macro_round: int | None = None
    macro: str | None = None
    # All diagnostics here are observable by this seat.
    decisions: list = field(default_factory=list)
    unknown_units: set[str] = field(default_factory=set)

    def __call__(self, obs, memory, rng):
        own = obs.self_obs
        if obs.simulator_set != "TFTSet17":
            raise ValueError("Scout policy v1 requires TFTSet17")
        if self.target is None:
            self.unknown_units.update(u[0] for u in own.board + own.bench if u[0] not in PRICES)
            self.target = opportunity(obs, self.step)
            if self.target is not None and obs.scouting_enabled:
                return ScoutRequest(self.target.opponent)

        if self.target is None or own.augment_offer or own.god_offer or own.passed:
            action = tempo_adapter(obs, memory, rng)
        else:
            if self.macro_round != obs.round_index:
                seed = int(digest([POLICY_SEED, self.lobby_seed, obs.seat, obs.round_index, self.step])[:16], 16)
                state = dict(gold=own.gold, level=own.level, hp=own.hp,
                             target_champion=self.target.champion, target_cost=self.target.cost)
                result = evaluate_macro_actions(
                    state, obs.to_opponent_tracker(), self_player=obs.seat, now_s=obs.now_s,
                    max_staleness_s=obs.max_staleness_s, seed=seed, rollouts=64,
                )
                if result["abstained"]:
                    raise IncompleteMacroInput(result["missing_fields"], obs.round_index, self.step)
                self.macro_round, self.macro = obs.round_index, result["best_action"]
                self.decisions.append(dict(step=self.step, round=obs.round_index, seed=seed,
                                           macro=self.macro, snapshots=len(obs.scouted_boards),
                                           time_left=obs.remaining_budget_s,
                                           known=result["contested_summary"]["known_copies"],
                                           only_pass=obs.legal_engine_actions == (0,)))
            action = macro_action(obs, self.macro, self.target, memory, rng)
        self.step += 1
        return action
