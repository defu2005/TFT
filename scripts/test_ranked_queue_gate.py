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
    # Khóa giá trị với scripts/live_normal_runner.py để hai nơi không lệch nhau, theo từng bước.
    import live_normal_runner as runner
    for step, key in ((gate.SELECT, runner.NORMAL), (gate.LOBBY, "NORMAL_LOBBY"), (gate.OFFER, "NORMAL_OFFER"),
                      (gate.RESULT, "NORMAL_RESULT")):
        text, box = runner.LABELS[key]
        assert gate.VERIFIED_LABELS[(gate.NORMAL, step)] == gate.ModeLabel(text, box)


def test_ranked_has_no_verified_label_at_any_step():
    assert all(gate.VERIFIED_LABELS[(gate.RANKED, step)] is None for step in gate.STEPS)


def test_normal_refused_when_label_not_read():
    d = gate.decide_queue(gate.NORMAL, {gate.NORMAL: None}, manual=False)
    assert not d.allowed and d.reason == "requested_label_not_seen"


def test_ranked_refused_while_label_unverified_even_with_manual():
    seen = {gate.NORMAL: None, gate.RANKED: "RANKED"}
    d = gate.decide_queue(gate.RANKED, seen, manual=True)
    assert not d.allowed and d.reason == "label_unverified:ranked"


@pytest.fixture
def ranked_verified(monkeypatch):
    # Chỉ dùng trong test: nhãn Ranked giả ở cả ba bước để kiểm các nhánh còn lại. Không đưa vào mã sản xuất.
    fake = dict(gate.VERIFIED_LABELS)
    for step in gate.STEPS:
        fake[(gate.RANKED, step)] = gate.ModeLabel("RANKED", (0, 0, 10, 10))
    monkeypatch.setattr(gate, "VERIFIED_LABELS", fake)


def test_ranked_label_at_select_only_still_refused_in_lobby_offer_result(monkeypatch):
    # Nhãn Ranked giả chỉ có ở màn chọn: sảnh và lời mời vẫn chưa được đo.
    fake = dict(gate.VERIFIED_LABELS)
    fake[(gate.RANKED, gate.SELECT)] = gate.ModeLabel("RANKED", (0, 0, 10, 10))
    monkeypatch.setattr(gate, "VERIFIED_LABELS", fake)
    seen = {gate.RANKED: "RANKED", gate.NORMAL: None}
    assert gate.decide_queue(gate.RANKED, seen, manual=True, step=gate.SELECT).allowed
    for step in (gate.LOBBY, gate.OFFER, gate.RESULT):
        d = gate.decide_queue(gate.RANKED, seen, manual=True, step=step)
        assert not d.allowed and d.reason == "label_unverified:ranked"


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


def test_unknown_step_refused():
    d = gate.decide_queue(gate.NORMAL, {gate.NORMAL: "NORMAL"}, manual=False, step="endgame")
    assert not d.allowed and d.reason == "unknown_step:endgame"


def test_default_step_is_lobby_and_refuses_cross_mode(ranked_verified):
    # Gọi không kèm step vẫn dùng quy tắc sảnh (chặt hơn).
    d = gate.decide_queue(gate.NORMAL, {gate.NORMAL: "NORMAL", gate.RANKED: "RANKED"}, manual=False)
    assert not d.allowed and d.reason == "cross_mode_label_seen:ranked"


def test_select_step_allows_both_labels_side_by_side(ranked_verified):
    seen = {gate.RANKED: "RANKED", gate.NORMAL: "NORMAL"}
    d = gate.decide_queue(gate.RANKED, seen, manual=True, step=gate.SELECT)
    assert d.allowed and d.reason == "ok"


def test_select_step_still_needs_requested_label(ranked_verified):
    seen = {gate.RANKED: None, gate.NORMAL: "NORMAL"}
    d = gate.decide_queue(gate.RANKED, seen, manual=True, step=gate.SELECT)
    assert not d.allowed and d.reason == "requested_label_not_seen"


@pytest.mark.parametrize("step", [gate.LOBBY, gate.OFFER, gate.RESULT])
def test_ranked_request_refused_when_normal_label_seen(ranked_verified, step):
    # Chiều ngược: yêu cầu Ranked nhưng sảnh đang Normal.
    seen = {gate.RANKED: "RANKED", gate.NORMAL: "NORMAL"}
    d = gate.decide_queue(gate.RANKED, seen, manual=True, step=step)
    assert not d.allowed and d.reason == "cross_mode_label_seen:normal"


@pytest.mark.parametrize("step", [gate.LOBBY, gate.OFFER, gate.RESULT])
def test_ranked_request_allowed_only_when_normal_label_absent(ranked_verified, step):
    seen = {gate.RANKED: "RANKED", gate.NORMAL: None}
    d = gate.decide_queue(gate.RANKED, seen, manual=True, step=step)
    assert d.allowed


@pytest.mark.parametrize("step", [gate.LOBBY, gate.OFFER, gate.RESULT])
def test_normal_request_refused_when_ranked_label_seen_in_lobby_steps(ranked_verified, step):
    seen = {gate.NORMAL: "NORMAL", gate.RANKED: "RANKED"}
    d = gate.decide_queue(gate.NORMAL, seen, manual=False, step=step)
    assert not d.allowed and d.reason == "cross_mode_label_seen:ranked"


@pytest.mark.parametrize("step", [gate.LOBBY, gate.OFFER, gate.RESULT])
def test_wrong_queue_missing_requested_label_refused_both_directions(ranked_verified, step):
    # Ca sai hàng chờ thật: không thấy nhãn được yêu cầu, chỉ thấy nhãn kia (hoặc ngược lại).
    d = gate.decide_queue(gate.RANKED, {gate.RANKED: None, gate.NORMAL: "NORMAL"}, manual=True, step=step)
    assert not d.allowed and d.reason == "requested_label_not_seen"
    d = gate.decide_queue(gate.NORMAL, {gate.NORMAL: None, gate.RANKED: "RANKED"}, manual=False, step=step)
    assert not d.allowed and d.reason == "requested_label_not_seen"


def test_ranked_still_refused_at_every_step_without_verified_label():
    for step in gate.STEPS:
        d = gate.decide_queue(gate.RANKED, {gate.RANKED: "RANKED", gate.NORMAL: None}, manual=True, step=step)
        assert not d.allowed and d.reason == "label_unverified:ranked"
