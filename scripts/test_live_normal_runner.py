import io
import json
import shutil
import subprocess
from types import SimpleNamespace

from PIL import Image
import pytest

import live_normal_runner as runner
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


def test_pinned_lobby_receives_only_the_normal_matchmaking_sequence(monkeypatch):
    normal_result, normal_lobby, offer, loading = [Image.new("RGB", runner.SIZE) for _ in range(4)]
    labels = {id(normal_result): {"NORMAL_RESULT", runner.PLAY_AGAIN}, id(normal_lobby): {"NORMAL_LOBBY", START},
              id(offer): {"NORMAL_OFFER", MATCH_FOUND, ACCEPT}, id(loading): set()}
    capture = SimpleNamespace(read=None)
    frames = iter((normal_result, normal_result, normal_lobby, normal_lobby, offer, offer, loading, loading))
    capture.read = lambda: next(frames)
    monkeypatch.setattr(runner, "read_label", lambda frame, key, _: key in labels[id(frame)])
    monkeypatch.setattr(runner.time, "sleep", lambda _: None)
    dispatched = []
    mouse = SimpleNamespace(dispatch=lambda action, _, **kwargs: dispatched.append(action["gesture"]["target"]))
    log = io.StringIO()
    runner.join_normal(capture, mouse, None, log, 30)
    assert dispatched == ["normal-lobby:PLAY AGAIN", "normal-lobby:START", "normal-lobby:ACCEPT!"]
    assert json.loads(log.getvalue().splitlines()[-1])["event"] == "left_normal_lobby_after_accept"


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


def test_video_retains_capture_timeline_across_hud_processing_gaps(tmp_path):
    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        pytest.skip("ffmpeg and ffprobe are needed for the video format smoke test")
    with runner.record_match(tmp_path, ffmpeg) as submit:
        submit(Image.new("RGB", runner.SIZE, "red"), 10.0)
        submit(Image.new("RGB", runner.SIZE, "blue"), 11.0)
    result = subprocess.run([ffprobe, "-v", "error", "-select_streams", "v:0", "-show_entries",
                             "stream=nb_frames", "-of", "json", str(tmp_path / "match.mp4")],
                            input=b"", capture_output=True, check=True)
    assert json.loads(result.stdout)["streams"][0]["nb_frames"] == "5"
    entries = [json.loads(line) for line in (tmp_path / "video-frames.jsonl").read_text().splitlines()]
    assert entries[1]["event"] == "held_video_frame" and entries[1]["untilFrame"] == 4
    assert entries[2]["capturedMonotonicSeconds"] == 11.0
    assert entries[-1]["encoderExitCode"] == 0
