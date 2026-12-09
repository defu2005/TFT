"""Exercise the real runner and ShopObserver using an owned simulated desktop."""
from contextlib import nullcontext
import importlib.util
import json
from pathlib import Path
import sys

import numpy as np
from PIL import Image, ImageDraw
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"scripts"))
sys.path.insert(0, str(ROOT/"tft-sim/scripts"))
import foreground_dispatch
import propose_hud_image
from test_foreground_dispatch import Desktop

spec = importlib.util.spec_from_file_location("foreground_window_student", ROOT/"scripts/window-student.py")
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


@pytest.mark.parametrize("case", ["match", "contradiction", "timeout", "stale_hover", "focus", "occluded", "final_sample"])
def test_foreground_runner_one_attempt_and_receipts(tmp_path, monkeypatch, capsys, case):
    desktop = Desktop()
    desktop.state = (*desktop.state[:-1], (100,200,1380,920))
    before = Image.new("RGB", (1280,720), "black")
    draw = ImageDraw.Draw(before)
    draw.point((20,20), fill="white")
    draw.point((40,40), fill="white")
    desktop.frame = before.copy()
    capture = foreground_dispatch.ForegroundCapture(10,13,desktop=desktop)
    monkeypatch.setattr(foreground_dispatch, "ForegroundCapture", lambda *_:capture)
    reference = tmp_path/"reference.png"
    before.save(reference)
    checkpoint = tmp_path/"student.npz"
    np.savez(checkpoint,w=np.zeros((15,32)),v=np.zeros((32,26)))
    evidence = tmp_path/"evidence"
    original = dict(set=19,hudDetected=True,gold=5,level=4,xp={"current":2},rerollPrice=2,
                    xpPrice=4,shopSlots=[{"id":"yunara","price":1}]*5)
    changed = dict(original,gold=4,shopSlots=list(original["shopSlots"]))
    changed["shopSlots"][1 if case == "contradiction" else 0] = {"kind":"empty"}
    after = before.copy()
    ImageDraw.Draw(after).point((400,650),fill="red")
    native_button = desktop.button
    def button(down):
        native_button(down)
        if not down and case != "timeout":
            desktop.frame = after.copy()
    desktop.button = button
    if case == "stale_hover":
        desktop.on_move = lambda: desktop.frame.putpixel((400,650),(255,0,0))
    def read(image, *, deadline=None):
        if case == "timeout" and deadline is not None:
            raise runner.OcrTimeout
        return (changed if image.getpixel((400,650))[0] else original).copy()
    monkeypatch.setattr(runner,"open_reader",lambda _:nullcontext(read))
    monkeypatch.setattr(propose_hud_image,"frame_proposal",lambda image,*_:
        dict(proposal="buy_2" if image.getpixel((400,650))[0] else "buy_1",
             boardCandidates=0,benchCandidates=0,rosterTargets=[]))
    if case in ("focus", "occluded"):
        verify = runner.verify_planning_frame
        def lose_after_plan(*args, **kwargs):
            result = verify(*args, **kwargs)
            setattr(desktop,"focus" if case == "focus" else "visible",False)
            return result
        monkeypatch.setattr(runner,"verify_planning_frame",lose_after_plan)
    # Three samples are required; on the final-sample case only sample 1 and 2
    # agree on the policy, so no dispatch can have a later feedback sample.
    if case == "final_sample":
        calls = iter(["buy_2","buy_1","buy_1"])
        monkeypatch.setattr(propose_hud_image,"frame_proposal",lambda *_:
            dict(proposal=next(calls),boardCandidates=0,benchCandidates=0,rosterTargets=[]))
    monkeypatch.setattr(sys,"argv",["window-student","--window-handle","10","--expected-pid","13",
        "--foreground-dispatch","--checkpoint",str(checkpoint),"--samples","3" if case == "final_sample" else "5",
        "--self-planning","--planning-reference",str(reference),"--view-box","18","18","23","23",
        "--phase-box","38","38","43","43","--evidence-dir",str(evidence),"--max-refresh-age-ms","20000"])
    runner.main()
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    summary = json.loads((evidence/"summary.json").read_text())
    downs = [e for e in desktop.events if e[0] == "down"]
    if case in ("match", "contradiction", "timeout"):
        assert len(downs) == 1 and len(events) == 3
        assert summary["counts"]["foregroundInputAttempts"] == 1
        assert (evidence/"foreground-before.png").exists()
        if case == "timeout":
            assert events[-1]["unresolvedPlan"]["reason"] == "shop_feedback_timeout"
        else:
            expected = "matches_proposal" if case == "match" else "different_purchase"
            assert events[-1]["shopPlan"]["observedOutcome"]["status"] == expected
    else:
        assert not downs and summary["executedActions"] == 0
        assert "unresolvedPlan" not in events[-1] or events[-1]["unresolvedPlan"] is None
        assert events[-1]["dispatchSkipped"] == {"stale_hover":"hud_changed_during_ocr",
            "focus":"focus_lost", "occluded":"occluded_or_offscreen", "final_sample":"no_feedback_sample"}[case]
