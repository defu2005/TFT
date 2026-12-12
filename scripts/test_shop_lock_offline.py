"""Rendered shop lock, checkpoint policy, tabletop effect, and HUD receipts only."""
from dataclasses import replace
import os
from pathlib import Path
import sys

import numpy as np
from PIL import ImageDraw
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"tft-sim/scripts"))
sys.path.insert(0, str(ROOT/"tools/windows-coach"))
from repro_hud_student import render_synthetic_robin_frame
from tft_local_vision.inspection_layout import BenchVacancy
from player_model import MATCH_SCENARIO, apply_action, initial_state, snapshot
from shop_lock_offline import LockCalibration, LockFrame, LockAttempt, retention_request


BOX = (1520, 880, 1560, 920)


def screen(locked, offers=("Jade", "Flint", "Topaz"), gold=0, t=100, round_id="2-1",
           *, roster=(0, 1), board=4, price=1):
    image = render_synthetic_robin_frame(board, list(roster))
    draw = ImageDraw.Draw(image)
    draw.rectangle((1520, 880, 1559, 919), fill=(32, 44, 60))
    if locked is not None:
        color = "orange" if locked else "white"
        draw.arc((1530, 885, 1549, 907), 180, 360 if locked else 300, fill=color, width=4)
        draw.rectangle((1526, 897, 1553, 913), fill=color)
    hud = dict(set=19, hudDetected=True, hp=80, level=4, gold=gold,
               xp={"current": 2, "needed": 10}, xpPrice=4, rerollPrice=2,
               shopSlots=[dict(id=name, price=price) if name else {"kind": "empty"} for name in offers]
                         + [{"kind": "empty"}]*2)
    return LockFrame(t, round_id, True, "chuan_bi", hud, image)


@pytest.fixture
def calibration():
    return LockCalibration(screen(False).image, screen(True).image, BOX)


@pytest.fixture
def policy():
    w, v = np.zeros((14, 32)), np.zeros((32, 26))
    w[0, 0] = v[0, 3] = 1
    return dict(w=w, v=v), BenchVacancy(render_synthetic_robin_frame(0, []))


@pytest.mark.parametrize("pinned", [False, True])
def test_lock_rule_and_tabletop_preserve_target_through_round_then_release(calibration, policy, pinned):
    from repro_hud_student import load_and_verify_checkpoint
    from propose_hud_image import frame_proposal
    from replay_hud_purchase import compare_purchase
    if pinned:
        if not os.getenv("TFT_HUD_CHECKPOINT"):
            pytest.skip("set TFT_HUD_CHECKPOINT for the pinned project checkpoint")
        policy = (load_and_verify_checkpoint(
            Path(os.environ["TFT_HUD_CHECKPOINT"]),
            expected_sha256="b5c6ff237932ccdfc113b76deeab458cefbfc65efc6f4daba9e6e28caf8a20aa")[0],
                  policy[1])
    state = initial_state(MATCH_SCENARIO)
    state["gold"] = 1
    def observe(t):
        visible = snapshot(state, MATCH_SCENARIO)
        assert visible["phase"] == "planning"
        cells = visible["visibleCells"]
        frame = screen(visible["shopLocked"], visible["offers"], visible["gold"], t, str(visible["round"]),
                       roster=[int(slot[1:])-1 for slot in cells if slot.startswith("B")],
                       board=sum(slot.startswith("P") for slot in cells), price=2)
        frame.hud.update(level=visible["level"], xp=dict(current=visible["xp"], needed=8))
        return frame

    first = observe(100)
    request = retention_request(first, *policy)
    assert request.locked and request.slot == 2 and request.unit == "Flint"
    assert first.hud["gold"] == 1 and first.hud["shopSlots"][1]["price"] == 2
    for i in range(2):
        t = 100+500*i
        before = observe(t)
        if i:
            request = retention_request(before, *policy, held=held)
            assert not request.locked
        attempt = LockAttempt(calibration, request, policy[1])
        action = attempt.plan(before, observe(t+10), now_ms=t+11)
        assert action["decisionSource"] == "shop_retention_rule"
        gesture = action["gesture"]
        assert gesture["action"] == "toggle-lock" and not gesture["executed"]
        assert [e["at"] for e in gesture["events"]] == [[1540, 900]]*2
        assert attempt.plan(before, observe(t+12), now_ms=t+13)["status"] == "blocked"
        apply_action(state, "lock", {"board": "home"}, MATCH_SCENARIO)
        attempt.dispatched(t+20)
        assert attempt.observe(observe(t+25))["status"] == "waiting"
        result = attempt.observe(observe(t+30))
        assert result["status"] == "matches_proposal" and result["locked"] is (i == 0)
        assert attempt.plan(before, observe(t+50), now_ms=t+51)["status"] == "blocked"
        if not i:
            held = attempt.confirmed_hold
            assert held.unit == request.unit and held.slot == request.slot
            for _ in range(2):
                apply_action(state, "wait", {"board": "home"}, MATCH_SCENARIO)
            assert state["round"] == 2 and state["offers"][1] == "Flint"
            assert state["phase"] == "choice"
            for category, option in (("augment", "coin"), ("armory", "gear")):
                apply_action(state, "choice", {"board": "home", "category": category,
                                               "choice": option}, MATCH_SCENARIO)
    assert not state["shopLocked"]
    # The retained slot must still be selected by the actual policy after unlocking.
    before = observe(700)
    choice = frame_proposal(before.image, before.hud, policy[0], bench_vacancy=policy[1])
    assert choice["proposal"] == "buy_2"
    apply_action(state, "buy", {"board": "home", "slot": request.slot}, MATCH_SCENARIO)
    after = observe(750)
    receipt = compare_purchase("shop:2", before.hud, after.hud)
    assert receipt["status"] == "matches_proposal" and receipt["observedUnit"] == held.unit
    assert state["cells"]["B2"].startswith("Flint-")


@pytest.mark.parametrize("change", ["same", "future", "old", "other", "phase", "round", "switched",
                                    "hidden", "already", "price", "gold", "resolution", "roster", "floor"])
def test_no_toggle_with_ambiguous_or_stale_context(calibration, policy, change):
    first, last = screen(False), screen(False, t=110)
    request = retention_request(first, *policy)
    now = 120
    if change == "same": last = first
    if change == "future": now = 109
    if change == "old": now = 361
    if change == "other": last = replace(last, home=False)
    if change == "phase": last = replace(last, phase="combat")
    if change == "round": last = replace(last, round_id="2-2")
    if change == "switched": last = screen(True, t=110)
    if change == "hidden": last = screen(None, t=110)
    if change == "already": first, last = screen(True), screen(True, t=110)
    if change == "price": last.hud["shopSlots"][2]["price"] = 2
    if change == "gold": last.hud["gold"] = 1
    if change == "resolution": last = replace(last, image=last.image.resize((1280, 720)))
    if change == "roster": ImageDraw.Draw(last.image).rectangle((420, 335, 500, 350), fill="black")
    if change == "floor":
        blocked = render_synthetic_robin_frame(4, [0, 1], bench_floor_occupied=True)
        last.image.paste(blocked.crop((0, 733, 1920, 816)), (0, 733))
    result = LockAttempt(calibration, request, policy[1]).plan(first, last, now_ms=now)
    assert "gesture" not in result
    if change == "already":
        assert result["status"] == "already_satisfied"


def test_missing_receipt_never_rearms_toggle_and_nonconsecutive_evidence_does_not_count(calibration, policy):
    request = retention_request(screen(False), *policy)
    attempt = LockAttempt(calibration, request, policy[1])
    attempt.plan(screen(False), screen(False, t=110), now_ms=115)
    assert attempt.observe(screen(True, t=118))["status"] == "waiting"
    attempt.dispatched(120)
    for t, state in [(120, True), (130, True), (130, True), (140, None), (150, True), (160, False)]:
        assert attempt.observe(screen(state, t=t))["status"] == "waiting"
    assert attempt.observe(screen(True, t=3120))["status"] == "unknown"
    assert attempt.confirmed_hold is None
    assert attempt.plan(screen(False), screen(False, t=110), now_ms=115)["status"] == "blocked"


def test_lock_calibration_and_rule_fail_closed(calibration, policy):
    normal = screen(False)
    with pytest.raises(ValueError):
        LockCalibration(normal.image, normal.image, BOX)
    assert calibration.read(screen(None).image) is None
    assert retention_request(screen(False, gold=1), *policy) is None
    assert retention_request(screen(True, gold=1, t=200), *policy,
                             held=retention_request(normal, *policy)) is None
    assert retention_request(replace(normal, home=None), *policy) is None
    assert retention_request(normal, policy[0], None) is None
    normal.hud["shopSlots"][0]["price"] = None
    assert retention_request(normal, *policy) is None


def test_dispatch_must_be_after_planning_and_within_age_of_verified_image(calibration, policy):
    request = retention_request(screen(False), *policy)
    for sent in (119, 361):
        attempt = LockAttempt(calibration, request, policy[1])
        assert attempt.plan(screen(False), screen(False, t=110), now_ms=120)["status"] == "planned"
        with pytest.raises(ValueError):
            attempt.dispatched(sent)
        assert attempt.observe(screen(True, t=400))["status"] == "closed"


def test_missing_dispatch_and_inconsistent_target_stop_without_a_retry(calibration, policy):
    request = retention_request(screen(False), *policy)
    invalid = LockAttempt(calibration, replace(request, slot=3), policy[1])
    assert "gesture" not in invalid.plan(screen(False), screen(False, t=110), now_ms=115)
    attempt = LockAttempt(calibration, request, policy[1])
    attempt.plan(screen(False), screen(False, t=110), now_ms=115)
    assert attempt.observe(screen(True, t=3115)) == {"status": "unknown", "reason": "lock_dispatch_missing"}
    assert attempt.confirmed_hold is None
    assert attempt.plan(screen(False), screen(False, t=110), now_ms=115)["status"] == "blocked"
