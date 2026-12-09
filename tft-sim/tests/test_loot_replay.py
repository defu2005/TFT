import pytest

from tft_sim.loot_replay import LootReplay, VisibleLootReceipt


def test_open_then_collect_two_coins_and_charge_each_effect_once():
    world = LootReplay(gold=1, pending_targets={"orb1"})
    opened = VisibleLootReceipt("match-1", "open", "orb1", "partial", spawned_targets=("coin1", "coin2"))
    assert world.apply(opened)
    assert world.gold == 1 and world.pending_targets == {"orb1", "coin1", "coin2"}
    assert not world.apply(opened)
    assert world.apply(VisibleLootReceipt("match-1", "orb-finished", "orb1", "confirmed"))
    assert world.apply(VisibleLootReceipt("match-1", "pickup1", "coin1", "confirmed", 1, gold_effect_id="gold-1:2"))
    assert world.gold == 2 and world.pending_targets == {"coin2"}
    assert world.apply(VisibleLootReceipt("match-1", "pickup2", "coin2", "confirmed", 1, gold_effect_id="gold-2:3"))
    assert world.gold == 3 and world.pending_targets == set()
    assert not world.apply(VisibleLootReceipt("match-1", "second-id", "coin2", "confirmed", 1, gold_effect_id="gold-2:3"))
    with pytest.raises(ValueError, match="Conflicting"):
        world.apply(VisibleLootReceipt("match-1", "pickup2", "coin2", "confirmed", 3, gold_effect_id="gold-5:8"))


def test_direct_gold_is_distinct_from_unobserved_pickup_and_mixed_income():
    world = LootReplay(gold=8, pending_targets={"mixed", "occluded"})
    assert not world.apply(VisibleLootReceipt("match-2", "no-view", "occluded", "unobserved"))
    assert not world.apply(VisibleLootReceipt("match-2", "tick", "mixed", "ambiguous", 5))
    assert world.gold == 8 and world.pending_targets == {"mixed", "occluded"}
    assert world.apply(VisibleLootReceipt("match-2", "automatic", "direct-gold", "confirmed", 2, gold_effect_id="gold-8:10"))
    assert world.gold == 10
    with pytest.raises(ValueError, match="separate"):
        world.apply(VisibleLootReceipt("match-3", "automatic", "direct-gold", "confirmed", 2, gold_effect_id="gold-8:10"))


def test_same_economy_effect_cannot_credit_two_different_targets():
    world = LootReplay(gold=5)
    assert world.apply(VisibleLootReceipt("match-1", "first", "orb", "partial", 2, gold_effect_id="frames-12-14"))
    assert world.apply(VisibleLootReceipt("match-1", "second", "coin", "confirmed", 2, gold_effect_id="frames-12-14"))
    assert world.gold == 7
    with pytest.raises(ValueError, match="independent effect"):
        world.apply(VisibleLootReceipt("match-1", "third", "another", "confirmed", 2))
