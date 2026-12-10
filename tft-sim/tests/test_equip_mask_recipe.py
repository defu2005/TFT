"""Co che EQUIP vo tac dung: mask bat khi co >=2 thanh phan, khong kiem co cong thuc.

Dung default_content() (khong can file ngoai). Cap thieu cong thuc duoc tao bang
monkeypatch combine_components, dung cho cap khong co cong thuc tren Set 18 (README dong 173).
Kiem thu co che va tich hop; khong phai so do tren noi dung that.
"""
import random
from contextlib import contextmanager

from tft_goat.env import actions as acts
from tft_goat.env.state import BoardUnit
from tft_goat.env.tft_env import TftEnv
from tft_goat.env.items import components_and_recipes
from tft_goat.agent.scripted import scripted_action

from tft_sim.equip_guard import guarded_engine, guarded_legal_mask
from tft_sim.tftgoat import default_content


def _env(seed=0):
    env = TftEnv(set_content=default_content())
    env.reset(seed=seed)
    return env


def _player_with_pair(env, pair, held=()):
    state = env._state
    player = state.players[env.agents[0]]
    player.components = list(pair)
    player.held_items = list(held)
    if not player.board:
        champ = next(iter(state.set_content.champions))
        player.board.append(BoardUnit(champion_api=champ))
    return state, player


def _pair_with_recipe(content):
    comps, recipes = components_and_recipes(content)
    (c0, c1), _ = next(iter(recipes.items()))
    return c0, c1, comps


@contextmanager
def _no_recipes(monkeypatch):
    """Lam moi cap thanh phan thieu cong thuc, nhu cap tren Set 18."""
    monkeypatch.setattr(acts, "combine_components", lambda a, b, content: None)
    yield


def test_mask_enables_equip_without_recipe_and_equip_is_noop(monkeypatch):
    env = _env()
    comps, _ = components_and_recipes(env._state.set_content)
    c0, c1 = sorted(comps)[:2]
    state, player = _player_with_pair(env, (c0, c1))
    with _no_recipes(monkeypatch):
        assert bool(acts.legal_mask(state, player)[acts.EQUIP]) is True
        before = list(player.components)
        acts._equip(state, player)
        assert player.components == before


def test_guard_clears_equip_without_recipe(monkeypatch):
    env = _env()
    comps, _ = components_and_recipes(env._state.set_content)
    c0, c1 = sorted(comps)[:2]
    state, player = _player_with_pair(env, (c0, c1))
    with _no_recipes(monkeypatch):
        assert bool(guarded_legal_mask(state, player)[acts.EQUIP]) is False


def test_guard_keeps_equip_with_recipe():
    env = _env()
    c0, c1, _ = _pair_with_recipe(env._state.set_content)
    state, player = _player_with_pair(env, (c0, c1))
    assert acts.combine_components(c0, c1, state.set_content) is not None
    assert bool(acts.legal_mask(state, player)[acts.EQUIP]) is True
    assert bool(guarded_legal_mask(state, player)[acts.EQUIP]) is True


def test_guard_keeps_equip_with_held_item_even_without_recipe(monkeypatch):
    env = _env()
    comps, _ = components_and_recipes(env._state.set_content)
    c0, c1 = sorted(comps)[:2]
    state, player = _player_with_pair(env, (c0, c1), held=(c0,))
    with _no_recipes(monkeypatch):
        assert bool(guarded_legal_mask(state, player)[acts.EQUIP]) is True


def test_engine_patch_is_scoped_and_restored():
    from tft_goat.agent import scripted
    original = scripted.legal_mask
    with guarded_engine():
        assert scripted.legal_mask is guarded_legal_mask
    assert scripted.legal_mask is original


@contextmanager
def _counting_equip(counter):
    orig_equip = acts._equip

    def counting(state, player):
        # No-op that matters: no held item, >=2 components, and nothing consumed.
        # With a held item _equip legitimately equips that item and consumes no components.
        before = len(player.components)
        held_before = len(player.held_items)
        orig_equip(state, player)
        if held_before == 0 and before >= 2 and len(player.components) == before:
            counter["noop"] += 1
        counter["calls"] += 1

    acts._equip = counting
    try:
        yield
    finally:
        acts._equip = orig_equip


def _rollout(policy, guard, seeds=range(2), max_steps=2000):
    """Chay luot choi voi cap thieu cong thuc; policy(state, player, mask) chon hanh dong."""
    from tft_sim.equip_guard import guarded_engine as _ge
    import contextlib

    counter = {"noop": 0, "calls": 0}
    with _counting_equip(counter):
        ctx = _ge() if guard else contextlib.nullcontext()
        with ctx:
            for seed in seeds:
                env = TftEnv(set_content=default_content())
                env.reset(seed=seed)
                steps = 0
                while env.agents and steps < max_steps:
                    actions = {}
                    for a in env.agents:
                        state = env._state
                        player = state.players[a]
                        mask = guarded_legal_mask(state, player) if guard else acts.legal_mask(state, player)
                        actions[a] = policy(state, player, mask)
                    env.step(actions)
                    steps += 1
    return counter


def _patched_combine(bad):
    real = acts.combine_components

    def patched(a, b, content):
        if bad in (a, b):
            return None
        return real(a, b, content)

    return patched


def test_integration_scripted_rollouts_have_no_noop_equip(monkeypatch):
    """Bot luat, cap thieu cong thuc: khong co lop chan thi EQUIP vo tac dung; co lop chan thi khong."""
    comps, _ = components_and_recipes(default_content())
    bad = sorted(comps)[0]
    monkeypatch.setattr(acts, "combine_components", _patched_combine(bad))

    def policy(state, player, mask):
        return int(scripted_action(state, player))

    unguarded = _rollout(policy, guard=False)
    guarded = _rollout(policy, guard=True)
    assert unguarded["noop"] > 0, "kiem thu phai tai hien duoc no-op khi khong co lop chan"
    assert guarded["noop"] == 0


def test_integration_random_bot_has_no_noop_equip(monkeypatch):
    """Bot ngau nhien chon deu tren mask hop le, cung dieu kien ep thieu cong thuc."""
    comps, _ = components_and_recipes(default_content())
    bad = sorted(comps)[0]
    monkeypatch.setattr(acts, "combine_components", _patched_combine(bad))
    rng = random.Random(7)

    def policy(state, player, mask):
        legal = [i for i, ok in enumerate(mask) if ok]
        return rng.choice(legal)

    unguarded = _rollout(policy, guard=False, seeds=range(4), max_steps=600)
    rng = random.Random(7)
    guarded = _rollout(policy, guard=True, seeds=range(4), max_steps=600)
    # Bot ngau nhien co the khong gap cap xau; khi do ghi nhan so, khong ep dat.
    assert guarded["noop"] == 0
    print({"random_unguarded": unguarded, "random_guarded": guarded})


def test_install_guard_for_collection_scripts_is_applied_and_restored():
    from tft_goat.env import encoding as enc
    from tft_sim import equip_guard as eg
    saved = [(m, m.legal_mask) for m in eg._SITES]
    try:
        eg.install_equip_guard()
        assert enc.legal_mask is guarded_legal_mask
    finally:
        for m, original in saved:
            m.legal_mask = original
    assert enc.legal_mask is not guarded_legal_mask
