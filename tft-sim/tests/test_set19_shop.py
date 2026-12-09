import pytest

pytest.importorskip("tft_goat")
from tft_goat.env.actions import BUY_SHOP_START
from tft_sim.public_policy import candidates, observe
from tft_sim.set19_shop import shop_content
from tft_sim.tftgoat import make_env


@pytest.mark.parametrize("name", ["Baron Nashor", "Rakan", "Smeech", "Sona"])
def test_tier_five_seven_gold_purchase(name):
    content = shop_content()
    assert len(content.champions) == 94
    champ = next(c for c in content.champions.values() if c.name == name)
    env = make_env(content)
    env.reset(seed=19)
    state = env._state
    player = state.players["player_0"]
    player.shop[0] = champ.api_name
    assert champ.api_name in state.pool.champions_of_cost(5)
    before = state.pool.remaining(champ.api_name)
    player.gold = 6
    assert BUY_SHOP_START not in candidates(observe(state, player.agent_id))
    assert not env.encoder.action_mask(state, player.agent_id)[BUY_SHOP_START]
    # Keep a second seat active so PASS does not end planning.
    other = state.players["player_1"]
    other.gold = 10
    env.step({"player_0": BUY_SHOP_START, "player_1": 1})
    assert player.gold == 6 and player.shop[0] == champ.api_name
    assert state.pool.remaining(champ.api_name) == before
    player.passed = False
    player.gold = 7
    assert BUY_SHOP_START in candidates(observe(state, player.agent_id))
    env.step({"player_0": BUY_SHOP_START})
    assert player.gold == 0 and player.shop[0] is None
    assert player.bench[-1].champion_api == champ.api_name
    assert state.pool.remaining(champ.api_name) == before - 1

