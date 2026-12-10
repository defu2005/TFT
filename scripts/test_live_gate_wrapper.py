import json

import pytest

import live_gate_wrapper as gate


def test_start_only_when_idle_ram_and_quota_ok():
    assert gate.decide(12.0, 3000, {}, "2026-12-10") == ("start", "dat cac cong")


def test_wait_when_user_recently_active():
    action, _ = gate.decide(0.4, 3000, {}, "2026-12-10")
    assert action == "wait"


def test_wait_when_ram_below_threshold():
    action, _ = gate.decide(30.0, 1854, {}, "2026-12-10")
    assert action == "wait"


def test_no_daily_cap_any_more():
    ledger = {"days": {"2026-12-10": 8}}
    assert gate.decide(30.0, 3000, ledger, "2026-12-10") == ("start", "dat cac cong")


def test_waived_idle_still_needs_ram():
    assert gate.decide(float("inf"), 1500, {}, "2026-12-10")[0] == "wait"


def test_waived_idle_still_stops_after_two_failures():
    ledger = {"consecutive_failures": 2, "days": {}}
    assert gate.decide(float("inf"), 3000, ledger, "2026-12-10")[0] == "stop"


def test_waived_idle_starts_when_other_gates_pass():
    assert gate.decide(float("inf"), 3000, {}, "2026-12-10")[0] == "start"


def test_choose_tft_window_requires_exactly_one_handle():
    assert gate.choose_tft_window([101]) == 101
    assert gate.choose_tft_window([101, 202]) is None
    assert gate.choose_tft_window([]) is None


def test_stop_after_two_consecutive_failures():
    ledger = {"consecutive_failures": 2, "days": {}}
    assert gate.decide(30.0, 3000, ledger, "2026-12-10")[0] == "stop"


def test_unaudited_completion_is_not_a_failure():
    ledger = gate.record_outcome({"consecutive_failures": 1}, "completed_unaudited")
    assert ledger["consecutive_failures"] == 0


def test_failed_match_counts_and_resets_on_success():
    ledger = gate.record_outcome({"consecutive_failures": 0}, "failed")
    ledger = gate.record_outcome(ledger, "failed")
    assert ledger["consecutive_failures"] == 2
    ledger = gate.record_outcome(ledger, "completed_verified")
    assert ledger["consecutive_failures"] == 0


def test_screensaver_blocks_start():
    action, reason = gate.decide(30.0, 3000, {}, "2026-12-10", blocked_by="screensaver dang chay")
    assert action == "wait" and "screensaver" in reason


def test_foreground_must_be_tft_client():
    action, reason = gate.decide(30.0, 3000, {}, "2026-12-10", blocked_by="cua so TFT khong o tien canh")
    assert action == "wait" and "TFT" in reason


def test_is_tft_foreground_matches_client_pids_only():
    assert gate.is_tft_foreground(31756, {31756})
    assert not gate.is_tft_foreground(25120, {31756})
    assert not gate.is_tft_foreground(31756, set())


def test_wait_reason_is_stable_while_idle_changes():
    first = gate.decide(0.4, 3000, {}, "2026-12-10")[1]
    second = gate.decide(0.9, 3000, {}, "2026-12-10")[1]
    assert first == second


def test_min_ram_is_a_parameter():
    assert gate.decide(30.0, 1500, {}, "2026-12-10", min_ram_mb=1000)[0] == "start"


def test_seed_counts_today_and_failure_chain(tmp_path):
    def folder(name, events):
        d = tmp_path / name
        d.mkdir()
        (d / "series.jsonl").write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")
    folder("live-series-20261210-01", [{"event": "started"}, {"event": "stopped", "state": "failed"}])
    folder("live-series-20261210-02", [{"event": "started"}, {"event": "stopped", "state": "completed"}])
    folder("live-series-20261210-03", [{"event": "started"}, {"event": "stopped", "state": "stopped"}])
    folder("live-series-20261209-01", [{"event": "started"}, {"event": "audited"}])
    ledger = gate.seed_ledger_from_series(tmp_path, "2026-12-10")
    assert ledger["days"]["2026-12-10"] == 3
    assert ledger["outcomes"] == ["failed", "completed_unaudited", "operator_stopped"]
    assert ledger["consecutive_failures"] == 0


def test_operator_stop_neither_counts_nor_resets_chain():
    ledger = gate.record_outcome({"consecutive_failures": 1}, "operator_stopped")
    assert ledger["consecutive_failures"] == 1
    ledger = gate.record_outcome(ledger, "failed")
    assert ledger["consecutive_failures"] == 2


def test_run_stopped_by_operator_is_not_a_failure(monkeypatch, tmp_path):
    monkeypatch.setattr(gate.time, "sleep", lambda s: None)
    started = []
    statuses = iter([
        {"token": "t", "live": {"id": "OLD", "state": "stopped"}},
        {"token": "t", "live": {"id": "NEW", "state": "running"}},
        {"token": "t", "live": {"id": "NEW", "state": "stopped",
                                "result": {"reason": "operator_stop", "placement": None}}},
    ])
    monkeypatch.setattr(gate.series, "request", lambda path, token=None: next(statuses) if path == "/api/status" else {})
    outcome = gate._run_one(tmp_path / "STOP", tmp_path / "log.jsonl", lambda: started.append(1))
    assert outcome == "operator_stopped"
    assert started == [1]


def _run_dir(root, utc_stamp, lobby_lines):
    folder = root / f"live-{utc_stamp}-abcdef12"
    folder.mkdir(parents=True)
    if lobby_lines is not None:
        (folder / "lobby.jsonl").write_text("\n".join(json.dumps({"event": e}) for e in lobby_lines) + "\n", encoding="utf-8")
    return folder


def test_count_runs_today_counts_in_game_runs_only(tmp_path):
    import datetime as dt
    now_utc = dt.datetime.now(dt.timezone.utc)
    today = dt.datetime.now().date().isoformat()

    def stamp_after(seconds):
        return (now_utc - dt.timedelta(seconds=seconds)).strftime("%Y%m%d%H%M%S")

    old = (now_utc - dt.timedelta(days=3)).strftime("%Y%m%d%H%M%S")
    _run_dir(tmp_path, stamp_after(0), ["left_normal_lobby_after_accept"])                                # tinh
    _run_dir(tmp_path, old, ["left_normal_lobby_after_accept"])                                           # ngay khac
    _run_dir(tmp_path, stamp_after(10), ["resumed_normal_pilot", "left_normal_lobby_after_accept"])       # noi tiep
    _run_dir(tmp_path, stamp_after(20), ["bench_reference_loaded"])                                       # chua vao game
    _run_dir(tmp_path, stamp_after(30), None)                                                             # khong co lobby
    assert gate.count_runs_today(tmp_path, today) == 1


def _quiet(monkeypatch):
    monkeypatch.setattr(gate.time, "sleep", lambda s: None)


def test_stale_runner_id_is_prestart_error_and_not_counted(monkeypatch, tmp_path):
    _quiet(monkeypatch)
    started = []

    def fake_request(path, token=None):
        if path == "/api/status":
            return {"token": "t", "live": {"id": "OLD", "state": "completed"}}
        return {}

    monkeypatch.setattr(gate.series, "request", fake_request)
    with pytest.raises(gate.PreStartError, match="job moi"):
        gate._run_one(tmp_path / "STOP", tmp_path / "log.jsonl", lambda: started.append(1))
    assert started == []


def test_start_request_failure_is_prestart_error(monkeypatch, tmp_path):
    _quiet(monkeypatch)
    started = []

    def fake_request(path, token=None):
        if path == "/api/status":
            return {"token": "t", "live": {"id": "OLD", "state": "stopped"}}
        raise ConnectionError("dashboard down")

    monkeypatch.setattr(gate.series, "request", fake_request)
    with pytest.raises(gate.PreStartError):
        gate._run_one(tmp_path / "STOP", tmp_path / "log.jsonl", lambda: started.append(1))
    assert started == []


def test_status_read_failure_is_prestart_error(monkeypatch, tmp_path):
    _quiet(monkeypatch)

    def fake_request(path, token=None):
        raise ConnectionError("dashboard down")

    monkeypatch.setattr(gate.series, "request", fake_request)
    with pytest.raises(gate.PreStartError):
        gate._run_one(tmp_path / "STOP", tmp_path / "log.jsonl", lambda: None)


def test_successful_run_counts_start_once_and_returns_outcome(monkeypatch, tmp_path):
    _quiet(monkeypatch)
    started = []
    statuses = iter([
        {"token": "t", "live": {"id": "OLD", "state": "stopped"}},
        {"token": "t", "live": {"id": "NEW", "state": "running"}},
        {"token": "t", "live": {"id": "NEW", "state": "running"}},
        {"token": "t", "live": {"id": "NEW", "state": "completed",
                                "result": {"reason": "match_result_confirmed", "placement": 2}}},
    ])

    def fake_request(path, token=None):
        if path == "/api/status":
            return next(statuses)
        return {}

    monkeypatch.setattr(gate.series, "request", fake_request)
    monkeypatch.setattr(gate.series, "classify_match", lambda job: None)
    outcome = gate._run_one(tmp_path / "STOP", tmp_path / "log.jsonl", lambda: started.append(1))
    assert outcome == "completed_unaudited"
    assert started == [1]
    events = [json.loads(line)["event"] for line in (tmp_path / "log.jsonl").read_text(encoding="utf-8").splitlines()]
    assert events == ["started", "finished"]


def test_audit_verdict_reads_hold_and_pass_from_the_verdict_line(tmp_path):
    (tmp_path / "gateway-audit.json").write_text(json.dumps(
        {"status": "verified", "text": "## Audit verdict: HOLD for autonomous-performance acceptance\n\nPASS for completion."}),
        encoding="utf-8")
    assert gate.series.audit_verdict({"output": str(tmp_path)}) == "HOLD"
    (tmp_path / "gateway-audit.json").write_text(json.dumps({"status": "verified", "text": "## Audit verdict: PASS\n"}),
        encoding="utf-8")
    assert gate.series.audit_verdict({"output": str(tmp_path)}) == "PASS"
    assert gate.series.audit_verdict({"output": str(tmp_path / "missing")}) is None
    assert gate.series.audit_verdict({}) is None


def test_finished_line_carries_the_audit_verdict(monkeypatch, tmp_path):
    _quiet(monkeypatch)
    statuses = iter([
        {"token": "t", "live": {"id": "OLD", "state": "stopped"}},
        {"token": "t", "live": {"id": "NEW", "state": "running"}},
        {"token": "t", "live": {"id": "NEW", "state": "completed",
                                "result": {"reason": "match_result_confirmed", "placement": 2}}},
    ])
    monkeypatch.setattr(gate.series, "request", lambda path, token=None: next(statuses) if path == "/api/status" else {})
    monkeypatch.setattr(gate.series, "classify_match", lambda job: {"placement": 2})
    monkeypatch.setattr(gate.series, "audit_verdict", lambda job: "HOLD")
    outcome = gate._run_one(tmp_path / "STOP", tmp_path / "log.jsonl", lambda: None)
    assert outcome == "completed_verified"
    finished = [json.loads(line) for line in (tmp_path / "log.jsonl").read_text(encoding="utf-8").splitlines()
                if json.loads(line)["event"] == "finished"][0]
    assert finished["auditVerdict"] == "HOLD"


def _main_with(monkeypatch, tmp_path, *extra):
    state = tmp_path / "state"
    monkeypatch.setattr(gate.sys, "argv", ["live_gate_wrapper.py", "--state-dir", str(state),
                                           "--series-root", str(tmp_path / "series"),
                                           "--runs-root", str(tmp_path / "runs"), *extra])
    gate.main()
    return [json.loads(line) for line in (state / "gate-log.jsonl").read_text(encoding="utf-8").splitlines()]


def test_exit_line_records_why_the_wrapper_stopped_after_max_matches(monkeypatch, tmp_path):
    _quiet(monkeypatch)
    events = _main_with(monkeypatch, tmp_path, "--max-matches", "0")
    assert events[-1]["event"] == "exit"
    assert events[-1]["reason"] == "da du so tran cho lan chay nay"
    assert events[-1]["matches"] == 0


def test_exit_line_records_deadline(monkeypatch, tmp_path):
    _quiet(monkeypatch)
    events = _main_with(monkeypatch, tmp_path, "--max-hours", "0")
    assert events[-1]["event"] == "exit"
    assert events[-1]["reason"] == "het gio chay"


def test_exit_line_is_written_when_the_loop_crashes(monkeypatch, tmp_path):
    _quiet(monkeypatch)

    def crash():
        raise RuntimeError("loi gia")

    monkeypatch.setattr(gate, "idle_minutes", crash)
    state = tmp_path / "state"
    monkeypatch.setattr(gate.sys, "argv", ["live_gate_wrapper.py", "--state-dir", str(state),
                                           "--series-root", str(tmp_path / "series"),
                                           "--runs-root", str(tmp_path / "runs")])
    try:
        gate.main()
    except RuntimeError:
        pass
    else:
        raise AssertionError("main phai ném loi goc")
    events = [json.loads(line) for line in (state / "gate-log.jsonl").read_text(encoding="utf-8").splitlines()]
    assert events[-1]["event"] == "exit"
    assert events[-1]["reason"] == "loi ngoai du kien: RuntimeError"



def test_manual_starts_despite_failures_idle_and_ram():
    ledger = {"consecutive_failures": 2, "days": {}}
    assert gate.decide(0.1, 100, ledger, "2026-12-11", min_ram_mb=2048, manual=True)[0] == "start"


def test_manual_still_waits_for_lock_screen_or_tft():
    action, reason = gate.decide(0.1, 100, {}, "2026-12-11", blocked_by="man hinh khoa dang hien", manual=True)
    assert action == "wait" and "khoa" in reason


def test_blocking_reason_manual_skips_screensaver_only(monkeypatch):
    monkeypatch.setattr(gate, "_tasklist", lambda: {"foo.scr": {1}, "tftclient-win64-shipping.exe": {2}})
    assert gate.blocking_reason() == "screensaver dang chay"
    assert gate.blocking_reason(manual=True) == ""


def test_blocking_reason_manual_still_checks_lock_and_tft(monkeypatch):
    monkeypatch.setattr(gate, "_tasklist", lambda: {"logonui.exe": {1}})
    assert gate.blocking_reason(manual=True) == "man hinh khoa dang hien"
    monkeypatch.setattr(gate, "_tasklist", lambda: {})
    assert gate.blocking_reason(manual=True) == "chua thay client TFT dang chay"


def test_manual_flag_logs_what_was_waived(monkeypatch, tmp_path):
    _quiet(monkeypatch)
    events = _main_with(monkeypatch, tmp_path, "--max-matches", "0", "--manual")
    waived = [e for e in events if e["event"] == "manual_gates_waived"]
    assert waived and "failure_stop" in waived[0]["waived"]
