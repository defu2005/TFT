"""Offline end-to-end tests of the Windows runner using synthetic HUD frames and a fake mouse."""
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
import hashlib
import json
import os

import numpy as np
from PIL import ImageDraw
import pytest

import pbe_mouse
from test_window_student import module
from repro_hud_student import render_synthetic_robin_frame


@pytest.fixture
def run_shop(tmp_path, monkeypatch, capsys):
    def play(*, purchases=False, count=5, mode="normal", pinned=False, samples=17):
        board = 9 if mode == "cap" else 4 if purchases else 5
        baseline = render_synthetic_robin_frame(board, [0, 1])
        for point in ((20, 20), (40, 40)):
            baseline.putpixel(point, (255, 255, 255))
        reference = tmp_path/"reference.png"
        bench = tmp_path/"bench.png"
        baseline.save(reference)
        render_synthetic_robin_frame(0, []).save(bench)
        if pinned:
            if not os.getenv("TFT_HUD_CHECKPOINT"):
                pytest.skip("requires pinned project checkpoint")
            checkpoint = Path(os.environ["TFT_HUD_CHECKPOINT"])
            assert hashlib.sha256(checkpoint.read_bytes()).hexdigest() == (
                "b5c6ff237932ccdfc113b76deeab458cefbfc65efc6f4daba9e6e28caf8a20aa")
        else:
            checkpoint = tmp_path/"student.npz"
            w, v = np.zeros((14, 32)), np.zeros((32, 26))
            w[0, 0] = v[0, 3 if purchases else 2] = 1
            np.savez(checkpoint, w=w, v=v)

        sent = []
        reads = []
        clock_ms = [0]
        if mode in ("last_ms", "at_deadline", "capture_gap"):
            import normal_shop_steps
            clock = SimpleNamespace(perf_counter=lambda: clock_ms[0]/1000, sleep=lambda _: None)
            monkeypatch.setattr(module, "time", clock)
            monkeypatch.setattr(normal_shop_steps, "time", clock)
        def frame():
            n = len(sent)
            slots = list(range(2+n)) if purchases and mode != "no_landing" else [0, 1]
            image = render_synthetic_robin_frame(board, slots)
            draw = ImageDraw.Draw(image)
            if not (n >= 2 and mode == "lost"):
                draw.point((20, 20), fill="white")
            draw.point((40, 40), fill="white")
            if mode != "no_stage" and not (mode == "lost_next_stage" and n and reads.count(n) >= 1):
                draw.text((770, 8), "2-2" if n and mode == "round" else "2-1", fill="white")
            # Advance the fake clock at acquisition completion. Rendering after
            # the jump would race Future.result against one millisecond of real time.
            if mode in ("last_ms", "at_deadline", "capture_gap"):
                if sent:
                    # Isolate the 3 s shop budget from the independent 1.5 s capture budget.
                    delay = ([400, 1200, 2999] if mode == "capture_gap" else
                             [1000, 2100, 2999 if mode == "last_ms" else 3000])
                    clock_ms[0] = 30+270+delay[min(2, len(reads)-2)]
                else:
                    clock_ms[0] += 10
            return image
        def read(image, **kwargs):
            n = len(sent)
            if mode == "unchanged" and n:
                n = 0
            if mode in ("last_ms", "at_deadline", "capture_gap") and len(reads) < 4:
                n = 0
            reads.append(n)
            if mode == "partial_read" and n == 1 and reads.count(1) == 1:
                return dict(set=19, hudDetected=True, level=board)
            offers = [dict(kind="empty") if not purchases or i < n else
                      dict(id=name, price=(1, 1, 1, 2, 3)[i]) for i, name in enumerate("abcde")]
            if mode == "shop" and n:
                offers[4] = {"id": "unexpected", "price": 1}
            level = board if n < 5 or purchases else 6
            xp = dict(current=2, needed=10) if purchases else (
                dict(current=0, needed=36) if n == 5 else dict(current=4+4*n, needed=24))
            if mode == "bad_xp" and n:
                xp["current"] -= 1
            if mode == "cap":
                level = 9 if n < 2 else 10
                xp = dict(current=4+4*n, needed=12) if n < 2 else dict(current=0, needed=0)
            return dict(set=19, hudDetected=True, hp=80, rerollPrice=2, xpPrice=4,
                        scanNumber=len(reads) if mode == "metadata" else 0,
                        gold=3-n if purchases else 32-4*n, level=level, xp=xp, shopSlots=offers)

        def dispatch(plan, size):
            # The mouse settles, presses and releases before waiting for HUD results.
            clock_ms[0] += 270
            gesture = plan["gesture"]
            sent.append((gesture["action"], gesture["target"], gesture.get("repeats", 1), len(reads)))
            gesture.update(executed=True, mouseDownSent=True)
        capture = SimpleNamespace(hwnd=1, pid=2, lost=False, same_window=lambda: True, read=frame)
        monkeypatch.setattr(module.runpy, "run_path", lambda _: {"WindowCapture": lambda *_: capture})
        monkeypatch.setattr(pbe_mouse, "PbeMouse", lambda *a, **kw: SimpleNamespace(dispatch=dispatch))
        monkeypatch.setattr(module, "open_reader", lambda *_: nullcontext(read))
        output = tmp_path/"events"
        module.main(argv=["--window-handle", "1", "--checkpoint", str(checkpoint), "--samples", str(samples),
                          "--self-planning", "--planning-reference", str(reference), "--view-box",
                          "18", "18", "23", "23", "--phase-box", "38", "38", "43", "43",
                          "--empty-bench-reference", str(bench), "--live-normal-max-actions", str(count),
                          "--evidence-dir", str(output)])
        rows = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
        return rows, sent, output

    return play


@pytest.mark.parametrize("pinned", [False, True])
@pytest.mark.parametrize("purchases,n", [(False, 5), (True, 3)])
def test_verified_step_sequence_inside_window_loop(run_shop, purchases, n, pinned):
    rows, sent, output = run_shop(purchases=purchases, count=n, pinned=pinned)
    assert len(sent) == n and all(s[2] == 1 for s in sent), sent
    assert [s[1] for s in sent] == ([f"shop:{i+1}" for i in range(n)] if purchases else ["control:xp"]*n)
    issued = [r for r in rows if r["executed"]]
    receipts = [r for r in rows if "liveReceipt" in r]
    assert [r["frame"] for r in issued] == list(range(1, 2*n, 2))
    assert [r["liveReceipt"] for r in receipts] == [
        {"actionFrame": r["frame"], "confirmed": True} for r in issued]
    assert [r["shopSequence"]["step"] for r in issued] == list(range(1, n+1))
    assert len({r["shopSequence"]["id"] for r in issued}) == 1
    assert all(r["decisionSource"] == "checkpoint" for r in issued)
    assert all(r["shopSequence"]["hudVerified"] for r in receipts)
    if purchases:
        for i, event in enumerate(receipts):
            result = event["shopPlan"]["observedOutcome"]
            assert result["benchEvidence"]["added"] == [f"bench:{i+2}"]
            assert result["rosterVerified"] is False
    else:
        assert [r["decision"]["xpClicks"] for r in issued] == [5, 4, 3, 2, 1]
        assert receipts[-1]["hud"]["level"] == 6
    assert json.loads((output/"summary.json").read_text())["stopReason"] == "live_action_confirmed"
    from live_normal_runner import audit_payload
    packet = audit_payload({"placement": 3, "interventions": 0}, rows)
    assert [action["sequenceStep"] for action in packet["actions"]] == list(range(1, n+1))
    assert packet["unverifiedShopSteps"] == 0
    for step, action in enumerate(packet["actions"]):
        assert action["receipt"]["stepHudVerified"] is True
        if purchases:
            assert action["receipt"]["benchTransition"] == "one_new_bench_candidate"
        else:
            assert action["xpClicksRequested"] == 5-step and action["xpClicksSent"] == 1


@pytest.mark.parametrize("mode,limit", [("lost", 2), ("bad_xp", 1), ("shop", 1), ("unchanged", 1)])
def test_incomplete_xp_cannot_send_remaining_clicks(run_shop, mode, limit):
    rows, sent, _ = run_shop(mode=mode, samples=8)
    assert len(sent) == limit and all(s[2] == 1 for s in sent), sent
    assert sum(r["executed"] for r in rows) == limit
    if mode != "lost":
        assert not any(r.get("liveReceipt", {}).get("confirmed") for r in rows)


def test_single_action_limit_bounds_xp_steps_even_if_five_are_requested(run_shop):
    rows, sent, _ = run_shop(count=1)
    assert len(sent) == 1 and sent[0][2] == 1
    assert rows[1]["decision"]["xpClicks"] == 5
    assert rows[-1]["liveReceipt"]["confirmed"] is True


def test_unverified_bench_landing_does_not_accelerate_follow_up(run_shop):
    rows, sent, _ = run_shop(purchases=True, count=2, mode="no_landing", samples=6)
    assert [r["frame"] for r in rows if r["executed"]] == [1, 4]
    assert len(sent) == 2
    assert rows[2]["liveReceipt"]["confirmed"] is True  # exact sale and spend only
    assert rows[2]["shopSequence"]["reason"] == "bench_landing_unverified"
    assert rows[2]["shopSequence"]["hudVerified"] is False
    assert not rows[3]["executed"]
    from live_normal_runner import audit_payload
    packet = audit_payload({"placement": 3, "interventions": 0}, rows)
    assert packet["unverifiedShopSteps"] == 2 and packet["requiresLocalReview"]
    assert packet["actions"][0]["receipt"]["stepStopReason"] == "bench_landing_unverified"


def test_stage_change_breaks_an_otherwise_valid_sequence(run_shop):
    rows, sent, _ = run_shop(count=2, mode="round", samples=5)
    assert len(sent) == 1 and sent[0][2] == 1
    assert rows[2]["shopSequence"]["reason"] == "round_changed"
    assert not rows[3]["executed"]


def test_incomplete_receipt_is_observation_only_until_complete(run_shop):
    rows, sent, _ = run_shop(count=2, mode="partial_read", samples=7)
    assert [r["frame"] for r in rows if r["executed"]] == [1, 4]
    assert rows[2]["shopPlan"]["reason"] == "incomplete_hud" and "liveReceipt" not in rows[2]
    assert rows[3]["shopSequence"]["hudVerified"] and rows[5]["shopSequence"]["hudVerified"]


def test_scanner_metadata_is_not_a_policy_input(run_shop):
    rows, sent, _ = run_shop(count=2, mode="metadata")
    assert [r["frame"] for r in rows if r["executed"]] == [1, 3]


@pytest.mark.parametrize("mode", ["no_stage", "lost_next_stage"])
def test_missing_round_marker_never_permits_fast_continuation_or_repeats(run_shop, mode):
    rows, sent, _ = run_shop(count=2, mode=mode, samples=5)
    assert len(sent) == 1 and sent[0][2] == 1
    assert not rows[3]["executed"]


@pytest.mark.parametrize("mode,confirmed", [("last_ms", True), ("at_deadline", False)])
def test_full_shop_deadline_after_two_unchanged_reads(run_shop, mode, confirmed):
    rows, sent, _ = run_shop(mode=mode, count=1, samples=6)
    assert len(sent) == 1 and sent[0][2] == 1
    assert [r["frame"] for r in rows if "liveReceipt" in r] == [4]
    assert rows[4]["liveReceipt"]["confirmed"] is confirmed, {
        k: rows[4].get(k) for k in ("missing", "captureError", "shopPlan", "unresolvedPlan", "captureMonotonicSeconds")
    }
    if confirmed:
        assert rows[4]["shopSequence"]["hudVerified"] is True
    else:
        assert rows[4]["unresolvedPlan"]["status"] == "unknown"


def test_capture_gap_is_not_a_shop_confirmation(run_shop):
    rows, sent, _ = run_shop(mode="capture_gap", count=1, samples=6)
    assert len(sent) == 1 and rows[4]["missing"] == "capture_timeout"
    assert rows[4]["liveReceipt"]["confirmed"] is False


def test_normal_stops_at_level_ten(run_shop):
    rows, sent, _ = run_shop(mode="cap", count=6, samples=8)
    assert len(sent) == 2 and all(s[2] == 1 for s in sent)
    assert [r["decision"]["xpClicks"] for r in rows if r["executed"]] == [2, 1]
    assert rows[4]["hud"]["level"] == 10 and rows[4]["liveReceipt"]["confirmed"] is True
    assert not any(r["executed"] for r in rows[4:])


def test_dispatcher_rechecks_cap_between_a_confirmed_step_and_the_next():
    import runner_batch_offline as runner
    intent = runner.Intent("xp", "3-5", (runner.Step("level", 4),)*3, level_cap=10)
    def view(ms, gold, level, xp):
        return runner.Frame(ms, "3-5", runner.PHASE_OK, True,
                            dict(hudDetected=True, shopSlots=[{"kind": "empty"}]*5, xpPrice=4,
                                 gold=gold, level=level, xp={"current": xp, "needed": 20}), (), True)
    state = runner.new_state(intent, view(0, 16, 9, 2))
    state, _ = runner.advance(state, view(100, 16, 9, 2))
    receipt = runner.Receipt("xp", "3-5", 0, "level", None, "ok", 110)
    state, ack = runner.advance(state, view(120, 12, 9, 6), [receipt])
    assert ack.status == "confirmed"
    state, stopped = runner.advance(state, view(130, 12, 10, 0))
    assert stopped.reason == "xp_capped" and state.issued == (0,) and stopped.action is None


def test_round_continuity_rejects_single_pixels_banners_and_obscured_markers():
    from PIL import Image
    from normal_shop_steps import round_token
    empty = Image.new("RGB", (62, 28))
    assert round_token(empty) is None
    for kind in ("speck", "bar", "digit", "no_separator"):
        crop = empty.copy()
        draw = ImageDraw.Draw(crop)
        if kind == "speck":
            draw.point((10, 15), fill="white")
        elif kind == "bar":
            draw.rectangle((15, 11, 40, 16), fill="white")
        else:
            draw.text((18, 4), "3" if kind == "digit" else "32", fill="white")
        assert round_token(crop) is None, kind
    image = empty.copy()
    ImageDraw.Draw(image).text((18, 4), "3-2", fill="white")
    assert round_token(image) and round_token(image.copy()) == round_token(image)
