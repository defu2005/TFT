"""Seat-local pilot for TFT_GOAT d5358e94. In-process API boundary, not a sandbox."""
from dataclasses import dataclass
from random import Random

from tft_sim.tftgoat import play


@dataclass(frozen=True, slots=True)
class Observation:
    round_index: int
    gold: int
    level: int
    xp: int
    hp: int
    streak: int
    passed: bool
    shop: tuple
    bench: tuple
    board: tuple
    components: tuple
    augment_offer: tuple
    chosen_augments: tuple
    god_offer: tuple


def observe(state, seat):
    p = state.players[seat]
    roster = state.set_content.champions

    def units(group):
        return tuple((u.champion_api, u.star, u.items, tuple(u.item_apis)) for u in group)

    return Observation(state.round_index, p.gold, p.level, p.xp, p.hp, p.streak, p.passed,
                       tuple((name, roster[name].cost) if name in roster else None for name in p.shop),
                       units(p.bench), units(p.board), tuple(p.components), tuple(p.augment_offer),
                       tuple(p.chosen_augments), tuple(p.god_offer))


def candidates(o):
    """Visible preconditions for the pinned synthetic engine, never query remaining copies."""
    if o.passed:
        return (0,)
    if o.augment_offer:
        return tuple(range(36, 36 + min(3, len(o.augment_offer)))) + ((42,) if o.gold >= 2 else ())
    if o.god_offer:
        return tuple(range(39, 39 + min(3, len(o.god_offer))))
    ids = [0]
    if o.gold >= 2:
        ids.append(1)
    if o.gold >= 4 and o.level < 10:
        ids.append(2)
    if len(o.bench) < 9:
        ids.extend(3+i for i, slot in enumerate(o.shop[:5]) if slot and slot[1] <= o.gold)
        ids.extend(26+i for i in range(min(9, len(o.board))))
    ids.extend(8+i for i in range(min(9, len(o.bench))))
    if len(o.board) < o.level:
        ids.extend(17+i for i in range(min(9, len(o.bench))))
    if len(o.components) >= 2 and any(u[2] < 3 for u in o.board):
        ids.append(35)
    return tuple(ids)


def bridge(policy, policy_seed, rejected):
    """Policies must be stateless functions. Store all recurrence in the supplied memory."""
    memories, streams = {}, {}

    def step(env, seat, _raw, mask, _engine_rng):
        obs = observe(env._state, seat)
        legal = candidates(obs)
        if seat not in streams:
            streams[seat] = Random(f"{policy_seed}/{seat}")
            memories[seat] = {}
        action = policy(obs, legal, memories[seat], streams[seat])
        if type(action) is not int or action not in legal:
            raise ValueError("Action outside public candidates")
        if not mask[action]:
            rejected.append((seat, obs.round_index, action))
            if not mask[0]:
                raise ValueError("Rejected forced choice")
            return 0
        return action

    return step


def play_public(env, seed, policy_a, policy_b, *, policy_seed):
    """Use fresh per-seat memory and policy randomness independent of the lobby seed."""
    rejected = []
    result = play(env, seed, bridge(policy_a, policy_seed, rejected),
                  bridge(policy_b, policy_seed, rejected))
    return result, rejected


def random_public(obs, legal, memory, rng):
    return rng.choice(legal)


def tempo_public(obs, legal, memory, rng):
    """Frozen pilot v1. Field, buy to fill, then buy XP above a reserve."""
    for action in legal:
        if 17 <= action < 26:
            return action
    if len(obs.board) < obs.level:
        for action in legal:
            if 3 <= action < 8:
                return action
    if 2 in legal and obs.gold >= 14:
        return 2
    return legal[0]
