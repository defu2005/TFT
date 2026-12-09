from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from replay_hud_purchase import prepare_shop_action


def test_same_action_after_shop_replacement_cancels_the_original_plan():
    old = dict(proposal="buy_1", imageSha256="old", boardCandidates=4, benchCandidates=3)
    new = dict(old, imageSha256="new")
    hud = dict(resolution=[1280,720], shopSlots=[{"id":"yunara","price":1}]*5,
               gold=5, level=4, xp={"current":2}, rerollPrice=2)
    boxes = [[0.3, 0.96, 0.36, 0.99]]*5
    result = prepare_shop_action(old, new, hud, hud, boxes)
    assert result["gesture"]["target"] == "shop:1"
    assert result["gesture"]["executed"] is False
    changed = dict(hud, shopSlots=[{"id":"varus","price":1}]+hud["shopSlots"][1:])
    assert prepare_shop_action(old, new, hud, changed, boxes) == {"status":"replan","reason":"hud_changed"}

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

def test_roll_and_xp_need_the_matching_visual_transition():
    from replay_hud_purchase import compare_control
    hud = dict(resolution=[1280,720], hudDetected=True, shopSlots=[{"id":"yunara","price":1}]*5,
               gold=6, level=4, xp={"current":8,"needed":10}, rerollPrice=2, xpPrice=4)
    for action, target in (("roll","control:reroll"), ("level","control:xp")):
        decision = dict(proposal=action, imageSha256="old", boardCandidates=4, benchCandidates=3)
        plan = prepare_shop_action(decision, dict(decision,imageSha256="fresh"), hud, hud, [])
        assert plan["gesture"]["target"] == target
        assert not plan["gesture"]["executed"]
    assert compare_control("control:reroll", hud, dict(hud,gold=4))["status"] == "unknown"
    offers = [{"id":"senna","price":3}]*3 + [None,None]
    assert compare_control("control:reroll", hud, dict(hud,gold=4,shopSlots=offers))["status"] == "matches_proposal"
    assert compare_control("control:xp", hud, dict(hud,gold=2))["status"] == "unknown"
    leveled = dict(hud,gold=2,level=5,xp={"current":2,"needed":20})
    assert compare_control("control:xp", hud, leveled)["status"] == "matches_proposal"
    assert compare_control("control:xp", hud, dict(leveled,shopSlots=offers))["status"] == "unknown"

def test_observed_purchase_labels_pre_action_frame_even_when_policy_abstains():
    from replay_hud_purchase import observed_purchase_example
    old = dict(hudDetected=True, resolution=[1280,720], gold=5, shopSlots=[{"id":"senna","price":3}]*5)
    after = dict(old, gold=2, shopSlots=[*old["shopSlots"][:4], {"kind":"empty"}])
    decision = {"imageSha256":"prior"}
    example = observed_purchase_example(old, after, decision)
    assert (example["imageSha256"], example["action"], example["policyProposal"]) == ("prior", "buy_5", None)
    assert observed_purchase_example(dict(old, shopSlots=[None]*5), after, decision) is None
    assert observed_purchase_example(old, dict(after, gold=3), decision) is None

def test_same_count_bench_move_invalidates_shop_plan():
    old = dict(proposal="buy_1", imageSha256="a", boardCandidates=0, benchCandidates=1,
               rosterTargets=["bench:0"])
    new = dict(old, imageSha256="b", rosterTargets=["bench:1"])
    hud = dict(resolution=[1280,720], shopSlots=[{"id":"senna","price":3}]*5,
               gold=5, level=4, xp={"current":2})
    assert prepare_shop_action(old,new,hud,hud,[])["reason"] == "roster_targets_changed"

def test_shared_offer_scores_follow_units_for_every_shop_permutation():
    import itertools
    import numpy as np
    from hud_policy import hud_input, pick
    w = np.zeros((14,32))
    v = np.zeros((32,26))
    w[12,0] = v[0,3] = 1
    shop = [("zed",3), ("akali",3), ("lux",1), ("lux",1), (None,None)]
    for offers in itertools.permutations(shop):
        ids, prices = zip(*offers)
        x, legal = hud_input(5,100,4,2,4,3,prices,ids,shared=True)
        assert ids[pick(w,v,x,legal)-3] == "akali"
