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


def test_bench_vacancy_requires_empty_pixels_even_without_health_bars():
    import numpy as np
    from propose_hud_image import frame_proposal
    from tft_local_vision.inspection_layout import BenchVacancy, robin_inspection_layout

    reference = Image.new("RGB", (1920, 1080), (24, 48, 65))
    draw = ImageDraw.Draw(reference)
    for center in (409, 530, 651, 772, 893, 1014, 1135, 1256, 1377):
        draw.rectangle((center - 12, 745, center + 12, 810), fill=(40, 71, 93))
    bench = BenchVacancy(reference)
    full_without_bars = reference.copy()
    draw = ImageDraw.Draw(full_without_bars)
    for center in (409, 530, 651, 772, 893, 1014, 1135, 1256, 1377):
        draw.rectangle((center - 18, 740, center + 18, 815), fill=(127, 90, 43))
    assert not robin_inspection_layout(full_without_bars)["targets"]
    assert bench.empty_slots(full_without_bars) == ()
    hud = {"set": 19, "hudDetected": True, "gold": 5, "level": 4, "hp": 100,
           "shopSlots": [{"id": "elise", "price": 1}]*5, "xp": {"current": 2}, "rerollPrice": 2}
    v = np.zeros((1, 26))
    v[0, 3] = 2
    model = {"w": np.ones((15, 1)), "v": v}
    assert frame_proposal(full_without_bars, hud, model)["proposal"] == "buy_1"
    assert frame_proposal(full_without_bars, hud, model, bench_vacancy=bench)["proposal"] == "hold"
    full_without_bars.paste(reference.crop((1346, 733, 1408, 816)), (1346, 733))
    assert bench.empty_slots(full_without_bars) == (8,)
    assert frame_proposal(full_without_bars, hud, model, bench_vacancy=bench)["proposal"] == "buy_1"


def test_failed_live_loot_suppression_expires_when_the_round_changes():
    frame = Image.new("RGB", (1920, 1080))
    ImageDraw.Draw(frame).rectangle((770, 10, 790, 20), fill="white")
    pending = module.PendingLoot(3, {"gold": 2, "level": 4, "xp": {}}, 10, (700, 380),
                                 round_crop=module.loot_round_crop(frame))
    pending.kind = "blue"
    candidate = {"point": (702, 382), "kind": "blue"}
    assert pending.matches_target(frame, candidate)
    assert not pending.matches_target(frame, {**candidate, "point": (820, 382)})
    assert not pending.matches_target(frame, {**candidate, "kind": "gold"})
    next_round = frame.copy()
    ImageDraw.Draw(next_round).rectangle((766, 8, 803, 20), fill="cyan")
    assert not pending.matches_target(next_round, candidate)


def test_live_walk_searches_around_each_loot_class_without_moving_receipt_target():
    for kind in ("blue", "white_gray", "gold", "prismatic", "component", "loose_coin"):
        candidate = {"kind": kind, "point": [700, 380]}
        assert [module.loot_walk_point(candidate, (1920, 1080), live_normal=True, attempt=i)
                for i in range(5)] == [[700, 380], [700, 404], [726, 392], [674, 392], None]
        assert candidate["point"] == [700, 380]
        assert module.loot_walk_point(candidate, (1920, 1080), live_normal=False, attempt=1) is None
    edge = {"kind": "blue", "point": [1320, 670]}
    assert module.loot_walk_point(edge, (1920, 1080), live_normal=True, attempt=1) is None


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
    draw.rectangle((511,158,570,192), outline="cyan", width=2)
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

def test_live_field_allows_small_lighting_shift_and_rejects_an_occupied_cell():
    from tft_local_vision.inspection_layout import robin_inspection_layout

    frame = Image.new("RGB", (1280, 720))
    draw = ImageDraw.Draw(frame)
    draw.rectangle((511, 158, 570, 192), outline="cyan", width=2)
    draw.rectangle((898, 480, 938, 482), fill="lime")
    box = (480, 330, 520, 370)
    draw.rectangle((480, 330, 519, 369), fill=(35, 45, 75))
    draw.polygon([(480, 355), (515, 330), (519, 368)], fill=(65, 85, 110))
    plus_one = frame.copy()
    plus_one.paste(frame.crop(box).point(lambda v: min(255, v + 1)), box[:2])
    live = module.FieldDestination(frame, box, allow_lighting_shift=True)
    strict = module.FieldDestination(frame, box)
    decision = dict(proposal="field_1", rosterTargets=sorted(robin_inspection_layout(frame)["targets"]))

    assert strict.plan(plus_one, decision)["reason"] == "empty_hex_unverified"
    assert live.plan(plus_one, decision)["status"] == "planned"
    occupied = plus_one.copy()
    ImageDraw.Draw(occupied).rectangle((480, 315, 520, 317), fill="lime")
    assert live.plan(occupied, decision)["reason"] == "empty_hex_unverified"


def test_field_refresh_uses_new_bench_point_and_rejects_a_changed_hud():
    checked = Image.new("RGB", (1280, 720))
    profile = {"gold": [.5, .8, .55, .85], "level": [.15, .8, .2, .85],
               "shop": [[.3, .95, .35, .99]], "shop_price": [[.35, .95, .38, .99]]}

    def plan(source):
        return {"status": "planned", "gesture": {
            "target": "bench:1", "events": [{"at": source}, {"at": [500, 350]}],
        }}

    initial = plan([354, 510])
    destination = SimpleNamespace(box=(480, 330, 520, 370), plan=lambda *_: plan([357, 512]))
    verify = lambda fresh: module.verify_field_refresh(fresh, checked, initial, destination, {}, profile, lambda _: None)
    assert verify(checked)["gesture"]["events"][0]["at"] == [357, 512]
    changed = checked.copy()
    ImageDraw.Draw(changed).point((660, 595), fill="white")
    assert verify(changed)["reason"] == "field_hud_changed"
    destination.plan = lambda *_: plan([375, 512])
    assert verify(checked)["reason"] == "field_endpoints_changed"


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

def test_live_field_no_effect_requires_stable_unchanged_roster_at_deadline(monkeypatch):
    frame = Image.new("RGB", (1280, 720))
    current = {"status": "unchanged_roster"}
    monkeypatch.setattr(module, "field_outcome", lambda *_: dict(current))
    pending = module.PendingField(4, ["bench:0"], "bench:0", 0)
    assert pending.observe(frame, None, .5, 1500, allow_no_effect=True)["status"] == "waiting"
    assert pending.observe(frame, None, 1.3, 1500, allow_no_effect=True)["status"] == "waiting"
    assert pending.observe(frame, None, 1.6, 1500, allow_no_effect=True)["status"] == "no_observed_effect"
    current["status"] = "source_disappeared"
    assert pending.observe(frame, None, 1.7, 1500, allow_no_effect=True)["status"] == "unknown"


def test_delayed_field_feedback_handles_animation_and_expires_late_match():
    frame = Image.new("RGB", (1280,720))
    draw = ImageDraw.Draw(frame)
    draw.point((500,350), fill="gray")
    draw.rectangle((898,480,938,482), fill="lime")
    destination = module.FieldDestination(frame,(480,330,520,370))
    pending = module.PendingField(2,["bench:8"],"bench:8",10.0)
    assert pending.observe(frame,destination,10.1,1500)["status"] == "waiting"
    draw.rectangle((898,480,938,482), fill="black")
    assert pending.observe(frame,destination,10.2,1500)["observation"] == "source_disappeared"
    draw.rectangle((480,315,520,317), fill="lime")
    assert pending.observe(frame,destination,10.3,1500)["observation"] == "landing_needs_corroboration"
    assert pending.observe(frame,destination,10.4,1500)["status"] == "matches_proposal"
    result = pending.observe(frame,destination,11.5,1500)
    assert (result["reason"],result["plannedAt"]) == ("field_feedback_timeout",2)

def test_live_ocr_reopens_worker_without_reusing_failed_result(monkeypatch):
    from contextlib import contextmanager

    instances = []
    closed = []

    @contextmanager
    def worker(_):
        number = len(instances)
        instances.append(number)

        def read(image, *, deadline=None):
            if number == 0:
                raise module.OcrTimeout
            return {"gold": 8}

        try:
            yield read
        finally:
            closed.append(number)

    monkeypatch.setattr(module, "open_reader", worker)
    with module.live_reader(None, True) as read:
        assert read(None) == {"scanError": "ocr_timeout"}
        assert closed == [0]
        assert read(None) == {"gold": 8}
    assert instances == closed == [0, 1]


def test_recovery_requires_two_consecutive_frames_and_a_changed_state():
    gate = module.LiveRecovery()
    before = (9, 6, 2, ("gnar", "", "elise", "kayn", "neeko"), 2)
    after = (8, 6, 2, ("", "", "elise", "kayn", "neeko"), 2)
    gate.begin("missing_receipt", before)
    assert not gate.observe(before)
    assert not gate.observe(before)
    unread = (9, 6, 2, (None, "", "elise", "kayn", "neeko"), None)
    assert not gate.observe(unread)
    assert not gate.observe(unread)
    assert not gate.observe(after)
    assert not gate.observe(None)
    assert not gate.observe(after)
    assert gate.observe(after)


def test_visible_augment_fallback_distinguishes_panel_closure_from_selected_badge():
    hud = {"augmentChoices": [
        {"slot": 1, "title": "Component Buffet"},
        {"slot": 2, "title": None},
        {"slot": 3, "title": "Item Grab Bag"},
    ]}
    assert module.visible_augment_menu(hud) == ("Component Buffet", None, "Item Grab Bag")
    pending = module.PendingAugment(4, None, 9)
    assert pending.observe(None, False)["status"] == "waiting"
    assert pending.observe(None, True)["status"] == "waiting"
    assert pending.observe(None, True) == {"status": "panel_resolved", "plannedAt": 4, "badgeMatched": False}
    hud["augmentChoices"][2]["title"] = None
    assert module.visible_augment_menu(hud) is None


def test_window_loop_emits_one_drag_while_waiting_for_visual_feedback(tmp_path, monkeypatch, capsys):
    import json
    from contextlib import nullcontext
    import numpy as np

    frame = Image.new("RGB", (1280,720))
    draw = ImageDraw.Draw(frame)
    draw.rectangle((511,158,570,192), outline="cyan", width=2)
    for point in ((20,20),(40,40),(500,350)):
        draw.point(point,fill="gray")
    draw.rectangle((898,480,938,482),fill="lime")
    transit = frame.copy()
    ImageDraw.Draw(transit).rectangle((898,480,938,482),fill="black")
    landed = transit.copy()
    ImageDraw.Draw(landed).rectangle((480,315,520,317),fill="lime")
    reference = tmp_path/"ref.png"
    frame.save(reference)
    checkpoint = tmp_path/"student.npz"
    w = np.zeros((15,32))
    v = np.zeros((32,26))
    w[0,0] = v[0,17] = 1
    np.savez(checkpoint,w=w,v=v)
    frames = iter([frame,frame,frame,transit,landed,landed])
    capture = SimpleNamespace(hwnd=1,pid=2,read=lambda:next(frames),same_window=lambda:True)
    monkeypatch.setattr(module.runpy,"run_path",lambda _: {"WindowCapture":lambda *_:capture})
    hud = dict(set=19,hudDetected=True,rerollPrice=2,gold=0,level=3,xp={"current":0},
               hp=100,shopSlots=[{"id":"yunara","price":1}]*5)
    monkeypatch.setattr(module,"open_reader",lambda _:nullcontext(lambda _: dict(hud)))
    monkeypatch.setattr(sys,"argv",["window-student","--window-handle","1","--checkpoint",str(checkpoint),
        "--samples","5","--self-planning","--planning-reference",str(reference),"--view-box","18","18","23","23",
        "--phase-box","38","38","43","43","--empty-hex-box","480","330","520","370",
        "--max-refresh-age-ms","20000","--field-feedback-ms","20000"])
    module.main()
    records = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [row["fieldOutcome"]["status"] for row in records[1:]] == ["waiting","waiting","waiting","matches_proposal"]
    assert sum("fieldPlan" in row for row in records) == 1
    assert all("shopPlan" not in row for row in records[1:])

def test_session_retains_last_frame_before_window_loss_without_inferring_placement(tmp_path):
    import json
    import hashlib
    output = tmp_path/"session"
    evidence = module.SessionEvidence(output,"checkpoint")
    for i in range(30):
        evidence.observe(Image.new("RGB",(10,10),(i,0,0)),{"frame":i},i*0.3)
    evidence.observe(None,{"frame":30,"missing":"window_lost"},9)
    evidence.finish("window_lost")
    summary = json.loads((output/"summary.json").read_text())
    assert summary["placement"] is None and summary["stopReason"] == "window_lost"
    assert len(summary["finalFrames"]) == 12
    final = summary["finalFrames"][-1]
    assert final["frame"] == 29
    assert hashlib.sha256((output/final["file"]).read_bytes()).hexdigest() == final["sha256"]
    assert len((output/"events.jsonl").read_text().splitlines()) == 31

def test_correlated_planning_anchors_require_both_cues_from_one_reference():
    first = Image.new("RGB",(40,20))
    second = first.copy()
    for x in (0,20):
        ImageDraw.Draw(first).rectangle((x,0,x+8,19),fill="white")
        ImageDraw.Draw(second).rectangle((x,0,x+19,8),fill="white")
    refs = module.PlanningReferences([
        module.PlanningAnchors(frame,(0,0,20,20),(20,0,40,20),.85)
        for frame in (first,second)])
    dimmed = first.point(lambda value: value//2)
    assert refs.check(dimmed) is None
    assert refs.check(Image.new("RGB",(40,20))) == "view_unverified"
    dimmed.paste(second.crop((20,0,40,20)),(20,0))
    assert refs.check(dimmed) == "phase_unverified"

def test_field_rechecks_capacity_when_bench_and_destination_stay_unchanged():
    frame = Image.new("RGB", (1280,720))
    draw = ImageDraw.Draw(frame)
    draw.point((500,350), fill="gray")
    draw.rectangle((898,480,938,482), fill="lime")
    destination = module.FieldDestination(frame,(480,330,520,370))
    decision = dict(proposal="field_1",rosterTargets=["bench:8"])
    draw.rectangle((511,158,570,192), outline="cyan", width=2)
    assert destination.plan(frame,decision)["status"] == "planned"
    draw.rectangle((511,158,570,192), fill="black")
    assert destination.plan(frame,decision)["reason"] == "board_capacity_unverified"

def test_local_dispatch_checks_window_ownership_before_sending_events():
    import os
    import pytest
    sent = []
    widget = SimpleNamespace(winfo_id=lambda:12, event_generate=lambda event,**pos:sent.append((event,pos)),
                             update_idletasks=lambda:None)
    capture = SimpleNamespace(hwnd=12,pid=os.getpid()+1,same_window=lambda:True)
    plan = {"gesture":{"action":"buy","executed":False,"events":[
        {"event":"down","at":[400,700]}, {"event":"up","at":[400,700]}]}}
    with pytest.raises(RuntimeError):
        module.dispatch_local(widget,capture,plan)
    assert not sent and not plan["gesture"]["executed"]
    capture.pid = os.getpid()
    module.dispatch_local(widget,capture,plan)
    assert [event for event,_ in sent] == ["<ButtonPress-1>","<ButtonRelease-1>"]
    assert plan["gesture"]["executed"]

def test_ocr_deadline_bounds_both_blocked_pipe_directions(monkeypatch):
    import subprocess
    import time
    import pytest

    popen = subprocess.Popen
    monkeypatch.setattr(subprocess, "Popen", lambda *args, **kwargs:
                        popen(*args, stderr=subprocess.DEVNULL, **kwargs))
    commands = (
        "import time; time.sleep(30)",
        "import sys, struct, time; pipe = sys.stdin.buffer; "
        "pipe.read(struct.unpack('!I', pipe.read(4))[0]); time.sleep(30)",
    )
    image = Image.new("RGB", (1024, 768))
    for command in commands:
        started = time.perf_counter()
        with module.ocr_process([sys.executable, "-c", command]) as read:
            with pytest.raises(module.OcrTimeout):
                read(image, deadline=started + 0.5)
            with pytest.raises(module.OcrTimeout):
                read(image)
        assert time.perf_counter() - started < 4


def test_shop_loop_stops_after_contradiction_and_skips_final_new_dispatch(tmp_path, monkeypatch, capsys):
    import json
    from contextlib import nullcontext

    import numpy as np
    import propose_hud_image
    import pbe_mouse

    frame = Image.new("RGB", (1280, 720))
    draw = ImageDraw.Draw(frame)
    draw.point((20, 20), fill="white")
    draw.point((40, 40), fill="white")
    reference = tmp_path / "ref.png"
    frame.save(reference)
    checkpoint = tmp_path / "student.npz"
    np.savez(checkpoint, w=np.zeros((15, 32)), v=np.zeros((32, 26)))
    capture = SimpleNamespace(hwnd=1, pid=2, read=lambda: frame, same_window=lambda: True, lost=False)
    monkeypatch.setattr(module.runpy, "run_path", lambda _: {"WindowCapture": lambda *_: capture})
    monkeypatch.setattr(module, "verify_planning_frame", lambda *args, **kwargs: None)
    monkeypatch.setattr(propose_hud_image, "frame_proposal", lambda image, hud, model, **options:
                        dict(proposal="buy_2" if hud["shopSlots"][0].get("kind") == "empty" else "buy_1",
                             boardCandidates=0, benchCandidates=0))
    original = dict(set=19, hudDetected=True, gold=5, level=4, xp={"current": 2, "needed": 10},
                    shopSlots=[{"id": "yunara", "price": 1}] * 5)
    other_slot = dict(original, gold=4, shopSlots=[original["shopSlots"][0], {"kind": "empty"},
                                                 *original["shopSlots"][2:]])
    purchased = dict(original, gold=4, shopSlots=[{"kind": "empty"}, *original["shopSlots"][1:]])
    purchased_twice = dict(purchased, gold=3, shopSlots=[
        purchased["shopSlots"][0], {"kind": "empty"}, *purchased["shopSlots"][2:]])
    original_capture = module.bounded_capture
    for outcome, samples in (("final_sample", 2), ("contradiction", 5), ("timeout", 5),
                             ("pbe", 7), ("pbe_capture_stall", 5),
                             ("live_combat", 5), ("live_other_board", 5), ("live_view_purchase", 5),
                             ("live_no_effect_transition", 6), ("live_recover", 9), ("live_observe", 8),
                             ("live_observe_timeout", 8), ("live_observe_capture_stall", 8)):
        reads = iter([original, original, purchased, purchased, purchased_twice]
                     if outcome in {"pbe", "live_combat", "live_view_purchase"} else [original, original, other_slot])
        dispatched = []
        combat = frame.copy()
        ImageDraw.Draw(combat).point((40, 40) if outcome == "live_combat" else (20, 20), fill="black")
        action_mode = outcome.startswith(("pbe", "live"))
        capture.read = lambda: (combat if dispatched and outcome.startswith("live")
                               and outcome != "live_observe_timeout" else frame)
        if outcome == "live_no_effect_transition":
            reads = iter([original] * 4)
            frames = iter([frame] * 4 + [combat, combat])
            capture.read = lambda: next(frames)

        if outcome == "live_recover":
            changed = dict(original, gold=3)
            reads = iter([original, original, other_slot, original, changed, changed,
                          changed, changed, dict(purchased, gold=2)])
            capture.read = lambda: frame

        def read(_, *, deadline=None):
            if outcome in {"timeout", "live_observe_timeout"} and deadline is not None:
                raise module.OcrTimeout
            return next(reads).copy()

        monkeypatch.setattr(module, "open_reader", lambda _: nullcontext(read))
        monkeypatch.setattr(module, "dispatch_local", lambda *args: dispatched.append(args[-1]))
        argv = [
            "window-student", "--window-handle", "1", "--checkpoint", str(checkpoint),
            "--samples", str(samples), "--self-planning", "--planning-reference", str(reference),
            "--view-box", "18", "18", "23", "23", "--phase-box", "38", "38", "43", "43",
        ]
        if action_mode:
            evidence = tmp_path / outcome
            argv.extend(["--live-normal-single-action"] if outcome.startswith("live") else ["--pbe-max-actions", "2"])
            argv.extend(["--evidence-dir", str(evidence)])
            if outcome.startswith("live_observe") or outcome == "live_recover":
                argv.append("--live-normal-observe-after-stop")
            if outcome == "live_recover":
                argv.remove("--live-normal-single-action")
                argv.extend(("--live-normal-max-actions", "2", "--live-normal-recover"))
            monkeypatch.setattr(pbe_mouse, "PbeMouse", lambda _, **kwargs: SimpleNamespace(
                dispatch=lambda plan, size: dispatched.append(plan)))
        monkeypatch.setattr(sys, "argv", argv)
        if outcome.startswith("live_observe"):
            monkeypatch.setattr(module.MatchResult, "observe", lambda _, image, index, ocr: (
                {"placement": 5, "confirmed": index == 5} if index >= 4 else None))
        if outcome.endswith("capture_stall"):
            failures_left = 1

            def stalled_after_dispatch(read_frame, deadline):
                nonlocal failures_left
                if dispatched and failures_left:
                    failures_left -= 1
                    raise module.CaptureTimeout
                return original_capture(read_frame, deadline)

            monkeypatch.setattr(module, "bounded_capture", stalled_after_dispatch)
        module.main(local_canvas=None if action_mode else object())
        monkeypatch.setattr(module, "bounded_capture", original_capture)
        events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
        final = events[-1]
        assert not final["executed"]
        if outcome == "final_sample":
            assert not dispatched and final["dispatchSkipped"] == "no_feedback_sample"
            assert "unresolvedPlan" not in final
        elif outcome == "contradiction":
            assert len(dispatched) == 1 and len(events) == 3
            assert final["shopPlan"]["observedOutcome"]["status"] == "different_purchase"
        elif outcome == "timeout":
            assert len(dispatched) == 1 and len(events) == 3
            assert final["unresolvedPlan"]["reason"] == "shop_feedback_timeout"
        elif outcome == "pbe_capture_stall":
            assert len(dispatched) == 1 and len(events) == 3
            assert final["pbeReceipt"] == {"actionFrame": 1, "confirmed": False}
            assert final["unresolvedPlan"]["reason"] == "capture_timeout"
        elif outcome == "live_combat":
            assert len(dispatched) == 1 and len(events) == 3
            assert final["planningBlocked"] == "phase_unverified"
            assert final["liveReceipt"] == {"actionFrame": 1, "confirmed": True}
        elif outcome == "live_other_board":
            assert len(dispatched) == 1 and len(events) == 3
            assert final["planningBlocked"] == "view_unverified"
            assert final["shopPlan"]["observedOutcome"]["status"] == "different_purchase"
            assert final["liveReceipt"] == {"actionFrame": 1, "confirmed": False}
        elif outcome == "live_view_purchase":
            assert len(dispatched) == 1 and len(events) == 3
            assert final["planningBlocked"] == "view_unverified"
            assert final["liveReceipt"] == {"actionFrame": 1, "confirmed": True}
        elif outcome == "live_no_effect_transition":
            assert len(dispatched) == 1 and len(events) == 6
            receipt = events[4]["liveReceipt"]
            assert receipt == {"actionFrame": 1, "confirmed": False, "outcome": "no_observed_effect"}
            summary = json.loads((evidence / "summary.json").read_text())
            assert summary["stopReason"] == "sample_limit" and "dispatchStoppedReason" not in summary
        elif outcome == "live_recover":
            assert events[2]["liveReceipt"] == {"actionFrame": 1, "confirmed": False}
            assert [row["recovery"]["status"] for row in events[3:6]] == ["waiting", "waiting", "resumed"]
            assert events[3]["advisoryDecision"]["proposal"] == "buy_1"
            assert not any(row["executed"] for row in events[2:6])
            assert [row["frame"] for row in events if row["executed"]] == [1, 7]
            assert events[8]["liveReceipt"] == {"actionFrame": 7, "confirmed": True}
            summary = json.loads((evidence / "summary.json").read_text())
            assert summary["counts"]["dispatchRecoveries"] == 1
            assert summary["counts"]["liveUnconfirmed"] == 1
        elif outcome.startswith("live_observe"):
            assert len(dispatched) == 1 and len(events) == 6
            assert events[2]["liveReceipt"] == {"actionFrame": 1, "confirmed": False}
            assert events[3]["missing"] == "observation_only"
            assert not any(row["executed"] for row in events[2:])
            summary = json.loads((evidence / "summary.json").read_text())
            expected = {"live_observe_timeout": "shop_feedback_timeout",
                        "live_observe_capture_stall": "capture_timeout"}.get(outcome, "different_purchase")
            assert summary["dispatchStoppedReason"] == expected
            assert summary["stopReason"] == "match_result_confirmed"
            assert summary["placement"] == 5
        else:
            assert [plan["gesture"]["target"] for plan in dispatched] == ["shop:1", "shop:2"]
            assert [row["frame"] for row in events if row["executed"]] == [1, 3]
            assert [row["pbeReceipt"] for row in events if "pbeReceipt" in row] == [
                {"actionFrame": 1, "confirmed": True}, {"actionFrame": 3, "confirmed": True}]
            summary = json.loads((evidence / "summary.json").read_text())
            assert summary["stopReason"] == "pbe_action_confirmed"
            assert summary["executedActions"] == summary["counts"]["pbeConfirmed"] == 2
            action_evidence = summary["actionEvidence"]
            assert [(row["kind"], row["frame"], row["actionFrame"]) for row in action_evidence] == [
                ("dispatch", 1, 1), ("receipt", 2, 1), ("dispatch", 3, 3), ("receipt", 4, 3)]
            import hashlib
            for row in action_evidence:
                assert hashlib.sha256((evidence / row["file"]).read_bytes()).hexdigest() == row["sha256"]
            assert summary["placement"] is None


def test_pbe_mouse_rejects_focus_and_occlusion_and_releases_partial_drag(monkeypatch):
    import pytest
    import pbe_mouse

    monkeypatch.setattr(pbe_mouse.time, "sleep", lambda _: None)
    hwnd = 42
    mouse = object.__new__(pbe_mouse.PbeMouse)
    mouse.live_normal = False
    state = SimpleNamespace(focus=hwnd, occluded=False, cursor=None, sent=[])
    mouse.process = SimpleNamespace(is_running=lambda: True)
    gui = SimpleNamespace(
        ClientToScreen=lambda _, point: point, GetClientRect=lambda _: (0, 0, 100, 100),
        GetForegroundWindow=lambda: state.focus, IsIconic=lambda _: False,
        WindowFromPoint=lambda _: 99 if state.occluded else hwnd,
    )
    mouse.capture = SimpleNamespace(hwnd=hwnd, gui=gui, same_window=lambda: True)
    mouse.flags = SimpleNamespace(VK_LBUTTON=1, VK_RBUTTON=2, MOUSEEVENTF_LEFTDOWN=2, MOUSEEVENTF_LEFTUP=4,
                                  MOUSEEVENTF_RIGHTDOWN=8, MOUSEEVENTF_RIGHTUP=16)

    def send(flag, *_):
        state.sent.append(flag)
        if flag == 2:
            state.focus = 99

    mouse.api = SimpleNamespace(
        GetAsyncKeyState=lambda _: 0, SetCursorPos=lambda point: setattr(state, "cursor", point),
        GetCursorPos=lambda: state.cursor, mouse_event=send,
    )
    gesture = dict(executed=False, events=[
        {"event": "down", "at": (20, 20)},
        {"event": "move", "at": (50, 50)},
        {"event": "up", "at": (50, 50)},
    ])
    plan = {"gesture": gesture}
    state.focus = 99
    with pytest.raises(pbe_mouse.DispatchRefused, match="focus"):
        mouse.dispatch(plan, (100, 100))
    state.focus, state.occluded = hwnd, True
    with pytest.raises(pbe_mouse.DispatchRefused, match="occluded"):
        mouse.dispatch(plan, (100, 100))
    assert not state.sent
    state.occluded = False
    with pytest.raises(pbe_mouse.DispatchRefused, match="focus"):
        mouse.dispatch(plan, (100, 100))
    assert state.sent == [2, 4]
    assert gesture["mouseDownSent"] and not gesture["executed"]
    state.focus = hwnd
    walk = {"action": "walk", "executed": False, "events": [
        {"event": event, "button": "right", "at": (20, 20)} for event in ("down", "up")]}
    mouse.dispatch({"gesture": walk}, (100, 100))
    assert state.sent[-2:] == [8, 16] and walk["executed"]
    mouse.api.mouse_event = lambda flag, *_: state.sent.append(flag)
    buy = {"action": "buy", "executed": False, "events": [
        {"event": event, "at": (20, 20)} for event in ("down", "up")]}
    mouse.dispatch({"gesture": buy}, (100, 100))
    assert state.sent[-2:] == [2, 4] and buy["cursorParked"] and state.cursor == (10, 9)
    timings = []
    monkeypatch.setattr(pbe_mouse.time, "sleep", timings.append)
    xp = {"action": "buy-xp", "executed": False, "events": [
        {"event": event, "at": (20, 20)} for event in ("down", "up")]}
    mouse.dispatch({"gesture": xp}, (100, 100))
    assert state.sent[-2:] == [2, 4] and xp["cursorParked"]
    assert timings[:2] == [.08, .09]
    multi_xp = {**xp, "executed": False, "repeats": 3}
    mouse.dispatch({"gesture": multi_xp}, (100, 100))
    assert state.sent[-6:] == [2, 4, 2, 4, 2, 4] and multi_xp["cursorParked"]
    mouse.live_normal = True
    count = len(state.sent)
    with pytest.raises(pbe_mouse.DispatchRefused, match="one"):
        mouse.dispatch({"gesture": {**multi_xp, "executed": False}}, (100, 100))
    assert len(state.sent) == count
    mouse.dispatch({"gesture": {**xp, "executed": False}}, (100, 100))
    assert state.sent[count:] == [2, 4]
    timings.clear()
    choose = {"action": "choose", "executed": False, "events": [
        {"event": event, "at": (20, 20)} for event in ("down", "up")]}
    mouse.dispatch({"gesture": choose}, (100, 100))
    assert state.sent[-2:] == [2, 4] and choose["executed"]
    assert timings[:2] == [.08, .09]


def test_match_result_requires_two_consecutive_frames_and_keeps_evidence(tmp_path):
    import json

    end_screen = Image.new("RGB", (40, 20))
    draw = ImageDraw.Draw(end_screen)
    draw.point((5, 5), fill="white")
    draw.point((25, 5), fill="red")
    reference = module.PlanningAnchors(end_screen, (0, 0, 20, 20), (20, 0, 40, 20))
    result = module.MatchResult([(3, reference)])
    assert result.observe(end_screen, 0) == {"placement": 3, "confirmed": False}
    assert result.observe(Image.new("RGB", (40, 20)), 1) is None
    assert result.observe(end_screen, 2) == {"placement": 3, "confirmed": False}
    title_only = end_screen.copy()
    ImageDraw.Draw(title_only).point((25, 5), fill="black")
    assert result.observe(title_only, 3) == {"placement": None, "confirmed": False}
    ambiguous = module.MatchResult([(3, reference), (4, reference)]).observe(end_screen, 3)
    assert ambiguous == {"placement": None, "confirmed": False, "ambiguous": True}
    evidence = module.SessionEvidence(tmp_path / "evidence", "checkpoint", mode="pbe_batch")
    result = module.MatchResult([(3, reference)])
    for frame in (2, 3):
        evidence.observe(end_screen, {"frame": frame, "matchResult": result.observe(end_screen, frame)},
                         frame / 100)
    evidence.finish("match_result_confirmed")
    summary = json.loads((evidence.directory / "summary.json").read_text())
    assert summary["placement"] == 3
    assert summary["matchResult"] == {
        "placement": 3, "confirmed": True, "frame": 3, "corroboratingFrame": 2,
    }
    assert {item["frame"] for item in summary["finalFrames"]} == {2, 3}


def test_capture_deadline_returns_when_native_worker_is_stalled():
    from threading import Event
    import time
    import pytest

    released = Event()
    started = time.perf_counter()
    try:
        with pytest.raises(module.CaptureTimeout):
            module.bounded_capture(released.wait, started + 0.1)
        assert time.perf_counter() - started < 2
    finally:
        released.set()


def test_pbe_loot_walk_is_counted_only_after_disappearance_and_repeated_gold_gain(tmp_path, monkeypatch, capsys):
    import json
    import numpy as np
    from contextlib import nullcontext
    import pbe_mouse
    import propose_hud_image

    planning = Image.new("RGB", (1280, 720), "black")
    draw = ImageDraw.Draw(planning)
    for point in ((20, 20), (40, 40)):
        draw.point(point, fill="white")
    visible = planning.copy()
    draw = ImageDraw.Draw(visible)
    draw.ellipse((90, 90, 110, 110), outline="cyan", width=2)
    draw.line((94, 100, 106, 106), fill="cyan", width=2)
    ref = tmp_path / "planning.png"
    visible.save(ref)
    checkpoint = tmp_path / "student.npz"
    np.savez(checkpoint, w=np.zeros((15, 32)), v=np.zeros((32, 26)))
    images = iter((visible, visible, planning, planning))
    capture = SimpleNamespace(hwnd=1, pid=2, read=lambda: next(images), same_window=lambda: True)
    monkeypatch.setattr(module.runpy, "run_path", lambda _: {"WindowCapture": lambda *_: capture})
    monkeypatch.setattr(propose_hud_image, "frame_proposal", lambda *_: {"proposal": "hold"})

    def read(image, *, deadline=None):
        return dict(hudDetected=True, level=3, xp={"current": 0}, gold=1 if image is visible else 3)

    monkeypatch.setattr(module, "open_reader", lambda _: nullcontext(read))
    dispatched = []
    monkeypatch.setattr(pbe_mouse, "PbeMouse", lambda _: SimpleNamespace(
        dispatch=lambda plan, size: dispatched.append(plan["gesture"])))
    evidence = tmp_path / "evidence"
    monkeypatch.setattr(sys, "argv", [
        "window-student", "--window-handle", "1", "--checkpoint", str(checkpoint),
        "--samples", "5", "--self-planning", "--planning-reference", str(ref),
        "--view-box", "18", "18", "23", "23", "--phase-box", "38", "38", "43", "43",
        "--pbe-single-action", "--pbe-pickup-loot", "--evidence-dir", str(evidence),
        "--loot-reference", str(ref), "--loot-reference-box", "88", "88", "112", "112",
        "--loot-search-box", "65", "65", "140", "140",
    ])
    module.main()
    assert len(dispatched) == 1
    assert [event["button"] for event in dispatched[0]["events"]] == ["right", "right"]
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert events[0]["decisionSource"] == "loot_fallback"
    assert [row["lootOutcome"]["status"] for row in events[1:]] == ["waiting", "matches_proposal"]
    assert events[-1]["lootOutcome"]["goldDelta"] == 2
    summary = json.loads((evidence / "summary.json").read_text())
    assert summary["fallbackActions"] == summary["counts"]["pbeConfirmed"] == 1


def test_live_loot_target_disappearing_without_gold_allows_unconfirmed_continuation():
    before = dict(hudDetected=True, gold=5, level=4, xp={"current": 2})
    pending = module.PendingLoot(9, before, 30, point=[600, 400])
    assert pending.observe("absent", before)["status"] == "waiting"
    assert pending.observe("visible", {})["status"] == "waiting"
    assert pending.observe("absent", before)["status"] == "waiting"
    outcome = pending.observe("absent", before)
    assert outcome["status"] == "target_disappeared" and "goldAfter" not in outcome


def test_loot_disappearance_without_gold_gain_does_not_confirm():
    pending = module.PendingLoot(0, {"level": 3, "xp": {"current": 0}, "gold": 1}, 10)
    for state, gold in (("absent", 1), ("absent", 1), ("ambiguous", 3), ("absent", 3), ("visible", 3)):
        hud = {"hudDetected": True, "level": 3, "xp": {"current": 0}, "gold": gold}
        assert pending.observe(state, hud)["status"] == "waiting"


def test_final_visual_check_rejects_changed_purchase_price():
    import json

    profile = json.loads(module.PROFILE.read_text())
    checked = Image.new("RGB", (1280, 720))
    fresh = checked.copy()
    decision = {"proposal": "buy_2", "rosterTargets": []}
    context = lambda _: None
    assert module.verify_shop_text_after_ocr(fresh, checked, decision, profile, context) is None
    ImageDraw.Draw(fresh).rectangle((610, 700, 620, 710), fill="white")
    assert module.verify_shop_text_after_ocr(fresh, checked, decision, profile, context) == "shop_text_changed_after_ocr"


def test_final_xp_check_ignores_shop_art_but_rejects_a_changed_control_price():
    import json

    profile = json.loads(module.PROFILE.read_text())
    checked = Image.new("RGB", (1280, 720))
    fresh = checked.copy()
    decision = {"proposal": "level", "rosterTargets": []}
    x1, _, x2, _ = profile["shop"][0]
    # Portrait band. The profile's shop boxes are the text BELOW the portrait.
    ImageDraw.Draw(fresh).rectangle((x1 * 1280, 640, x2 * 1280, 680), fill="white")
    context = lambda _: None
    assert module.verify_shop_text_after_ocr(fresh, checked, decision, profile, context) is None
    ImageDraw.Draw(fresh).rectangle((251, 645, 260, 650), fill="white")
    assert module.verify_shop_text_after_ocr(fresh, checked, decision, profile, context) == "shop_text_changed_after_ocr"


def test_live_loot_yields_to_a_checkpoint_intent_while_it_is_being_checked():
    for action in ("level", "roll", "buy_2", "field_1"):
        assert not module.allows_loot_fallback({"proposal": action}, live_normal=True)
    assert module.allows_loot_fallback({"proposal": "hold"}, live_normal=True)
    assert module.allows_loot_fallback({"missing": "shop slot identity or price"}, live_normal=True)
    assert module.allows_loot_fallback({"proposal": "level"}, live_normal=False)
    assert module.allows_loot_fallback({"proposal": "field_1"}, live_normal=True,
                                       field={"reason": "empty_hex_unverified"})


def test_augment_receipt_needs_two_planning_frames_with_matching_badge():
    frame = Image.new("RGB", (50, 50))
    ImageDraw.Draw(frame).ellipse((10, 10, 30, 35), fill="white")
    badge = module.AugmentBadge(frame, (8, 8, 33, 39))
    pending = module.PendingAugment(4, badge, 10)
    assert pending.observe(frame, False)["status"] == "waiting"
    assert pending.observe(frame, True)["status"] == "waiting"
    assert pending.observe(Image.new("RGB", frame.size), True)["status"] == "waiting"
    assert pending.observe(frame, True)["status"] == "waiting"
    assert pending.observe(frame, True)["status"] == "matches_proposal"


def test_live_augment_badge_identifies_the_clicked_card_and_rejects_other_icons():
    before = Image.new("RGB", (1920, 1080))
    draw = ImageDraw.Draw(before)
    draw.polygon(((490, 380), (569, 422), (490, 462)), fill="white")
    draw.ellipse((921, 382, 999, 460), fill="white")
    draw.polygon(((1429, 380), (1350, 422), (1429, 462)), fill="white")
    verify = module.VisibleChoiceBadge.from_menu(before, 1)
    assert verify is not None
    selected = before.copy()
    ImageDraw.Draw(selected).polygon(((498, 235), (524, 247), (498, 259)), fill="white")
    other = before.copy()
    ImageDraw.Draw(other).ellipse((498, 235, 524, 259), fill="white")
    assert verify.matches(selected)
    assert not verify.matches(other)
    assert module.VisibleChoiceBadge.from_menu(selected, 1) is None
    pending = module.PendingAugment(8, verify, 10)
    assert pending.observe(selected, True)["status"] == "waiting"
    assert pending.observe(selected, True)["status"] == "matches_proposal"
    pending = module.PendingAugment(9, verify, 10)
    assert pending.observe(other, True)["status"] == "waiting"
    assert pending.observe(other, True)["status"] == "panel_resolved"


def test_field_uses_another_calibrated_hex_when_first_is_occupied():
    from tft_local_vision.inspection_layout import robin_inspection_layout

    reference = Image.new("RGB", (1280, 720))
    draw = ImageDraw.Draw(reference)
    draw.rectangle((511, 158, 570, 192), outline="cyan", width=2)
    draw.point((500, 350), fill="gray")
    draw.point((600, 350), fill="gray")
    draw.rectangle((898, 480, 938, 482), fill="lime")
    first = module.FieldDestination(reference, (480, 330, 520, 370))
    second = module.FieldDestination(reference, (580, 330, 620, 370))
    occupied = reference.copy()
    ImageDraw.Draw(occupied).rectangle((489, 340, 510, 360), fill="gray")
    decision = dict(proposal="field_1", rosterTargets=sorted(robin_inspection_layout(occupied)["targets"]))
    destination, action = module.select_field_destination([first, second], occupied, decision)
    assert destination is second
    assert action["destinationBox"] == [580, 330, 620, 370]
    assert action["gesture"]["events"][-1]["at"] == [600, 350]
    ImageDraw.Draw(occupied).rectangle((590, 340, 610, 360), fill="gray")
    assert module.select_field_destination([first, second], occupied, decision) == (
        None, {"status": "replan", "reason": "empty_hex_unverified"})


def test_union_bench_vacancy_merges_each_arenas_empty_slots():
    class Template:
        def __init__(self, slots):
            self.slots = slots

        def empty_slots(self, image):
            return self.slots

    union = module.UnionBenchVacancy([Template((0, 1)), Template((1, 5))])
    assert union.empty_slots(None) == (0, 1, 5)
    assert module.UnionBenchVacancy([Template(()), Template(())]).empty_slots(None) == ()


def test_labeled_empty_hex_needs_matching_planning_reference_and_free_capacity(tmp_path):
    from tft_local_vision.inspection_layout import robin_inspection_layout

    frame = Image.new("RGB", (1280, 720))
    draw = ImageDraw.Draw(frame)
    draw.point((2, 2), fill="white")
    draw.point((18, 3), fill="white")
    draw.rectangle((511, 158, 570, 192), outline="cyan", width=2)
    draw.rectangle((898, 480, 938, 482), fill="lime")
    draw.point((500, 350), fill="gray")
    draw.point((600, 350), fill="white")
    primary = frame.copy()
    ImageDraw.Draw(primary).rectangle((482, 335, 509, 365), fill="red")
    primary_path, second_path = tmp_path/"main.png", tmp_path/"second.png"
    primary.save(primary_path)
    frame.save(second_path)
    cli = ["--planning-reference", str(primary_path), "--additional-planning-reference", str(second_path),
           "--view-box", "0", "0", "10", "10", "--phase-box", "15", "0", "25", "10",
           "--empty-hex-box", "480", "330", "520", "370", "--live-normal-recover"]
    args = module.student_parser().parse_args(cli)
    decision = dict(proposal="field_1", rosterTargets=sorted(robin_inspection_layout(frame)["targets"]))
    _, old = module.planning_targets(args)
    assert module.select_field_destination(old, frame, decision)[1]["reason"] == "empty_hex_unverified"
    args = module.student_parser().parse_args(cli + ["--labeled-empty-hex", "1", "580", "330", "620", "370"])
    _, choices = module.planning_targets(args)
    destination, action = module.select_field_destination(choices, frame, decision)
    assert destination is choices[1] and action["gesture"]["events"][-1]["at"] == [600, 350]
    assert action["gesture"]["executed"] is False
    for point in [(2, 2), (18, 3), (600, 350)]:
        changed = frame.copy()
        changed.putpixel(point, (0, 0, 0))
        assert destination.plan(changed, decision)["status"] == "replan"
    full = frame.copy()
    ImageDraw.Draw(full).rectangle((500, 146, 585, 206), fill="black")
    assert module.select_field_destination(choices, full, decision)[1]["reason"] == "board_capacity_unverified"
    occupied = frame.copy()
    ImageDraw.Draw(occupied).rectangle((580, 315, 620, 317), fill="lime")
    assert destination.plan(occupied, decision)["reason"] == "empty_hex_unverified"
    import pytest
    occupied.save(second_path)
    with pytest.raises(ValueError, match="Occupied hex"):
        module.planning_targets(args)
    frame.save(second_path)
    for labels in ([[2, 580, 330, 620, 370]], [[-1, 580, 330, 620, 370]],
                   [[0, 480, 330, 520, 370]], [[1, 570, 310, 630, 370], [1, 580, 330, 620, 370]],
                   [[1, 899, 500, 940, 530]], [[1, 899, 800, 940, 830]]):
        args.labeled_empty_hex = labels
        with pytest.raises(ValueError):
            module.planning_targets(args)


def test_local_calibration_follows_only_the_identical_extra_reference(tmp_path):
    import hashlib
    import json
    import pytest

    ref = Image.new("RGB", (1280, 720))
    for point in [(4, 4), (18, 3), (600, 350)]:
        ref.putpixel(point, (255, 255, 255))
    first, forest, other = (tmp_path/name for name in ["base.png", "forest.png", "other.png"])
    for path in [first, forest, other]:
        ref.save(path)
    cli = ["--planning-reference", str(first), "--view-box", "0", "0", "10", "10",
           "--phase-box", "15", "0", "25", "10", "--live-normal-recover",
           "--additional-planning-reference", str(other), "--additional-planning-reference", str(forest)]
    args = module.student_parser().parse_args(cli)
    assert not module.planning_targets(args)[1]
    box = [580, 330, 620, 370]
    digest = hashlib.sha256(forest.read_bytes()).hexdigest()
    data = dict(version=1, referenceSha256=digest, emptyHexes=[box])
    labels = forest.with_suffix(".empty-hexes.json")
    labels.write_text(json.dumps(data))
    anchors, cells = module.planning_targets(args)
    assert len(cells) == 1 and cells[0].box == box
    assert cells[0].anchors is anchors.references[2]
    assert anchors.calibrations[2] == dict(index=2, sha256=digest, emptyHexes=[box])
    assert not anchors.calibrations[1]["emptyHexes"]
    args.live_normal_recover = False
    assert not module.planning_targets(args)[1]
    args.live_normal_recover = True
    for update in [dict(version=True), dict(referenceSha256="a"*64), dict(emptyHexes=[]),
                   dict(emptyHexes=[[True, 330, 620, 370]]), dict(emptyHexes=[box, box]),
                   dict(emptyHexes=[box[:3]]), dict(emptyHexes=[box]*29)]:
        labels.write_text(json.dumps({**data, **update}))
        with pytest.raises(ValueError):
            module.planning_targets(args)
    labels.write_text(json.dumps(data))
    ref.putpixel((700, 350), (255, 255, 255))
    ref.save(forest)
    with pytest.raises(ValueError, match="calibration"):
        module.planning_targets(args)
    assert cells[0].empty.getpixel((20, 20)) == (255, 255, 255)


def test_normal_buy_waits_through_apparent_full_roster_loss(tmp_path, monkeypatch, capsys):
    """Synthetic runner loop, including a genuine empty bench after the roster returns."""
    from contextlib import nullcontext
    import json
    import numpy as np
    import pbe_mouse
    import propose_hud_image

    image = Image.new("RGB", (1280, 720))
    draw = ImageDraw.Draw(image)
    draw.point((20, 20), fill="white")
    draw.point((40, 40), fill="white")
    reference, checkpoint = tmp_path/"ref.png", tmp_path/"student.npz"
    image.save(reference)
    np.savez(checkpoint, w=np.zeros((15, 32)), v=np.zeros((32, 26)))
    capture = SimpleNamespace(hwnd=1, pid=2, read=lambda: image, same_window=lambda: True, lost=False)
    monkeypatch.setattr(module.runpy, "run_path", lambda _: {"WindowCapture": lambda *_: capture})
    sent = []
    monkeypatch.setattr(pbe_mouse, "PbeMouse", lambda *_a, **_kw: SimpleNamespace(
        dispatch=lambda plan, size: sent.append(plan)))
    verified = []
    monkeypatch.setattr(module, "verify_planning_frame",
                        lambda _c, _i, decision, **kw: verified.append(decision["rosterTargets"]))

    def state(board, bench, proposal):
        return dict(boardCandidates=board, benchCandidates=bench, proposal=proposal,
                    rosterTargets=[f"bench:{i}" for i in range(bench)] +
                                  [f"hex:bar-{500+i*80}-310" for i in range(board)],
                    verifiedEmptyBenchSlots=list(range(bench, 9)))

    sequence = iter([state(3, 9, "hold"), *[state(0, 0, "buy_1") for _ in range(4)],
                     state(3, 0, "buy_1"), state(3, 0, "buy_1")])
    monkeypatch.setattr(propose_hud_image, "frame_proposal", lambda *a, **kw: next(sequence))
    hud = dict(set=19, hudDetected=True, gold=5, level=4, xp={"current": 2, "needed": 10},
               shopSlots=[{"id": "test", "price": 1}] * 5)

    def read(_frame, *, deadline=None):
        if sent:
            return dict(hud, gold=4, shopSlots=[{"kind": "empty"}, *hud["shopSlots"][1:]])
        return hud.copy()

    monkeypatch.setattr(module, "open_reader", lambda _: nullcontext(read))
    module.main(argv=["--window-handle", "1", "--checkpoint", str(checkpoint), "--samples", "8",
                      "--self-planning", "--planning-reference", str(reference), "--view-box",
                      "18", "18", "23", "23", "--phase-box", "38", "38", "43", "43",
                      "--live-normal-single-action", "--evidence-dir", str(tmp_path/"events")])
    rows = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [r["frame"] for r in rows if r["executed"]] == [6]
    assert [r["shopPlan"]["reason"] for r in rows[2:5]] == ["roster_disappeared"] * 3
    assert all(r["decision"]["proposal"] == "buy_1" for r in rows[1:5])
    assert len(sent) == len(verified) == 1 and len(verified[0]) == 3
    assert rows[7]["liveReceipt"] == {"actionFrame": 6, "confirmed": True}


def test_normal_roster_history_blocks_only_purchases_after_loss():
    guard = module.NormalRosterHistory()
    empty = dict(boardCandidates=0, benchCandidates=0, verifiedEmptyBenchSlots=list(range(9)),
                 rosterTargets=[], proposal="buy_4")
    assert guard.observe(empty) is None
    assert guard.observe(dict(empty, boardCandidates=1, rosterTargets=["hex:bar-500-310"])) is None
    assert guard.observe({"missing": "view_unverified"}) is None
    for action in ("roll", "level", "hold"):
        assert guard.observe(dict(empty, proposal=action)) is None
    assert guard.observe(empty) == "roster_disappeared"
    assert guard.observe(dict(empty, benchCandidates=1, rosterTargets=["bench:0"],
                              verifiedEmptyBenchSlots=list(range(1, 9)))) is None
    assert guard.observe(empty) == "roster_disappeared"
    assert module.NormalRosterHistory(resumed=True).observe(empty) == "roster_disappeared"
    assert module.NormalRosterHistory().observe(empty) is None


def test_normal_first_purchase_receipt_arms_history_without_another_roster_frame():
    guard = module.NormalRosterHistory()
    empty = dict(boardCandidates=0, benchCandidates=0, proposal="buy_2")
    guard.receipt({"status": "no_observed_effect", "proposedTarget": "shop:1"})
    guard.receipt({"status": "matches_proposal", "proposedTarget": "control:xp"})
    assert guard.observe(empty) is None
    guard.receipt({"status": "matches_proposal", "proposedTarget": "shop:1"})
    assert guard.observe(empty) == "roster_disappeared"


def _capacity_scene(tmp_path):
    import hashlib
    import json
    from tft_local_vision.inspection_layout import robin_inspection_layout

    frame = Image.new("RGB", (1280, 720))
    draw = ImageDraw.Draw(frame)
    for point in ((20, 20), (40, 40), (500, 350)):
        draw.point(point, fill="gray")
    draw.rectangle((898, 480, 938, 482), fill="lime")
    # Keep this positive fixture clear of the destination's uncertainty band.
    for x in (310, 410, 510, 610, 710):
        draw.rectangle((x-20, 280, x+20, 282), fill="lime")
    draw.line([(642, 159), (610, 159), (610, 177), (642, 177), (642, 199), (610, 199)],
              fill="cyan", width=6)
    draw.line([(687, 156), (661, 204)], fill="cyan", width=6)
    draw.line([(737, 159), (705, 159), (705, 199), (737, 199), (737, 177), (705, 177)],
              fill="cyan", width=6)
    ref = tmp_path/"sample.png"
    frame.save(ref)
    label = ref.with_suffix(".capacity.json")
    data = dict(version=1, referenceSha256=hashlib.sha256(ref.read_bytes()).hexdigest(), used=5, limit=6)
    label.write_text(json.dumps(data))
    args = module.student_parser().parse_args([
        "--planning-reference", str(ref), "--view-box", "18", "18", "23", "23",
        "--phase-box", "38", "38", "43", "43", "--empty-hex-box", "480", "330", "520", "370",
        "--live-normal-recover"])
    decision = dict(proposal="field_1", boardCandidates=5, benchCandidates=1,
                    rosterTargets=sorted(robin_inspection_layout(frame)["targets"]))
    return frame, label, data, args, decision


def test_capacity_fraction_requires_all_glyphs_roster_and_fresh_agreement(tmp_path):
    import json
    from tft_local_vision.inspection_layout import robin_inspection_layout

    frame, label, data, args, decision = _capacity_scene(tmp_path)
    anchors, choices = module.planning_targets(args)
    assert anchors.calibrations[0]["openCapacity"] == [5, 6]
    label.unlink()  # Already pinned before entering the lobby.
    destination, plan = module.select_field_destination(choices, frame, decision)
    assert plan["status"] == "planned" and plan["gesture"]["executed"] is False
    assert plan["capacityEvidence"] == {"source": "fraction", "used": 5, "limit": 6}
    profile = json.loads(module.PROFILE.read_text())
    def verify(fresh):
        return module.verify_field_refresh(fresh, frame, plan, destination, decision, profile, anchors.check)

    assert verify(frame.copy())["status"] == "planned"
    for box in [(607, 179, 613, 199), (701, 177, 708, 198), (650, 145, 697, 210),
                (598, 145, 755, 210), (18, 18, 22, 22), (38, 38, 42, 42), (480, 330, 520, 370)]:
        changed = frame.copy()
        # Complete 6/6, change the limit, hide slash or fraction, lose view, phase or cell.
        ImageDraw.Draw(changed).rectangle(box, fill="cyan" if box[0] == 607 else "black")
        assert verify(changed)["status"] == "replan", box
    fewer = frame.copy()
    ImageDraw.Draw(fewer).rectangle((280, 280, 340, 300), fill="black")
    stale = dict(decision, boardCandidates=4, rosterTargets=sorted(robin_inspection_layout(fewer)["targets"]))
    assert destination.plan(fewer, stale)["status"] == "replan"
    assert destination.plan(frame, dict(decision, boardCandidates=4))["status"] == "replan"
    assert verify(fewer)["status"] == "replan"
    switched = frame.copy()
    ImageDraw.Draw(switched).rectangle((500, 146, 585, 206), fill="cyan")
    ImageDraw.Draw(switched).rectangle((598, 145, 755, 210), fill="black")
    assert verify(switched)["reason"] == "field_capacity_changed"
    _, unlabelled = module.planning_targets(args)
    assert unlabelled[0].plan(frame, decision)["reason"] == "board_capacity_unverified"


def test_capacity_labels_reject_full_malformed_and_mismatched_references(tmp_path):
    import hashlib
    import json
    import pytest

    frame, label, data, args, decision = _capacity_scene(tmp_path)
    for change in (dict(used=True), dict(limit=6.0), dict(version=True), dict(used=4),
                   dict(used=6), dict(limit=5), dict(referenceSha256="f"*64)):
        label.write_text(json.dumps({**data, **change}))
        with pytest.raises(ValueError, match="capacity"):
            module.planning_targets(args)
    ImageDraw.Draw(frame).rectangle((598, 145, 755, 210), fill="cyan")
    frame.save(args.planning_reference)
    data["referenceSha256"] = hashlib.sha256(args.planning_reference.read_bytes()).hexdigest()
    label.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="capacity"):
        module.planning_targets(args)
    args.live_normal_recover = False
    assert module.planning_targets(args)[1][0].plan(frame, decision)["status"] == "replan"


def test_student_normal_fraction_dispatch_once_then_require_two_landings(tmp_path, monkeypatch, capsys):
    """Exercise the real proposal and receipt loop with pixels, a toy checkpoint and a fake mouse."""
    import json
    import numpy as np
    import pbe_mouse
    from contextlib import nullcontext

    frame, label, data, args, _ = _capacity_scene(tmp_path)
    transit = frame.copy()
    ImageDraw.Draw(transit).rectangle((898, 480, 938, 482), fill="black")
    landed = transit.copy()
    draw = ImageDraw.Draw(landed)
    draw.rectangle((480, 315, 520, 317), fill="lime")
    draw.rectangle((598, 145, 755, 210), fill="black")
    sent = []
    post = iter([transit, landed, landed])
    capture = SimpleNamespace(hwnd=1, pid=2, lost=False, same_window=lambda: True,
                              read=lambda: next(post, landed) if sent else frame)
    monkeypatch.setattr(module.runpy, "run_path", lambda _: {"WindowCapture": lambda *_: capture})
    monkeypatch.setattr(pbe_mouse, "PbeMouse", lambda *_a, **_kw: SimpleNamespace(
        dispatch=lambda plan, size: sent.append(plan)))
    checkpoint = tmp_path/"student.npz"
    w, v = np.zeros((15, 32)), np.zeros((32, 26))
    w[0, 0] = v[0, 17] = 1
    np.savez(checkpoint, w=w, v=v)
    hud = dict(set=19, hudDetected=True, rerollPrice=2, gold=0, level=6, xp={"current": 0},
               hp=100, shopSlots=[{"id": "yunara", "price": 1}]*5)
    monkeypatch.setattr(module, "open_reader", lambda _: nullcontext(lambda _, **kw: hud.copy()))
    module.main(argv=["--window-handle", "1", "--checkpoint", str(checkpoint), "--samples", "7",
                      "--self-planning", "--planning-reference", str(args.planning_reference),
                      "--view-box", "18", "18", "23", "23", "--phase-box", "38", "38", "43", "43",
                      "--empty-hex-box", "480", "330", "520", "370", "--live-normal-recover",
                      "--live-normal-single-action", "--evidence-dir", str(tmp_path/"events")])
    rows = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert len(sent) == 1, [(r.get("decision"), r.get("fieldPlan"), r.get("missing")) for r in rows]
    assert sent[0]["capacityEvidence"] == dict(source="fraction", used=5, limit=6)
    assert sent[0]["gesture"]["events"][-1]["at"] == [500, 350]
    assert [r["decisionSource"] for r in rows if r.get("executed")] == ["checkpoint"]
    assert [r["fieldOutcome"]["status"] for r in rows if "fieldOutcome" in r] == [
        "waiting", "waiting", "matches_proposal"]
    assert [r["liveReceipt"]["confirmed"] for r in rows if "liveReceipt" in r] == [True]


def test_capacity_reference_does_not_rescale_or_match_an_altered_glyph(tmp_path):
    from tft_local_vision.inspection_layout import RobinCapacitySample
    import pytest
    frame = _capacity_scene(tmp_path)[0]
    large = frame.resize((1920, 1080), Image.Resampling.NEAREST)
    sample = RobinCapacitySample(large, 5, 6)
    assert sample.matches(large)
    assert not sample.matches(frame)
    assert not sample.matches(large.point(lambda v: v//3))
    overlay = large.copy()
    ImageDraw.Draw(overlay).rectangle((750, 220, 878, 310), fill="white")
    assert sample.matches(overlay)
    ImageDraw.Draw(overlay).rectangle((910, 269, 920, 299), fill="cyan")
    assert not sample.matches(overlay)
    ImageDraw.Draw(large).rectangle((975, 219, 1045, 317), fill="black")
    ImageDraw.Draw(large).line([(990, 231), (1030, 302)], fill="cyan", width=8)
    with pytest.raises(ValueError, match="separator"):
        RobinCapacitySample(large, 5, 6)


def test_field_near_edge_avoids_ambiguous_target_without_widening_receipts():
    from tft_local_vision.inspection_layout import robin_inspection_layout

    for width in (1280, 1920):
        scale = width/1280
        def scaled(values):
            return tuple(round(n*scale) for n in values)
        frame = Image.new("RGB", scaled((1280, 720)))
        draw = ImageDraw.Draw(frame)
        draw.rectangle(scaled((511, 158, 570, 192)), fill="cyan")
        bench = scaled((898, 480, 938, 482))
        draw.rectangle(bench, fill="lime")
        for x in (500, 600):
            draw.point(scaled((x, 350)), fill="gray")
        box = scaled((480, 330, 520, 370))
        first = module.FieldDestination(frame, box, allow_lighting_shift=True)
        other = module.FieldDestination(frame, scaled((580, 330, 620, 370)))
        tolerance = int(width*.006)
        for gap in (1, tolerance, tolerance+1):
            for x, y in ((round(500*scale), box[1]-gap), (box[0]-gap, round(350*scale)),
                         (box[2]-1+gap, round(350*scale))):
                sample = frame.copy()
                w, top = round(20*scale), y-round(35*scale)
                ImageDraw.Draw(sample).rectangle((x-w, top, x+w, top+round(3*scale)), fill="lime")
                targets = robin_inspection_layout(sample)["targets"]
                assert [x, y] in targets.values() and sample.crop(box).tobytes() == frame.crop(box).tobytes()
                decision = dict(proposal="field_1", rosterTargets=sorted(targets))
                destination, plan = module.select_field_destination([first, other], sample, decision)
                assert destination is (other if gap <= tolerance else first), (width, gap, x, y)
                assert plan["gesture"]["executed"] is False
                ImageDraw.Draw(sample).rectangle(bench, fill="black")
                assert module.field_outcome(sample, ["bench:8"], "bench:8", first)["status"] == "unknown"


def test_field_guard_rejects_nearby_bar_in_label_and_on_final_refresh(tmp_path):
    import json
    import pytest
    from tft_local_vision.inspection_layout import robin_inspection_layout

    frame = Image.new("RGB", (1280, 720))
    draw = ImageDraw.Draw(frame)
    for x, y in ((20, 20), (40, 40), (500, 350)):
        draw.point((x, y), fill="white")
    draw.rectangle((511, 158, 570, 192), fill="cyan")
    draw.rectangle((898, 480, 938, 482), fill="lime")
    path = tmp_path/"reference.png"
    frame.save(path)
    args = module.student_parser().parse_args([
        "--planning-reference", str(path), "--view-box", "18", "18", "23", "23",
        "--phase-box", "38", "38", "43", "43", "--labeled-empty-hex", "0", "480", "330",
        "520", "370", "--live-normal-recover"])
    anchors, destinations = module.planning_targets(args)
    decision = dict(proposal="field_1", rosterTargets=sorted(robin_inspection_layout(frame)["targets"]))
    first, plan = module.select_field_destination(destinations, frame, decision)
    assert first is not None
    fresh = frame.copy()
    ImageDraw.Draw(fresh).rectangle((480, 294, 520, 296), fill="lime")
    rejected = module.verify_field_refresh(fresh, frame, plan, first, decision,
                                           json.loads(module.PROFILE.read_text()), anchors.check)
    assert rejected["reason"] == "empty_hex_unverified"
    fresh.save(path)
    with pytest.raises(ValueError, match="Occupied hex"):
        module.planning_targets(args)


def test_primary_normal_hex_cannot_borrow_another_arena_or_nearby_unit(tmp_path):
    import pytest
    from tft_local_vision.inspection_layout import robin_inspection_layout
    frame, label, _, args, decision = _capacity_scene(tmp_path)
    label.unlink()
    ImageDraw.Draw(frame).rectangle((511, 158, 570, 192), fill="cyan")
    frame.save(args.planning_reference)
    other = frame.copy()
    other.putpixel((20, 20), (0, 0, 0))
    other.putpixel((18, 19), (255, 255, 255))
    alt = tmp_path/"other.png"
    other.save(alt)
    args.additional_planning_reference = [alt]
    anchors, choices = module.planning_targets(args)
    assert anchors.check(other) is None
    assert choices[0].plan(frame, decision)["status"] == "planned"
    assert choices[0].plan(other, decision)["reason"] == "empty_hex_unverified"
    # The old fixture had one unit at (510, 325), only 5 px above the label.
    draw = ImageDraw.Draw(frame)
    draw.rectangle((490, 280, 530, 282), fill="black")
    draw.rectangle((490, 290, 530, 292), fill="lime")
    assert [510, 325] in robin_inspection_layout(frame)["targets"].values()
    frame.save(args.planning_reference)
    with pytest.raises(ValueError, match="Occupied hex"):
        module.planning_targets(args)


def test_field_uncertainty_band_includes_bottom_and_corners_but_ignores_bench():
    for width in (1280, 1920):
        box = (480, 330, 520, 370)
        margin = int(width*.006)
        for x in (480-margin, 519+margin):
            for y in (330-margin, 369+margin):
                assert module.occupied_or_uncertain(box, {"hex:unit": [x, y]}, width)
                assert not module.occupied_or_uncertain(box, {"bench:1": [x, y]}, width)
        for x, y in ((500, 330-margin-1), (500, 370+margin), (480-margin-1, 350), (520+margin, 350)):
            assert not module.occupied_or_uncertain(box, {"hex:unit": [x, y]}, width)


def test_last_shop_frame_rechecks_every_offer_and_control_for_all_purchase_decisions():
    import json
    profile = json.loads(module.PROFILE.read_text())
    checked = Image.new("RGB", (1280, 720))
    for action in ("buy_2", "roll", "level"):
        decision = dict(proposal=action, rosterTargets=[])
        for x1, y1, x2, y2 in profile["shop"] + profile["shop_price"]:
            fresh = checked.copy()
            fresh.putpixel((round(640*(x1+x2)), round(360*(y1+y2))), (255, 255, 255))
            assert module.verify_shop_text_after_ocr(
                fresh, checked, decision, profile, lambda _: None) == "shop_text_changed_after_ocr", action
        for y in (645, 695):
            fresh = checked.copy()
            fresh.putpixel((255, y), (255, 255, 255))
            assert module.verify_shop_text_after_ocr(
                fresh, checked, decision, profile, lambda _: None) == "shop_text_changed_after_ocr", action


def test_fast_purchase_refresh_checks_empty_bench_even_with_no_new_bar():
    from repro_hud_student import render_synthetic_robin_frame
    from tft_local_vision.inspection_layout import BenchVacancy, robin_inspection_layout
    before = render_synthetic_robin_frame(4, [])
    fresh = render_synthetic_robin_frame(4, [], bench_floor_occupied=True)
    bench = BenchVacancy(before)
    targets = sorted(robin_inspection_layout(before)["targets"])
    assert targets == sorted(robin_inspection_layout(fresh)["targets"])
    decision = dict(proposal="buy_1", boardCandidates=4, benchCandidates=0,
                    verifiedEmptyBenchSlots=list(range(9)), rosterTargets=targets)
    assert module.verify_captured_frame(before, before, decision, bench_vacancy=bench) is None
    assert module.verify_captured_frame(fresh, before, decision, bench_vacancy=bench) == "bench_vacancy_changed"


def test_roll_paid_or_free_uses_checkpoint_once_and_waits_for_new_cards(tmp_path, monkeypatch, capsys):
    from contextlib import nullcontext
    import json
    import numpy as np
    import pbe_mouse

    image = Image.new("RGB", (1280, 720))
    draw = ImageDraw.Draw(image)
    draw.point((20, 20), fill="white")
    draw.point((40, 40), fill="white")
    reference, checkpoint = tmp_path/"ref.png", tmp_path/"student.npz"
    image.save(reference)
    w, v = np.zeros((14, 32)), np.zeros((32, 26))
    w[0, 0] = v[0, 1] = 1
    np.savez(checkpoint, w=w, v=v)
    capture = SimpleNamespace(hwnd=1, pid=2, read=lambda: image, same_window=lambda: True, lost=False)
    monkeypatch.setattr(module.runpy, "run_path", lambda _: {"WindowCapture": lambda *_: capture})
    for name, cost, gold, spend, success in [
            ("paid", 2, 2, 2, True), ("free", 0, 1, 0, True),
            ("wrong", 2, 3, 1, False), ("short", 2, 1, 0, False)]:
        sent = []
        monkeypatch.setattr(pbe_mouse, "PbeMouse", lambda *_a, **_kw: SimpleNamespace(
            dispatch=lambda plan, size: sent.append(plan)))
        reads_after = []
        def read(_image, **kw):
            if sent:
                reads_after.append(1)
            changed = len(reads_after) >= 2
            return dict(set=19, hudDetected=True, hp=80, rerollPrice=cost, xpPrice=4,
                        gold=gold-spend if changed else gold, level=4, xp={"current": 2, "needed": 10},
                        shopSlots=[{"id": letter, "price": 3} for letter in ("klmno" if changed else "abcde")])
        monkeypatch.setattr(module, "open_reader", lambda _: nullcontext(read))
        module.main(argv=["--window-handle", "1", "--checkpoint", str(checkpoint), "--samples", "5",
                          "--self-planning", "--planning-reference", str(reference), "--view-box",
                          "18", "18", "23", "23", "--phase-box", "38", "38", "43", "43",
                          "--live-normal-single-action", "--evidence-dir", str(tmp_path/name)])
        rows = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
        if name == "short":
            assert not sent and all(not row.get("executed") for row in rows)
            continue
        assert len(sent) == 1 and sent[0]["gesture"]["action"] == "reroll"
        assert rows[1]["decisionSource"] == "checkpoint" and rows[1]["shopPlan"]["price"] == cost
        assert not rows[2]["executed"] and "liveReceipt" not in rows[2]
        assert rows[3]["liveReceipt"] == {"actionFrame": 1, "confirmed": success}
