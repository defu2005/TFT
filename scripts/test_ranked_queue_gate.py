import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ranked_queue_gate as gate  # noqa: E402


def test_normalize_handles_case_and_spaces():
    assert gate.normalize("  normal \n") == "NORMAL"
    assert gate.normalize(None) == ""


def test_normal_is_allowed_when_only_its_label_is_read():
    d = gate.decide_queue(gate.NORMAL, {gate.NORMAL: "NORMAL", gate.RANKED: None}, manual=False)
    assert d.allowed and d.reason == "ok"


def test_normal_label_matches_runner_box():
    # Khóa giá trị với scripts/live_normal_runner.py để hai nơi không lệch nhau.
    import live_normal_runner as runner
    text, box = runner.LABELS[runner.NORMAL]
    assert gate.VERIFIED_LABELS[gate.NORMAL] == gate.ModeLabel(text, box)


def test_normal_refused_when_label_not_read():
    d = gate.decide_queue(gate.NORMAL, {gate.NORMAL: None}, manual=False)
    assert not d.allowed and d.reason == "requested_label_not_seen"


def test_ranked_refused_while_label_unverified_even_with_manual():
    seen = {gate.NORMAL: None, gate.RANKED: "RANKED"}
    d = gate.decide_queue(gate.RANKED, seen, manual=True)
    assert not d.allowed and d.reason == "label_unverified:ranked"


@pytest.fixture
def ranked_verified(monkeypatch):
    # Chỉ dùng trong test: nhãn Ranked giả để kiểm các nhánh còn lại. Không đưa vào mã sản xuất.
    fake = dict(gate.VERIFIED_LABELS)
    fake[gate.RANKED] = gate.ModeLabel("RANKED", (0, 0, 10, 10))
    monkeypatch.setattr(gate, "VERIFIED_LABELS", fake)


def test_ranked_refused_without_manual(ranked_verified):
    d = gate.decide_queue(gate.RANKED, {gate.RANKED: "RANKED", gate.NORMAL: None}, manual=False)
    assert not d.allowed and d.reason == "ranked_requires_manual"


def test_ranked_allowed_with_manual_when_only_ranked_seen(ranked_verified):
    d = gate.decide_queue(gate.RANKED, {gate.RANKED: "RANKED", gate.NORMAL: None}, manual=True)
    assert d.allowed


def test_cross_mode_refused_when_both_labels_seen(ranked_verified):
    seen = {gate.RANKED: "RANKED", gate.NORMAL: "NORMAL"}
    d = gate.decide_queue(gate.RANKED, seen, manual=True)
    assert not d.allowed and d.reason == "cross_mode_label_seen:normal"


def test_normal_refused_when_ranked_label_seen(ranked_verified):
    seen = {gate.NORMAL: "NORMAL", gate.RANKED: "RANKED"}
    d = gate.decide_queue(gate.NORMAL, seen, manual=False)
    assert not d.allowed and d.reason == "cross_mode_label_seen:ranked"


def test_unknown_mode_refused():
    d = gate.decide_queue("double_up", {}, manual=True)
    assert not d.allowed and d.reason == "unknown_mode"
