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
