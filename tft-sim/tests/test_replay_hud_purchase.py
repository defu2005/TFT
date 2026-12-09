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
    assert compare_control("control:reroll", hud, dict(hud,gold=4,shopSlots=offers))["status"] == "unknown"
    offers = [{"id":"senna","price":3}]*5
    assert compare_control("control:reroll", hud, dict(hud,gold=4,shopSlots=offers))["status"] == "matches_proposal"
    assert compare_control("control:xp", hud, dict(hud,gold=2))["status"] == "unknown"
    leveled = dict(hud,gold=2,level=5,xp={"current":2,"needed":20})
    assert compare_control("control:xp", hud, leveled)["status"] == "matches_proposal"
    assert compare_control("control:xp", hud, dict(leveled,shopSlots=offers))["status"] == "unknown"


def test_free_reroll_uses_visible_zero_cost_and_requires_a_shop_change():
    from hud_policy import hud_input
    from replay_hud_purchase import compare_control

    decision = dict(proposal="roll", imageSha256="old", boardCandidates=2, benchCandidates=0)
    hud = dict(resolution=[1280, 720], hudDetected=True, shopSlots=[{"id": "yunara", "price": 1}] * 5,
               gold=0, level=4, xp={"current": 2, "needed": 10}, rerollPrice=0, xpPrice=4)
    next_frame = dict(decision, imageSha256="fresh")
    assert 1 in hud_input(0, 100, 4, 2, 2, 0, [1] * 5, roll_cost=0)[1]
    assert 1 not in hud_input(0, 100, 4, 2, 2, 0, [1] * 5, roll_cost=None)[1]
    assert prepare_shop_action(decision, next_frame, hud, hud, [])["price"] == 0
    assert compare_control("control:reroll", hud, hud) is None
    refreshed = dict(hud, shopSlots=[{"id": "elise", "price": 1}] * 5)
    assert compare_control("control:reroll", hud, refreshed)["status"] == "matches_proposal"
    assert compare_control("control:reroll", hud, dict(refreshed, gold=1))["status"] == "unknown"


def test_xp_batch_requires_a_stable_count_and_verifies_the_full_transition():
    from replay_hud_purchase import ShopObserver

    hud = dict(resolution=[1920, 1080], hudDetected=True, shopSlots=[{"id": "yunara", "price": 1}]*5,
               gold=24, level=5, xp={"current": 10, "needed": 20}, xpPrice=4)
    decision = dict(proposal="level", boardCandidates=5, benchCandidates=2, xpClicks=3)
    assert prepare_shop_action(decision, dict(decision, xpClicks=2), hud, hud, [],
                               independent_capture=True)["reason"] == "xp_count_unconfirmed"
    observer = ShopObserver([])
    observer.feed(0, hud, decision, lambda: None)
    assert observer.feed(1, hud, decision, lambda: None)["gesture"]["repeats"] == 3
    partial = dict(hud, gold=20, xp={"current": 14, "needed": 20})
    waiting = observer.feed(2, partial, {}, receipt_only=True, wait_for_incomplete=True)
    assert waiting["status"] == "waiting" and waiting["xpClicksObserved"] == 1
    after = dict(hud, gold=12, level=6, xp={"current": 2, "needed": 36})
    outcome = observer.feed(3, after, {}, receipt_only=True, wait_for_incomplete=True)["observedOutcome"]
    assert outcome["status"] == "matches_proposal" and outcome["xpClicks"] == 3


def test_unchanged_complete_hud_can_close_a_live_receipt_without_confirmation():
    from replay_hud_purchase import ShopObserver

    hud = dict(resolution=[1280, 720], hudDetected=True, shopSlots=[{"id": "yunara", "price": 1}] * 5,
               gold=28, level=4, xp={"current": 6, "needed": 10}, xpPrice=4)
    decision = dict(proposal="level", boardCandidates=3, benchCandidates=2)
    observer = ShopObserver([])
    observer.feed(0, hud, decision, lambda: None)
    assert observer.feed(1, hud, decision, lambda: None)["status"] == "planned"
    for index in (2, 3):
        observer.feed(index, hud, {}, wait_for_incomplete=True, receipt_only=True)
    assert observer.finish("shop_feedback_timeout", allow_no_effect=True)["status"] == "no_observed_effect"
    observer.feed(4, hud, decision, lambda: None)
    assert observer.feed(5, hud, decision, lambda: None)["status"] == "unchanged_plan"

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


def test_unknown_shop_price_only_allows_an_invariant_action_at_a_priced_target(monkeypatch):
    import numpy as np
    from PIL import Image
    import propose_hud_image as module

    monkeypatch.setattr(module, "robin_inspection_layout", lambda _: {"targets": {}})
    frame = Image.new("RGB", (20, 20))
    hud = dict(set=19, hudDetected=True, gold=7, hp=100, level=4, xp={"current": 2}, rerollPrice=2,
               shopSlots=[{"id": "senna", "price": None}] + [{"id": "lux", "price": 2}] * 4)
    weights = {"w": np.zeros((15, 1)), "v": np.zeros((1, 26))}
    monkeypatch.setattr(module, "pick", lambda *args: 3)
    result = module.frame_proposal(frame, hud, weights)
    assert result["possible"] == ["buy_1"] and "proposal" not in result
    monkeypatch.setattr(module, "pick", lambda w, v, features, legal: 4 if features[10] >= 1 else 3)
    result = module.frame_proposal(frame, hud, weights)
    assert result["possible"] == ["buy_1", "buy_2"] and "proposal" not in result
    monkeypatch.setattr(module, "pick", lambda *args: 4)
    result = module.frame_proposal(frame, hud, weights)
    assert result["proposal"] == "buy_2" and result["unknownPriceSlots"] == [1]


def test_purchase_receipt_tolerates_an_unread_unrelated_price_only():
    from replay_hud_purchase import compare_purchase

    before = dict(hudDetected=True, resolution=[1280, 720], gold=5, shopSlots=[
        {"id": "senna", "price": 3}, {"id": "lux", "price": None},
        *[{"id": "akali", "price": 4}] * 3,
    ])
    after = dict(before, gold=2, shopSlots=[
        {"kind": "empty"}, {"id": "lux", "price": 2}, *before["shopSlots"][2:],
    ])
    receipt = compare_purchase("shop:1", before, after)
    assert receipt["status"] == "matches_proposal" and receipt["unreadOtherPriceSlots"] == [2]
    unknown_purchase = dict(before, shopSlots=[
        {"id": "senna", "price": None}, *before["shopSlots"][1:],
    ])
    assert compare_purchase("shop:1", unknown_purchase, after)["status"] == "unknown"


def test_dispatched_purchase_keeps_baseline_through_incomplete_receipt_frame():
    from replay_hud_purchase import ShopObserver

    decision = dict(proposal="buy_1", boardCandidates=0, benchCandidates=1)
    before = dict(resolution=[1280, 720], hudDetected=True, gold=5, level=3,
                  xp={"current": 2, "needed": 6}, shopSlots=[{"id": "yunara", "price": 1}] * 5)
    observer = ShopObserver([[.3, .96, .36, .99]] * 5)
    observer.feed(0, before, decision)
    assert observer.feed(1, before, decision, lambda: None)["status"] == "planned"
    unread = dict(before, gold=4, shopSlots=[None, *before["shopSlots"][1:]])
    waiting = observer.feed(2, unread, {}, wait_for_incomplete=True)
    assert waiting["status"] == "waiting" and observer.pending == (1, "shop:1")
    after = dict(before, gold=4, shopSlots=[{"kind": "empty"}, *before["shopSlots"][1:]])
    receipt = observer.feed(3, after, {}, wait_for_incomplete=True)["observedOutcome"]
    assert (receipt["status"], receipt["plannedAt"], receipt["goldBefore"], receipt["goldAfter"]) == (
        "matches_proposal", 1, 5, 4)
    assert observer.pending is None
