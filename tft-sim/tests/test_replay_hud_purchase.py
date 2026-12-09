from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from replay_hud_purchase import prepare_purchase


def test_same_action_after_shop_replacement_cancels_the_original_plan():
    old = dict(proposal="buy_1", imageSha256="old", boardCandidates=4, benchCandidates=3)
    new = dict(old, imageSha256="new")
    hud = dict(resolution=[1280,720], shopSlots=[{"id":"yunara","price":1}]*5,
               gold=5, level=4, xp={"current":2}, rerollPrice=2)
    boxes = [[0.3, 0.96, 0.36, 0.99]]*5
    result = prepare_purchase(old, new, hud, hud, boxes)
    assert result["gesture"]["target"] == "shop:1"
    assert result["gesture"]["executed"] is False
    changed = dict(hud, shopSlots=[{"id":"varus","price":1}]+hud["shopSlots"][1:])
    assert prepare_purchase(old, new, hud, changed, boxes) == {"status":"replan","reason":"hud_changed"}

def test_purchase_outcome_needs_a_single_empty_slot_and_exact_spend():
    from replay_hud_purchase import compare_purchase
    old = {"resolution":[1280,720], "hudDetected":True, "gold":5,
           "shopSlots":[{"id":"senna","price":3}] * 5}
    new = dict(old, gold=2, shopSlots=[*old["shopSlots"][:2], {"kind":"empty"}, *old["shopSlots"][3:]])
    assert compare_purchase("shop:3", old, old) is None
    assert compare_purchase("shop:3", old, new)["status"] == "matches_proposal"
    assert compare_purchase("shop:1", old, new)["status"] == "different_purchase"
    assert compare_purchase("shop:3", old, dict(new, gold=1))["status"] == "unknown"
    assert compare_purchase("shop:3", old, dict(new, shopSlots=[None]*5))["status"] == "unknown"
