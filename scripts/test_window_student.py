from pathlib import Path
import importlib.util
import sys
from types import SimpleNamespace

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"tft-sim/scripts"))
from replay_hud_purchase import ShopObserver

spec = importlib.util.spec_from_file_location("window_student", ROOT/"scripts/window-student.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_change_after_second_decision_invalidates_click_and_allows_retry():
    before = Image.new("RGB", (1280,720))
    after = before.copy()
    ImageDraw.Draw(after).rectangle((400,630,430,660), fill="red")
    capture = SimpleNamespace(read=lambda: after)
    decision = dict(proposal="buy_1", boardCandidates=0, benchCandidates=0)
    hud = dict(resolution=[1280,720],shopSlots=[{"id":"yunara","price":1}]*5,
               gold=5,level=4,xp={"current":2},rerollPrice=2)
    observer = ShopObserver([[.3,.96,.36,.99]]*5)
    def verify():
        return module.verify_planning_frame(capture, before, decision)
    observer.feed(0,hud,decision,verify)
    assert observer.feed(1,hud,decision,verify)["reason"] == "hud_changed_during_ocr"
    assert observer.pending is None
    capture.read = lambda: before
    assert observer.feed(2,hud,decision,verify)["status"] == "planned"
    assert observer.feed(3,hud,decision,verify)["status"] == "unchanged_plan"

def test_visual_refresh_compares_shop_identity_even_when_action_index_is_unchanged():
    from unittest.mock import patch
    frame = Image.new("RGB", (1280,720))
    decision = dict(proposal="buy_1", boardCandidates=4, benchCandidates=3)
    hud = dict(set=19,hudDetected=True,shopSlots=[{"id":"yunara","price":1}]*5,gold=5,level=4,
               xp={"current":2,"needed":10},xpPrice=4,rerollPrice=2)
    with patch("propose_hud_image.frame_proposal", return_value=decision):
        assert module.verify_changed_hud(frame,hud,decision,lambda _: hud,{}) is None
        changed = dict(hud,shopSlots=[{"id":"varus","price":1}]+hud["shopSlots"][1:])
        assert module.verify_changed_hud(frame,hud,decision,lambda _: changed,{}) == "hud_changed_during_ocr"
    with patch("propose_hud_image.frame_proposal", return_value=dict(decision,benchCandidates=4)):
        assert module.verify_changed_hud(frame,hud,decision,lambda _: hud,{}) == "roster_changed_during_ocr"

def test_context_change_blocks_refresh_with_identical_shop():
    before = Image.new("RGB", (1280, 720))
    draw = ImageDraw.Draw(before)
    draw.point((30, 30), fill="white")
    draw.point((42, 42), fill="white")
    anchors = module.PlanningAnchors(before, (28,28,34,34), (40,40,48,48))
    assert anchors.check(before) is None
    for point, reason in [((30,30), "view_unverified"), ((42,42), "phase_unverified")]:
        after = before.copy()
        ImageDraw.Draw(after).point(point, fill="black")
        assert anchors.check(after) == reason
        capture = SimpleNamespace(read=lambda: after)
        assert module.verify_planning_frame(capture, before, {}, context=anchors.check) == reason

def test_field_ordinal_resolves_sparse_bench_and_rechecks_empty_cell():
    from tft_local_vision.inspection_layout import robin_inspection_layout
    frame = Image.new("RGB", (1280,720))
    draw = ImageDraw.Draw(frame)
    draw.point((500,350), fill="gray")
    for x in (354,918):
        draw.rectangle((x-20,480,x+20,482), fill="lime")
    destination = module.FieldDestination(frame, (480,330,520,370))
    decision = dict(proposal="field_2", rosterTargets=sorted(robin_inspection_layout(frame)["targets"]))
    result = destination.plan(frame,decision)
    assert result["gesture"]["target"] == "bench:8"
    assert result["gesture"]["events"][-1]["at"] == [500,350]
    assert result["gesture"]["executed"] is False
    draw.point((499,350), fill="red")
    assert destination.plan(frame,decision)["reason"] == "empty_hex_unverified"

def test_field_outcome_requires_source_loss_and_one_new_bar_in_destination():
    from tft_local_vision.inspection_layout import robin_inspection_layout
    frame = Image.new("RGB", (1280,720))
    draw = ImageDraw.Draw(frame)
    draw.point((500,350), fill="gray")
    draw.rectangle((898,480,938,482), fill="lime")
    destination = module.FieldDestination(frame,(480,330,520,370))
    before = sorted(robin_inspection_layout(frame)["targets"])
    assert module.field_outcome(frame,before,"bench:8",destination)["status"] == "unchanged_roster"
    draw.rectangle((898,480,938,482), fill="black")
    draw.rectangle((480,315,520,317), fill="lime")
    match = module.field_outcome(frame,before,"bench:8",destination)
    assert (match["status"],match["observedPoint"],match["unitIdentityVerified"]) == ("matches_proposal",[500,350],False)
    draw.rectangle((360,315,400,317), fill="lime")
    assert module.field_outcome(frame,before,"bench:8",destination)["status"] == "unknown"
