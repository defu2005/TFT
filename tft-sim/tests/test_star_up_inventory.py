"""Integration regressions against the project-pinned TFT_GOAT plus its patch."""
import pytest

pytest.importorskip("tft_goat")
from tft_goat.env.actions import BUY_SHOP_START, EQUIP, SELL_BENCH_START, apply_action, combine, legal_mask
from tft_goat.env.state import BoardUnit
from tft_sim.tftgoat import default_content, make_env


def setup_player():
    env = make_env(default_content())
    env.reset(seed=8100)
    state = env._state
    player = state.players["player_0"]
    return env, state, player, next(iter(state.set_content.champions))


def test_shop_purchase_merges_on_board_without_losing_item():
    env, state, player, champ = setup_player()
    player.board = [BoardUnit(champ, on_board=True, items=1, item_apis=("carry",))]
    player.bench = [BoardUnit(champ)]
    player.shop[0] = champ
    player.gold = 20
    before = state.pool.remaining(champ)
    env.step({"player_0": BUY_SHOP_START})
    assert [(u.star, u.items, u.item_apis) for u in player.board] == [(2, 1, ("carry",))]
    assert state.pool.remaining(champ) == before - 1
    assert not player.bench


def test_chain_merge_overflow_and_sale_conserve_all_slots():
    _, state, player, champ = setup_player()
    player.bench = [BoardUnit(champ, 2, items=2, item_apis=("a", "b")),
                    BoardUnit(champ, 2, items=2, item_apis=("c", "d")),
                    BoardUnit(champ, items=1), BoardUnit(champ), BoardUnit(champ)]
    combine(player)
    unit, = player.bench
    assert (unit.star, unit.items, unit.item_apis) == (3, 3, ("a", "b", "c"))
    assert player.held_items == ["d", None]
    apply_action(state, player, SELL_BENCH_START)
    assert player.held_items == ["d", None, "a", "b", "c"]
    player.board = [BoardUnit(champ, on_board=True)]
    player.components.clear()
    for _ in range(2):
        assert legal_mask(state, player)[EQUIP]
        apply_action(state, player, EQUIP)
    assert (player.board[0].items, player.board[0].item_apis) == (2, ("d",))
    assert player.held_items == ["a", "b", "c"]


def test_full_bench_permits_only_purchase_that_immediately_combines():
    from tft_sim.public_policy import candidates, observe
    _, state, player, champ = setup_player()
    other = next(c for c in state.set_content.champions if c != champ)
    player.board = [BoardUnit(champ, on_board=True, items=1, item_apis=("carry",))]
    player.bench = [BoardUnit(champ)] + [BoardUnit(other, 3) for _ in range(8)]
    player.shop[:2] = [champ, other]
    player.gold = 20
    cost = state.set_content.champions[champ].cost
    public = candidates(observe(state, player.agent_id))
    mask = legal_mask(state, player)
    assert BUY_SHOP_START in public and mask[BUY_SHOP_START]
    assert BUY_SHOP_START + 1 not in public and not mask[BUY_SHOP_START + 1]
    apply_action(state, player, BUY_SHOP_START)
    assert player.gold == 20 - cost and player.shop[0] is None
    assert len(player.bench) == 8 and player.board[0].item_apis == ("carry",)
