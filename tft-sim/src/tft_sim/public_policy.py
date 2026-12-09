"""Seat-local pilot for TFT_GOAT d5358e94. In-process API boundary, not a sandbox."""
from dataclasses import dataclass
from random import Random
from functools import partial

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
    held_items: tuple = ()


def observe(state, seat):
    p = state.players[seat]
    roster = state.set_content.champions

    def units(group):
        return tuple((u.champion_api, u.star, u.items, tuple(u.item_apis)) for u in group)

    return Observation(state.round_index, p.gold, p.level, p.xp, p.hp, p.streak, p.passed,
                       tuple((name, roster[name].cost) if name in roster else None for name in p.shop),
                       units(p.bench), units(p.board), tuple(p.components), tuple(p.augment_offer),
                       tuple(p.chosen_augments), tuple(p.god_offer), tuple(getattr(p, 'held_items', ())))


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
    for i, slot in enumerate(o.shop[:5]):
        if slot and slot[1] <= o.gold:
            if len(o.bench) < 9 or sum(u[0] == slot[0] and u[1] == 1 for u in o.board + o.bench) >= 2:
                ids.append(3+i)
    if len(o.bench) < 9:
        ids.extend(26+i for i in range(min(9, len(o.board))))
    ids.extend(8+i for i in range(min(9, len(o.bench))))
    if len(o.board) < o.level:
        ids.extend(17+i for i in range(min(9, len(o.bench))))
    if (o.held_items or len(o.components) >= 2) and any(u[2] < 3 for u in o.board):
        ids.append(35)
    return tuple(ids)


def factory_bridge(policy_factory, policy_seed, rejected, *, policy_instances=None):
    """Construct a separate policy per seat. Factories must return fresh callables.

    The public API isolates callable-local state, memory and randomness. Trusted
    factory implementations can share immutable weights; Python globals are not isolated.
    """
    contexts = {}
    instances = {} if policy_instances is None else policy_instances

    def step(env, seat, _raw, mask, _engine_rng):
        obs = observe(env._state, seat)
        legal = candidates(obs)
        if seat not in contexts:
            policy = policy_factory()
            if not callable(policy) or id(policy) in instances:
                raise ValueError("A policy factory must return a fresh callable per seat")
            instances[id(policy)] = policy
            contexts[seat] = (policy, {}, Random(f"{policy_seed}/{seat}"))
        policy, memory, stream = contexts[seat]
        action = policy(obs, legal, memory, stream)
        if type(action) is not int or action not in legal:
            raise ValueError("Action outside public candidates")
        if not mask[action]:
            rejected.append((seat, obs.round_index, action))
            if not mask[0]:
                raise ValueError("Rejected forced choice")
            return 0
        return action

    return step


def play_public_factories(env, seed, factory_a, factory_b, *, policy_seed):
    """Factories are invoked once per active seat, again on each new lobby."""
    rejected = []
    instances = {}
    result = play(env, seed, factory_bridge(factory_a, policy_seed, rejected, policy_instances=instances),
                  factory_bridge(factory_b, policy_seed, rejected, policy_instances=instances))
    return result, rejected


def bridge(policy, policy_seed, rejected):
    """Historical API for stateless callbacks, with recurrent state in the memory argument."""
    return factory_bridge(lambda: partial(policy), policy_seed, rejected)


def play_public(env, seed, policy_a, policy_b, *, policy_seed):
    """Historical stateless callback API. Stateful callable objects use play_public_factories."""
    return play_public_factories(env, seed, lambda: partial(policy_a), lambda: partial(policy_b),
                                 policy_seed=policy_seed)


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
