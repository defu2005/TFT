"""Invariants I1-I10 of the multi-target loot queue (synthetic observations and synthetic frames only)."""

import pytest
from PIL import Image, ImageDraw

from tft_local_vision.loot_orb import LootRegistry, LootTemplate
from tft_local_vision.loot_queue import RELOCATIONS, advance, enumerate_candidates, new_state, observation


def hud(gold=5, level=4, xp=(2, 10)):
    return {"hudDetected": True, "gold": gold, "level": level, "xp": {"current": xp[0], "needed": xp[1]}}


def obs(t, candidates=(), *, view="clear", h=None, inventory=None, same_round=True):
    return dict(t=t, view=view, candidates=list(candidates), hud=hud() if h is None else h,
                sameRound=same_round, inventory=inventory, width=1920)


def orb(x, y, kind="blue", dispatchable=True):
    return dict(kind=kind, point=[x, y], score=.9, dispatchable=dispatchable)


def start_click(state, t, candidates, inventory=None):
    """Two confirming frames, then the click, then its acknowledgement one frame later."""
    state, _ = advance(state, obs(t, candidates, inventory=inventory))
    state, decision = advance(state, obs(t + 1, candidates, inventory=inventory))
    assert decision["type"] == "click", decision
    state, _ = advance(state, obs(t + 2, candidates, inventory=inventory),
                       receipts=[{"track": decision["track"], "t": t + 2}])
    return state, decision


def test_single_orb_is_clicked_after_two_frames_then_settled_by_hud_gold_only():
    state, click = start_click(new_state(), 0, [orb(400, 300)])
    assert click["point"] == [400, 300] and click["attempt"] == 0
    state, held = advance(state, obs(100, [orb(400, 300)]))
    assert held["reason"] == "in_flight"
    state, first = advance(state, obs(200, [], h=hud(gold=6)))
    assert first["settled"] == []
    state, second = advance(state, obs(300, [], h=hud(gold=6)))
    assert second["settled"][0]["status"] == "picked_gold" and second["settled"][0]["goldDelta"] == 1
    assert state["flight"] is None and state["tracks"] == {}


def test_a_new_target_is_not_clicked_on_its_first_frame():
    state, first = advance(new_state(), obs(0, [orb(400, 300)]))
    assert first == dict(type="idle", settled=[]) or first["type"] == "idle"
    _, second = advance(state, obs(1, [orb(400, 300)]))
    assert second["type"] == "click"


def test_only_one_pickup_is_in_flight_across_targets():
    state, click = start_click(new_state(), 0, [orb(300, 200), orb(500, 200)])
    state, second = advance(state, obs(100, [orb(300, 200), orb(500, 200)]))
    assert second == dict(type="wait", reason="in_flight", settled=[])
    assert state["flight"]["track"] == click["track"]


def test_shadow_class_never_dispatches_or_takes_the_slot():
    state, _ = advance(new_state(), obs(0, [orb(300, 200, "gold", dispatchable=False)]))
    state, decision = advance(state, obs(1, [orb(300, 200, "gold", dispatchable=False)]))
    assert decision["type"] == "idle" and state["flight"] is None
    state, _ = advance(new_state(), obs(0, [orb(300, 200, "gold", False), orb(500, 200)]))
    _, decision = advance(state, obs(1, [orb(300, 200, "gold", False), orb(500, 200)]))
    assert decision["type"] == "click" and decision["point"] == [500, 200]


@pytest.mark.parametrize("separation, expect_click", [(4, False), (8, False), (12, False), (16, True), (40, True)])
def test_orbs_within_identity_radius_form_a_cluster_and_get_no_click(separation, expect_click):
    pair = [orb(300, 200), orb(300 + separation, 200)]
    state, _ = advance(new_state(), obs(0, pair))
    _, decision = advance(state, obs(1, pair))
    assert (decision["type"] == "click") is expect_click


def test_removed_orb_resolves_lost_and_neighbour_gets_no_receipt():
    pair = [orb(300, 200), orb(320, 200)]
    state, click = start_click(new_state(), 0, pair)
    survivor = [orb(320, 200)] if click["point"] == [300, 200] else [orb(300, 200)]
    state, _ = advance(state, obs(100, survivor))
    state, _ = advance(state, obs(2000, survivor))
    state, decision = advance(state, obs(3100, survivor))
    settled = decision["settled"]
    assert settled and settled[0]["status"] == "target_disappeared"
    assert all(event["status"] != "picked_gold" for event in settled)
    assert all(track["point"] != click["point"] for track in state["tracks"].values())


def test_unclear_frames_do_not_age_or_count_as_no_effect_before_twice_the_window():
    state, _ = start_click(new_state(), 0, [orb(400, 300)])
    for t in range(100, 6000, 500):
        state, decision = advance(state, obs(t, [], view="unclear"))
        assert decision["reason"] == "view_unclear" and decision["settled"] == []
    assert state["flight"] is not None
    assert all(track["attempts"] == 0 for track in state["tracks"].values())
    state, decision = advance(state, obs(6100, [], view="unclear"))
    assert decision["settled"][0]["status"] == "uncertain_timeout"
    assert all(track["attempts"] == 0 for track in state["tracks"].values())


def test_view_loss_takes_precedence_over_target_loss_at_deadline():
    state, _ = start_click(new_state(), 0, [orb(400, 300)])
    state, decision = advance(state, obs(3500, [], view="unclear"))
    assert decision["reason"] == "view_unclear" and decision["settled"] == [] and state["flight"] is not None
    state, decision = advance(state, obs(3600, []))
    assert decision["settled"] == [] and state["flight"] is not None
    state, decision = advance(state, obs(3700, []))
    assert decision["settled"][0]["status"] == "target_disappeared"


def test_still_visible_at_deadline_is_no_effect_and_relocates_within_limit():
    state, _ = start_click(new_state(), 0, [orb(700, 400)])
    for t in (1000, 2000):
        state, _ = advance(state, obs(t, [orb(700, 400)]))
    state, decision = advance(state, obs(3100, [orb(700, 400)]))
    assert decision["settled"][0]["status"] == "no_observed_effect" and decision["reason"] == "settled"
    state, decision = advance(state, obs(3200, [orb(700, 400)]))
    assert decision["type"] == "click" and decision["attempt"] == 1
    assert decision["point"] == [700, 400 + RELOCATIONS[1][1]]


def test_relocation_is_capped_at_three_attempts_then_retires():
    state, click = start_click(new_state(), 0, [orb(700, 400)])
    assert click["attempt"] == 0
    sent = 1
    attempts = [click["attempt"]]
    for _ in range(2):
        state, _ = advance(state, obs(sent + 1000, [orb(700, 400)]))
        state, _ = advance(state, obs(sent + 2000, [orb(700, 400)]))
        state, decision = advance(state, obs(sent + 3100, [orb(700, 400)]))
        assert decision["settled"][0]["status"] == "no_observed_effect"
        sent += 3200
        state, decision = advance(state, obs(sent, [orb(700, 400)]))
        attempts.append(decision["attempt"])
        state, _ = advance(state, obs(sent + 1, [orb(700, 400)]), receipts=[{"track": decision["track"], "t": sent + 1}])
    assert attempts == [0, 1, 2]
    state, _ = advance(state, obs(sent + 1000, [orb(700, 400)]))
    state, _ = advance(state, obs(sent + 2000, [orb(700, 400)]))
    state, decision = advance(state, obs(sent + 3100, [orb(700, 400)]))
    assert decision["settled"][0]["status"] == "no_effect_exhausted"
    assert state["tracks"] == {}


def test_relocated_point_outside_the_bounds_is_not_clicked():
    state = new_state()
    state["tracks"]["t1"] = dict(id="t1", kind="blue", point=[1300, 650], dispatchable=True, first=0, seen=0,
                                 last_pick=None, attempts=2, skips=0, visible=2, absent=0, ambiguous=False)
    state["next"] = 2
    _, decision = advance(state, obs(10, [orb(1300, 650)]))
    assert decision["type"] == "idle"


def test_unacknowledged_dispatch_does_not_count_as_no_effect():
    state, decision = advance(new_state(), obs(0, [orb(400, 300)]))
    state, decision = advance(state, obs(1, [orb(400, 300)]))
    assert decision["type"] == "click"
    for t in (1000, 2000):
        state, _ = advance(state, obs(t, [orb(400, 300)]))
    state, decision = advance(state, obs(3100, [orb(400, 300)]))
    assert decision["settled"][0]["status"] == "dispatch_unacknowledged"
    assert state["tracks"]["t1"]["attempts"] == 0


def test_tombstone_blocks_rediscovery_until_it_expires():
    state, _ = start_click(new_state(), 0, [orb(400, 300)])
    state, _ = advance(state, obs(100, [], h=hud(gold=6)))
    state, decision = advance(state, obs(200, [], h=hud(gold=6)))
    assert decision["settled"][0]["status"] == "picked_gold"
    state, decision = advance(state, obs(300, [orb(400, 300)]))
    state, decision = advance(state, obs(400, [orb(400, 300)]))
    assert decision["type"] == "idle" and state["tracks"] == {}
    state, _ = advance(state, obs(4500, [orb(400, 300)]))
    _, decision = advance(state, obs(4600, [orb(400, 300)]))
    assert decision["type"] == "click"


def test_low_weight_target_is_served_after_at_most_the_other_targets():
    blue = orb(200, 200)
    golds = [orb(400 + 120 * i, 300, "gold") for i in range(4)]
    present = [blue, *golds]
    state = new_state({"max_skips": 2})
    state, _ = advance(state, obs(0, present))
    t, picks = 1, []
    for _ in range(len(golds) + 1):
        state, decision = advance(state, obs(t, present))
        assert decision["type"] == "click", decision
        picks.append(decision["point"])
        present = [item for item in present if item["point"] != decision["point"]]
        state, _ = advance(state, obs(t + 1, present), receipts=[{"track": decision["track"], "t": t + 1}])
        state, _ = advance(state, obs(t + 100, present, h=hud(gold=6)))
        state, decision = advance(state, obs(t + 200, present, h=hud(gold=6)))
        assert decision["settled"][0]["status"] == "picked_gold", decision
        t += 300
    # The low-weight target waits behind the golds that also reached the skip limit: at most the other targets.
    assert [200, 200] in picks and picks.index([200, 200]) <= len(golds), picks


def test_loose_coin_gold_is_observed_but_not_verified_as_reward():
    state, _ = start_click(new_state(), 0, [orb(400, 300, "loose_coin")])
    state, _ = advance(state, obs(100, [], h=hud(gold=6)))
    state, decision = advance(state, obs(200, [], h=hud(gold=6)))
    event = decision["settled"][0]
    assert event["status"] == "gold_source_unverified" and event["goldObservedDelta"] == 1
    assert "goldDelta" not in event


def test_inventory_slot_needs_exactly_one_new_stable_slot():
    state, _ = start_click(new_state(), 0, [orb(400, 300)], inventory=(1, 2))
    state, _ = advance(state, obs(100, [], inventory=(1, 2, 3)))
    state, decision = advance(state, obs(200, [], inventory=(1, 2, 3)))
    event = decision["settled"][0]
    assert event["status"] == "picked_inventory" and event["inventorySlotAdded"] == 3


def test_inventory_with_two_new_slots_is_not_a_pickup():
    state, _ = start_click(new_state(), 0, [orb(400, 300)], inventory=(1, 2))
    state, _ = advance(state, obs(100, [], inventory=(1, 2, 3, 4)))
    state, decision = advance(state, obs(200, [], inventory=(1, 2, 3, 4)))
    assert decision["settled"] == [] and state["flight"] is not None


def test_round_change_clears_tracks_and_settles_the_flight_as_ambiguous():
    state, _ = start_click(new_state(), 0, [orb(400, 300)])
    state, decision = advance(state, obs(100, [orb(400, 300)], same_round=False))
    assert decision["reason"] == "round_changed" and state["tracks"] == {} and state["flight"] is None
    assert state["log"][-1]["status"] == "ambiguous_round"


def test_missing_hud_baseline_blocks_dispatch():
    state, _ = advance(new_state(), obs(0, [orb(400, 300)], h={"hudDetected": False}))
    _, decision = advance(state, obs(1, [orb(400, 300)], h={"hudDetected": False}))
    assert decision == dict(type="wait", reason="no_hud_baseline", settled=[])


def test_time_must_not_go_backwards():
    state, _ = advance(new_state(), obs(100, []))
    with pytest.raises(ValueError):
        advance(state, obs(50, []))


def make_registry():
    reference = Image.new("RGB", (320, 180), (0, 0, 0))
    ImageDraw.Draw(reference).ellipse((152, 82, 168, 98), fill=(0, 255, 255))
    template = LootTemplate(reference, (144, 74, 177, 107), (20, 20, 300, 160), kind="blue")
    return LootRegistry([(template, True)])


def frame_with(orbs):
    image = Image.new("RGB", (320, 180), (0, 0, 0))
    draw = ImageDraw.Draw(image)
    for x, y in orbs:
        draw.ellipse((x - 8, y - 8, x + 8, y + 8), fill=(0, 255, 255))
    return image


def test_enumeration_finds_one_orb_once_at_its_centre():
    found = enumerate_candidates(make_registry(), frame_with([(100, 90)]))
    assert len(found) == 1 and found[0]["kind"] == "blue" and found[0]["dispatchable"] is True
    assert abs(found[0]["point"][0] - 100) <= 1 and abs(found[0]["point"][1] - 90) <= 1


def test_enumeration_reports_unclear_for_a_wrong_size_frame():
    assert enumerate_candidates(make_registry(), Image.new("RGB", (640, 360))) is None


def test_observation_record_carries_view_and_candidates():
    record = observation(make_registry(), frame_with([(100, 90)]), hud(), t=5)
    assert record["view"] == "clear" and len(record["candidates"]) == 1 and record["t"] == 5
    unclear = observation(make_registry(), Image.new("RGB", (640, 360)), hud(), t=6)
    assert unclear["view"] == "unclear" and unclear["candidates"] == []


def test_relocation_onto_another_item_is_refused_and_the_target_retires():
    state = new_state()
    state["tracks"]["t1"] = dict(id="t1", kind="blue", point=[700, 400], dispatchable=True, first=0, seen=0,
                                 last_pick=None, attempts=1, skips=0, visible=2, absent=0, ambiguous=False)
    state["next"] = 2
    state, decision = advance(state, obs(10, [orb(700, 400), orb(700, 424, "gold", dispatchable=False)]))
    assert decision["type"] == "idle"
    assert "t1" not in state["tracks"] and state["tombs"]
    assert state["log"][-1]["retired"] == "relocation_blocked"
