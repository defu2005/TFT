import io
import json
import shutil
import subprocess
from types import SimpleNamespace

from PIL import Image
import pytest

import live_normal_runner as runner
import live_normal_series as series
from live_normal_runner import NORMAL, START, MATCH_FOUND, ACCEPT, PLAY, lobby_step, audit_payload


def test_lobby_only_joins_normal_and_accepts_a_normal_offer():
    assert lobby_step(set()) is None
    assert lobby_step({START}) is None
    assert lobby_step({ACCEPT, MATCH_FOUND}) is None
    assert lobby_step({PLAY}) == PLAY
    assert lobby_step({PLAY, NORMAL}) == NORMAL
    assert lobby_step({"NORMAL_LOBBY", START}) == START
    assert lobby_step({"NORMAL_OFFER", ACCEPT, MATCH_FOUND}) == ACCEPT
    assert lobby_step({"NORMAL_OFFER", ACCEPT}) is None
    assert lobby_step({runner.PLAY_AGAIN}) is None
    assert lobby_step({"NORMAL_RESULT", runner.PLAY_AGAIN}) == runner.PLAY_AGAIN
    assert lobby_step({"YOU_FINISHED", runner.EXIT_NOW}) == runner.EXIT_NOW


def test_series_requeues_only_after_a_verified_xhigh_audit(monkeypatch, tmp_path):
    match = tmp_path / "match"
    match.mkdir()
    evidence_path = match / "audit-input.json"
    evidence = {"placement": 7, "requiresLocalReview": True, "stopReason": "match_result_confirmed",
                "lobbyEvidence": {"verifiedGameEntryFrames": 2}, "videoEvidence": {"encoderExitCode": 0}}
    evidence_path.write_text(json.dumps(evidence), encoding="utf-8")
    (match / "gateway-audit.json").write_text(
        '{"status":"verified","thinkingMode":"extra_high","text":"reviewed"}', encoding="utf-8")
    completed = {"state": "completed", "id": "first", "output": str(match),
                 "result": {"reason": "match_result_confirmed", "placement": 7}}
    assert series.classify_match(completed) is None
    (match / "match.mp4").write_bytes(b"test")
    evidence["placement"] = 4
    evidence_path.write_text(json.dumps(evidence), encoding="utf-8")
    assert series.classify_match(completed) is None
    evidence["placement"] = 7
    evidence_path.write_text(json.dumps(evidence), encoding="utf-8")
    states = iter([{"state": "idle"}, {"state": "running", "id": "first"}, completed,
                   completed, {"state": "running", "id": "second"}, {"state": "failed", "id": "second"}])
    starts = []

    def request(path, token=None):
        if path == "/api/status":
            return {"live": next(states), "token": "local"}
        starts.append((path, token))

    monkeypatch.setattr(series, "request", request)
    monkeypatch.setattr(series.time, "sleep", lambda _: None)
    output = tmp_path / "series"
    series.run_series(3, output)
    rows = [json.loads(row) for row in (output / "series.jsonl").read_text().splitlines()]
    assert len(starts) == 2
    assert [row["event"] for row in rows] == ["started", "audited", "started", "stopped"]
    assert rows[1]["requiresLocalReview"] is True


def test_pinned_lobby_receives_only_the_normal_matchmaking_sequence(monkeypatch):
    normal_result, normal_lobby, offer, declined, blank, loading = [Image.new("RGB", runner.SIZE) for _ in range(6)]
    labels = {id(normal_result): {"NORMAL_RESULT", runner.PLAY_AGAIN}, id(normal_lobby): {"NORMAL_LOBBY", START},
              id(offer): {"NORMAL_OFFER", MATCH_FOUND, ACCEPT}, id(declined): {runner.READY_DECLINED},
              id(blank): set(), id(loading): {"GAME_ENTRY"}}
    capture = SimpleNamespace(read=None)
    frames = iter((normal_result, normal_result, normal_lobby, normal_lobby, offer, offer, blank, blank,
                   declined, declined, normal_lobby, normal_lobby, offer, offer, loading, loading))
    capture.read = lambda: next(frames)
    monkeypatch.setattr(runner, "read_label", lambda frame, key, _: key in labels[id(frame)])
    monkeypatch.setattr(runner.time, "sleep", lambda _: None)
    dispatched = []
    mouse = SimpleNamespace(dispatch=lambda action, _, **kwargs: dispatched.append(action["gesture"]["target"]))
    log = io.StringIO()
    runner.join_normal(capture, mouse, None, log, 30)
    assert dispatched == ["normal-lobby:PLAY AGAIN", "normal-lobby:START", "normal-lobby:ACCEPT!",
                          "normal-lobby:READY_DECLINED", "normal-lobby:START", "normal-lobby:ACCEPT!"]
    terminal = json.loads(log.getvalue().splitlines()[-1])
    assert terminal["event"] == "left_normal_lobby_after_accept" and terminal["verifiedGameEntryFrames"] == 2


def test_operator_stop_between_lobby_read_and_dispatch_sends_no_click(monkeypatch):
    frame = Image.new("RGB", runner.SIZE)
    capture = SimpleNamespace(read=lambda: frame)
    def refuse_click(*args, **kwargs):
        pytest.fail("Operator stop must prevent lobby dispatch")
    mouse = SimpleNamespace(dispatch=refuse_click)
    monkeypatch.setattr(runner, "read_label", lambda frame, key, _: key == NORMAL)
    checks = iter((False, True))
    assert not runner.join_normal(capture, mouse, None, io.StringIO(), 10,
                                  stop_requested=lambda: next(checks))


def test_lobby_waits_for_foreground_and_rechecks_ready_offer(monkeypatch):
    offer, loading = [Image.new("RGB", runner.SIZE) for _ in range(2)]
    frames = iter((None, offer, None, offer, offer, loading, loading))
    capture = SimpleNamespace(read=lambda: next(frames), lost=False)
    labels = {id(offer): {"NORMAL_OFFER", MATCH_FOUND, ACCEPT}, id(loading): {"GAME_ENTRY"}}
    monkeypatch.setattr(runner, "read_label", lambda frame, key, _: key in labels[id(frame)])
    monkeypatch.setattr(runner.time, "sleep", lambda _: None)
    dispatched = []
    mouse = SimpleNamespace(dispatch=lambda action, _, **kwargs: dispatched.append(action["gesture"]["target"]))
    log = io.StringIO()

    assert runner.join_normal(capture, mouse, None, log, 30)
    assert dispatched == ["normal-lobby:ACCEPT!"]
    events = [json.loads(line)["event"] for line in log.getvalue().splitlines()]
    assert events[:4] == ["lobby_capture_waiting", "lobby_capture_resumed"] * 2


def test_audit_contains_only_compact_game_evidence_and_keeps_unconfirmed_actions():
    event = {
        "frame": 12, "executed": True, "windowHandle": 1234, "playerName": "private",
        "decisionSource": "checkpoint", "hud": {"gold": 12, "hp": 42, "ocr": ["private"]},
        "shopPlan": {"gesture": {"action": "buy", "target": "shop:2"}, "offer": {"id": "elise"}},
    }
    receipt = {"frame": 13, "liveReceipt": {"actionFrame": 12, "confirmed": False}, "missing": "view_unverified"}
    payload = audit_payload({"placement": 5, "interventions": None, "stopReason": "match_result_confirmed"},
                            iter((event, receipt)))
    assert payload["actions"][0]["receipt"]["confirmed"] is False
    assert payload["actions"][0]["target"] == "shop:2"
    assert "private" not in str(payload) and "windowHandle" not in str(payload)
    assert payload["requiresLocalReview"]


def test_audit_short_match_lists_all_actions_in_order_with_field_evidence():
    events = []
    for i in range(26):
        frame = i * 2
        plan = {"gesture": {"action": "buy", "target": "shop:0"}}
        key = "shopPlan"
        if i == 12:
            key = "fieldPlan"
            plan = {"gesture": {"action": "position", "target": "bench:0"},
                    "destinationBox": [1190, 607, 1245, 671]}
        events.append({"frame": frame, "executed": True, "decisionSource": "checkpoint", key: plan})
        receipt = {"frame": frame + 1, "liveReceipt": {"actionFrame": frame, "confirmed": True}}
        if i == 12:
            receipt["fieldOutcome"] = {"plannedAt": frame, "status": "matches_proposal",
                                       "observedPoint": [1230, 643], "unitIdentityVerified": False}
        events.append(receipt)
    payload = audit_payload({"placement": 5, "interventions": 0}, events)
    assert [item["frame"] for item in payload["actions"]] == list(range(0, 52, 2))
    assert payload["omittedActions"] == 0 and payload["confirmedActions"] == 26
    assert payload["actions"][12]["destinationBox"] == [1190, 607, 1245, 671]
    assert payload["actions"][12]["receipt"]["observedPoint"] == [1230, 643]


def test_audit_measures_control_gaps_from_capture_times():
    events = [
        {"frame": 0, "captureMonotonicSeconds": 10, "missing": "phase_unverified"},
        {"frame": 1, "captureMonotonicSeconds": 11, "missing": "recovery_waiting",
         "recovery": {"status": "waiting", "reason": "augment_feedback_timeout"}},
        {"frame": 2, "captureMonotonicSeconds": 17, "missing": "recovery_waiting",
         "recovery": {"status": "waiting", "reason": "augment_feedback_timeout"}},
        {"frame": 3, "captureMonotonicSeconds": 19,
         "recovery": {"status": "resumed", "reason": "augment_feedback_timeout"}},
        {"frame": 4, "captureMonotonicSeconds": 21, "missing": "foreground_unavailable"},
        {"frame": 5, "captureMonotonicSeconds": 25, "missing": "foreground_unavailable"},
    ]
    coverage = audit_payload({}, events)["controlCoverage"]
    assert coverage["longestRecoveryWaitSeconds"] == 8
    assert coverage["longestForegroundUnavailableSeconds"] == 4
    assert coverage["checkpointObservationSeconds"] == 15


def test_audit_includes_lobby_receipts_and_recorder_gaps(tmp_path):
    def write(name, rows):
        (tmp_path / name).write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")

    write("lobby.jsonl", [
        {"event": "lobby_dispatch", "action": START, "private": "discard"},
        {"event": "lobby_dispatch", "action": ACCEPT},
        {"event": "left_normal_lobby_after_accept", "verifiedGameEntryFrames": 2},
    ])
    write("video-frames.jsonl", [
        {"frame": 0, "videoSeconds": 0, "capturedMonotonicSeconds": 20},
        {"event": "held_video_frame", "fromFrame": 1, "untilFrame": 4},
        {"frame": 4, "videoSeconds": 1, "capturedMonotonicSeconds": 21},
        {"event": "video_finished", "encoderExitCode": 0, "droppedFrames": 0},
    ])
    write("operator-events.jsonl", [{"event": "orchestrator_focus_restore", "private": "discard"}])
    payload = runner.read_audit_payload(tmp_path)
    assert payload["lobbyEvidence"] == {"normalDispatches": [START, ACCEPT], "verifiedGameEntryFrames": 2}
    assert payload["videoEvidence"] == {"encoderExitCode": 0, "droppedFrames": 0,
                                        "lastVideoSeconds": 1, "longestHeldVideoFrameSeconds": .75}
    assert payload["recordedOperatorActions"] == {"orchestrator_focus_restore": 1}
    assert "private" not in str(payload)


def test_video_retains_capture_timeline_across_hud_processing_gaps(tmp_path):
    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        pytest.skip("ffmpeg and ffprobe are needed for the video format smoke test")
    with runner.record_match(tmp_path, ffmpeg) as submit:
        submit(Image.new("RGB", runner.SIZE, "red"), 10.0)
        submit(Image.new("RGB", runner.SIZE, "blue"), 11.0)
    result = subprocess.run([ffprobe, "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries",
                             "stream=nb_read_frames", "-of", "json", str(tmp_path / "match.mp4")],
                            input=b"", capture_output=True, check=True)
    assert json.loads(result.stdout)["streams"][0]["nb_read_frames"] == "5"
    entries = [json.loads(line) for line in (tmp_path / "video-frames.jsonl").read_text().splitlines()]
    assert entries[1]["event"] == "held_video_frame" and entries[1]["untilFrame"] == 4
    assert entries[2]["capturedMonotonicSeconds"] == 11.0
    assert entries[-1]["encoderExitCode"] == 0
    video = (tmp_path / "match.mp4").read_bytes()
    assert video.index(b"moov") < video.index(b"moof") < video.index(b"mdat")


def test_gameplay_resume_requires_a_source_session_with_zero_input(tmp_path, monkeypatch):
    (tmp_path / "runner").mkdir()
    (tmp_path / "lobby.jsonl").write_text('{"event":"left_normal_lobby_after_accept"}\n')
    (tmp_path / "runner/events.jsonl").write_text(json.dumps({
        "mode": "live_normal_batch", "windowHandle": 4, "windowPid": 8, "captureMonotonicSeconds": 192.0,
    }))
    summary = tmp_path / "runner/summary.json"
    summary.write_text('{"executedActions":1,"placement":null}')
    monkeypatch.setattr(runner.time, "perf_counter", lambda: 240.0)
    capture = SimpleNamespace(hwnd=4, pid=8)
    assert not runner.verify_resume(tmp_path, capture)
    assert runner.verify_resume(tmp_path, capture, observe_only=True)
    summary.write_text('{"executedActions":1,"counts":{"liveConfirmed":1},"stopReason":"capture_unavailable","placement":null}')
    assert runner.verify_resume(tmp_path, capture)
    summary.write_text('{"executedActions":2,"counts":{"liveConfirmed":1},"stopReason":"capture_unavailable","placement":null}')
    assert not runner.verify_resume(tmp_path, capture)
    summary.write_text('{"executedActions":0,"placement":null}')
    assert runner.verify_resume(tmp_path, capture)
    assert not runner.verify_resume(tmp_path, SimpleNamespace(hwnd=4, pid=9))


def test_explicit_recovery_requires_recent_trace_same_checkpoint_and_clean_stop(tmp_path, monkeypatch):
    import hashlib

    (tmp_path / "runner").mkdir()
    (tmp_path / "lobby.jsonl").write_text('{"event":"left_normal_lobby_after_accept"}\n')
    checkpoint = tmp_path / "weights"
    checkpoint.write_bytes(b"checkpoint")
    first = dict(mode="live_normal_batch", windowHandle=4, windowPid=8, captureMonotonicSeconds=190)
    action = dict(executed=True, captureMonotonicSeconds=210, hud={"gold": 8})
    last = dict(captureMonotonicSeconds=228, recovery={"status": "waiting"})
    (tmp_path / "runner/events.jsonl").write_text("".join(json.dumps(e)+"\n" for e in (first, action, last)))
    summary = dict(executedActions=1, stopReason="operator_stop", placement=None,
                   checkpointSha256=hashlib.sha256(checkpoint.read_bytes()).hexdigest())
    (tmp_path / "runner/summary.json").write_text(json.dumps(summary))
    monkeypatch.setattr(runner.time, "perf_counter", lambda: 240)
    capture = SimpleNamespace(hwnd=4, pid=8)
    assert not runner.verify_resume(tmp_path, capture)
    assert runner.verify_resume(tmp_path, capture, recovery=True)
    assert runner.closed_recovery_seed(tmp_path, checkpoint) == action
    assert not runner.verify_resume(tmp_path, SimpleNamespace(hwnd=4, pid=9), recovery=True)
    monkeypatch.setattr(runner.time, "perf_counter", lambda: 410)
    assert runner.closed_recovery_seed(tmp_path, checkpoint) is None
    monkeypatch.setattr(runner.time, "perf_counter", lambda: 240)
    checkpoint.write_bytes(b"different checkpoint")
    assert runner.closed_recovery_seed(tmp_path, checkpoint) is None


def test_resume_after_normal_entry_without_started_checkpoint(tmp_path):
    source = [
        {"event": "left_normal_lobby_after_accept", "verifiedGameEntryFrames": 2, "monotonicSeconds": 100},
        {"event": "checkpoint_runner_started", "monotonicSeconds": 101},
    ]
    (tmp_path / "lobby.jsonl").write_text("".join(json.dumps(row) + "\n" for row in source))
    (tmp_path / "runner-console.log").touch()
    (tmp_path / "video-frames.jsonl").write_text('{"event":"video_finished","encoderExitCode":0}\n')
    capture = SimpleNamespace(same_window=lambda: True)
    assert runner.verify_unstarted_resume(tmp_path, capture, now=130, process_started=80)
    assert not runner.verify_unstarted_resume(tmp_path, capture, now=130, process_started=110)
    assert not runner.verify_unstarted_resume(tmp_path, capture, now=300, process_started=80)
    (tmp_path / "runner-console.log").write_text('{"executed": true}\n')
    assert not runner.verify_unstarted_resume(tmp_path, capture, now=130, process_started=80)


def test_failed_run_defers_audit_with_exception_type_and_never_calls_gateway(tmp_path, monkeypatch):
    import sys
    sys.path.insert(0, str(runner.ROOT / "tools/swarm-factory"))
    import web_gateway_client
    calls = []
    monkeypatch.setattr(web_gateway_client, "complete", lambda *args, **kwargs: calls.append(1))
    (tmp_path / "lobby.jsonl").write_text(json.dumps({"event": "checkpoint_runner_started"}) + "\n", encoding="utf-8")
    runner.audit_match(tmp_path, failure_type="RuntimeError")
    assert calls == []
    assert json.loads((tmp_path / "gateway-audit.json").read_text(encoding="utf-8")) == {
        "status": "deferred", "reason": "runner_failed:RuntimeError"}
    payload = json.loads((tmp_path / "audit-input.json").read_text(encoding="utf-8"))
    assert payload["runnerFailure"] == "RuntimeError" and payload["requiresLocalReview"] is True


def test_operator_event_writer_accepts_only_the_closed_set(tmp_path):
    runner.record_operator_event(tmp_path, "orchestrator_focus_restore")
    rows = [json.loads(line) for line in (tmp_path / "operator-events.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [row["event"] for row in rows] == ["orchestrator_focus_restore"]
    assert set(rows[0]) == {"monotonicSeconds", "event"}
    with pytest.raises(ValueError):
        runner.record_operator_event(tmp_path, "typed a personal note")
    with pytest.raises(FileNotFoundError):
        runner.record_operator_event(tmp_path / "missing", "orchestrator_focus_restore")


def test_failed_run_with_a_placement_is_still_deferred(tmp_path, monkeypatch):
    import sys
    sys.path.insert(0, str(runner.ROOT / "tools/swarm-factory"))
    import web_gateway_client
    calls = []
    monkeypatch.setattr(web_gateway_client, "complete", lambda *args, **kwargs: calls.append(1))
    (tmp_path / "lobby.jsonl").write_text("", encoding="utf-8")
    (tmp_path / "runner").mkdir()
    (tmp_path / "runner" / "summary.json").write_text(json.dumps(
        {"placement": 3, "stopReason": "match_result_confirmed", "interventions": None}), encoding="utf-8")
    runner.audit_match(tmp_path, failure_type="KeyboardInterrupt")
    assert calls == []
    assert json.loads((tmp_path / "gateway-audit.json").read_text(encoding="utf-8")) == {
        "status": "deferred", "reason": "runner_failed:KeyboardInterrupt"}


def test_finish_run_audit_keeps_the_original_error_and_raises_clean_success_errors(tmp_path, monkeypatch, capsys):
    def broken_audit(*args, **kwargs):
        raise OSError("disk full")
    monkeypatch.setattr(runner, "audit_match", broken_audit)
    runner.finish_run_audit(tmp_path, None, [], RuntimeError("runner failed"))
    assert "OSError" in capsys.readouterr().err
    (tmp_path / "runner").mkdir()
    (tmp_path / "runner" / "summary.json").write_text("{}", encoding="utf-8")
    with pytest.raises(OSError):
        runner.finish_run_audit(tmp_path, None, [], None)


def test_extra_bench_references_are_other_arenas_beside_the_planning_reference(tmp_path):
    for name in ("planning-reference.png", "planning-reference-forest.png", "empty-bench-reference.png",
                 "empty-bench-forest.png", "notes.txt"):
        (tmp_path / name).write_bytes(b"x")
    found = runner.extra_bench_references(tmp_path / "planning-reference.png")
    assert [path.name for path in found] == ["empty-bench-forest.png"]
