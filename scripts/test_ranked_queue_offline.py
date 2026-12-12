"""Read-only regression for the unmerged queue gate at 9ca8515278.

Run pytest on this file in a clone containing that commit. For the optional
local replay, set TFT_QUEUE_OFFLINE_DIR to the 15 PNGs and offline-ocr.json.
No OCR engine, live runner, client connection or input device is used here.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import subprocess
import sys
from dataclasses import dataclass, replace

import pytest


REV = "9ca85152786636e0ff39677c4596d1df108a86a0"
GATE_SHA256 = "f3d91fabf65e859e53ae0ae74bffbff0f3553189cc5d377d6dac1a07d0e03a24"
REPORT_SHA256 = "9e6343c8247b35c65add12224012b099a26ef9e08ac4ef012f922c28eec6fbc9"
BOXES = {
    "NORMAL": [662, 483, 744, 510],
    "RANKED": [980, 483, 1062, 510],
    "NORMAL_LOBBY": [68, 12, 161, 42],  # same physical title box for either mode
    "START": [1653, 969, 1771, 1009],
    "WELCOME": [890, 345, 1212, 387],
}


@pytest.fixture(scope="module")
def gate(tmp_path_factory):
    # The gate lives on a different branch. Never fetch or run an unpinned file.
    try:
        src = subprocess.check_output(
            ["git", "show", f"{REV}:scripts/ranked_queue_gate.py"],
            cwd=Path(__file__).resolve().parent, stderr=subprocess.DEVNULL,
            env={**os.environ, "GIT_NO_LAZY_FETCH": "1"},
        )
    except (FileNotFoundError, subprocess.CalledProcessError):
        pytest.skip("offline integration requires the local gate commit 9ca8515278")
    assert hashlib.sha256(src).hexdigest() == GATE_SHA256
    path = tmp_path_factory.mktemp("queue_gate") / "frozen_gate.py"
    path.write_bytes(src)
    spec = importlib.util.spec_from_file_location("_queue_gate_9ca8515278", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
        original = module.VERIFIED_LABELS.copy()
        yield module
        assert module.VERIFIED_LABELS == original
    finally:
        sys.modules.pop(spec.name, None)


@pytest.fixture
def candidate(gate, monkeypatch):
    # Hypothetical labels in the isolated test module only. No Ranked offer/result.
    labels = gate.VERIFIED_LABELS.copy()
    for step, key in [(gate.SELECT, "RANKED"), (gate.LOBBY, "NORMAL_LOBBY")]:
        labels[gate.RANKED, step] = gate.ModeLabel("RANKED", tuple(BOXES[key]))
    monkeypatch.setattr(gate, "VERIFIED_LABELS", labels)
    return gate


@dataclass(frozen=True)
class Frame:
    # Locale and unobstructed view are supplied evidence, not inferred by the gate.
    size: tuple[int, int]
    locale: str | None
    unobstructed: bool | None
    normal: str | None = ""
    ranked: str | None = ""
    lobby: str | None = ""
    start: str | None = ""
    welcome: str | None = ""


SELECTOR = Frame((1920, 1080), "en", True, normal="NORMAL", ranked="RANKED")
LOBBY = Frame((1920, 1080), "en", True, lobby="NORMAL", start="START")


def evidence(frame, step):
    """Additional preconditions for the two observed screens, outside decide_queue."""
    if frame.size != (1920, 1080) or frame.locale != "en":
        return None
    if frame.unobstructed is not True or frame.welcome is None or "WELCOME" in frame.welcome.upper():
        return None
    normal, ranked, title, start = (
        (text or "").strip().upper() for text in (frame.normal, frame.ranked, frame.lobby, frame.start)
    )
    if step == "select":
        if title or start or (normal, ranked) != ("NORMAL", "RANKED"):
            return None
        return {"normal": normal, "ranked": ranked}
    if step == "lobby":
        if normal in ("NORMAL", "RANKED") or ranked in ("NORMAL", "RANKED"):
            return None
        if title in ("NORMAL", "RANKED") and start == "START":
            # Read this box once. Never assign the requested mode to a blank title.
            return {title.lower(): title}
    return None


def check(gate, frame, step, mode, *, manual=False):
    seen = evidence(frame, step)
    return seen is not None and gate.decide_queue(mode, seen, step=step, manual=manual).allowed


@pytest.mark.parametrize("frame,step", [
    (replace(SELECTOR, normal=""), "select"),
    (replace(SELECTOR, ranked=""), "select"),
    (replace(SELECTOR, normal="RANKED", ranked="NORMAL"), "select"),
    (replace(SELECTOR, lobby="NORMAL"), "select"),
    (replace(SELECTOR, welcome="WELCOME TO RANKED!"), "select"),
    (replace(LOBBY, welcome="WELCOME TO RANKED!"), "lobby"),
    (replace(LOBBY, lobby="NORMAL RANKED"), "lobby"),
    (replace(LOBBY, lobby=""), "lobby"),
    (replace(LOBBY, start=""), "lobby"),
    (replace(LOBBY, start="STARL"), "lobby"),
    (replace(LOBBY, start=None), "lobby"),
    (replace(LOBBY, welcome=None), "lobby"),
    (replace(LOBBY, ranked="RANKED"), "lobby"),
    (SELECTOR, "lobby"), (LOBBY, "select"), (LOBBY, "offer"), (LOBBY, "result"),
])
def test_incomplete_conflicting_or_wrong_screen(frame, step):
    assert evidence(frame, step) is None


@pytest.mark.parametrize("frame,step", [(SELECTOR, "select"), (LOBBY, "lobby")])
def test_only_supported_context_with_visible_controls(frame, step):
    assert evidence(frame, step) is not None
    for change in (dict(size=(2400, 1080)), dict(size=(1920, 1079)), dict(locale="vi"),
                   dict(locale=None), dict(unobstructed=False), dict(unobstructed=None)):
        assert evidence(replace(frame, **change), step) is None


def test_frozen_gate_alone_does_not_check_start_or_ranked_coverage(gate):
    assert gate.decide_queue("normal", {"normal": "NORMAL"}, manual=False).allowed
    assert not check(gate, replace(LOBBY, start="STARL"), "lobby", "normal")
    for step in gate.STEPS:
        decision = gate.decide_queue("ranked", {"ranked": "RANKED"}, step=step, manual=True)
        assert not decision.allowed and decision.reason == "label_unverified:ranked"


def test_candidate_never_relaxes_manual_or_later_steps(candidate):
    assert check(candidate, SELECTOR, "select", "normal")
    for frame, step in [(SELECTOR, "select"), (replace(LOBBY, lobby="RANKED"), "lobby")]:
        assert check(candidate, frame, step, "ranked", manual=True)
        assert not check(candidate, frame, step, "ranked")
    for step in ("offer", "result"):
        assert candidate.VERIFIED_LABELS["ranked", step] is None
        assert not candidate.decide_queue("ranked", {"ranked": "RANKED"}, manual=True, step=step).allowed


def test_lobby_title_cannot_authorize_the_other_queue(candidate):
    both = {"normal": "NORMAL", "ranked": "RANKED"}
    for mode in candidate.MODES:
        assert not candidate.decide_queue(mode, both, step="lobby", manual=True).allowed
        other = "RANKED" if mode == "normal" else "NORMAL"
        assert not check(candidate, replace(LOBBY, lobby=other), "lobby", mode, manual=True)


def first_confirmed_lobby(gate, observations, selected_at, mode):
    """After a selection, only a newer lobby observation can confirm the transition."""
    if not math.isfinite(selected_at):
        return None
    last_seen = selected_at
    for captured, frame in observations:
        if not math.isfinite(captured) or captured <= last_seen:
            continue
        last_seen = captured
        seen = evidence(frame, "lobby")
        if seen is not None:
            # A clean but contradictory title ends this attempt.
            decision = gate.decide_queue(mode, seen, step="lobby", manual=True)
            return captured if decision.allowed else None
    return None


def test_delayed_transition_requires_fresh_evidence_and_never_reselects(candidate):
    ranked = replace(LOBBY, lobby="RANKED")
    pending = [(0.0, ranked), (1.5, SELECTOR), (1.4, ranked), (1.5, ranked),
               (1.7, replace(ranked, unobstructed=False)), (float("nan"), ranked)]
    assert first_confirmed_lobby(candidate, pending, 0.0, "ranked") is None
    assert first_confirmed_lobby(candidate, pending + [(2.1, ranked)], 0.0, "ranked") == 2.1
    conflict = pending + [(1.8, LOBBY), (2.1, ranked)]
    assert first_confirmed_lobby(candidate, conflict, 0.0, "ranked") is None


def test_local_single_session_replay(candidate):
    location = os.getenv("TFT_QUEUE_OFFLINE_DIR")
    if not location or not (Path(location) / "offline-ocr.json").is_file():
        pytest.skip("optional local queue samples absent")
    root = Path(location)
    data = (root / "offline-ocr.json").read_bytes()
    assert hashlib.sha256(data).hexdigest() == REPORT_SHA256
    report = json.loads(data)
    assert report["n_sessions"] == 1 and report["boxes"] == BOXES
    assert report["size"] == [1920, 1080]
    expected = {f"{group}-{i}.png" for group in ("select", "restore", "normal", "ranked", "welcome")
                for i in range(3)}
    assert set(report["frames"]) == expected
    if not all((root / name).is_file() for name in expected):
        pytest.skip("optional local queue screenshots incomplete")
    for name, record in report["frames"].items():
        assert hashlib.sha256((root / name).read_bytes()).hexdigest() == record["sha256"]
        texts = record["labels"]
        # English layout reviewed in this pinned session. WELCOME detection is
        # exercised on the actual OCR, not derived from the expected filename.
        frame = Frame(tuple(report["size"]), "en", True, texts["NORMAL"], texts["RANKED"],
                      texts["NORMAL_LOBBY"], texts["START"], texts["WELCOME"])
        allowed = {(mode, step) for mode in candidate.MODES for step in candidate.STEPS
                   if check(candidate, frame, step, mode, manual=True)}
        group = name.split("-")[0]
        if group in ("select", "restore"):
            assert allowed == {("normal", "select"), ("ranked", "select")}, name
        elif group == "welcome" or name == "normal-0.png":
            assert not allowed, name
            if group == "welcome":
                assert texts["WELCOME"] == "WELCOME TO RANKED!"
            else:
                assert texts["START"] == "STARL"
        else:
            assert allowed == {(group, "lobby")}, name
