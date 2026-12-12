import pytest

import verify_offline_decisions as verify


def test_unknown_change_requires_both_windows_runs(monkeypatch):
    monkeypatch.setattr(verify, "changes", lambda old, new: {"scripts/window-student.py"})
    assert not verify.shared_windows("a", "b")
    assert len(verify.jobs(False)) == 6
    monkeypatch.setattr(verify, "changes", lambda old, new: {"docs/technical-decisions.md"})
    assert verify.shared_windows("a", "b")
    assert len(verify.jobs(True)) == 4


@pytest.mark.parametrize("child,code,ok", [
    ("", 0, True), ("<skipped/>", 0, False), ("<error/>", 0, False),
    ("<failure/>", 0, False), ("", 2, False),
])
def test_suite_verdict(tmp_path, child, code, ok):
    path = tmp_path / "stats.xml"
    path.write_text(f"<testsuite><testcase>{child}</testcase></testsuite>", encoding="utf-8")
    assert verify.verdict(path, code)["ok"] is ok


def test_no_missing_or_empty_success(tmp_path):
    path = tmp_path / "stats.xml"
    assert not verify.verdict(path, 0)["ok"]
    path.write_text("<testsuite/>", encoding="utf-8")
    assert not verify.verdict(path, 0)["ok"]

def test_full_mode_includes_all_four_recovery_checks_and_rejects_empty_group(tmp_path):
    assert set(verify.jobs(False, full=True)) - set(verify.jobs(False)) == {
        "formula-supplement", "alignment", "formula-probe", "synthetic-probe"}
    assert not verify.run("alignment", "recovery", ("missing.py",), tmp_path, {})["ok"]


@pytest.mark.parametrize("name,expected", [("formula-supplement", 9), ("alignment", 58)])
def test_pinned_groups_cannot_pass_with_cases_missing(name, expected):
    assert not verify.complete_group(name, {"ok": True, "passed": expected - 1})
    assert verify.complete_group(name, {"ok": True, "passed": expected})
    assert not verify.complete_group(name, {"ok": False, "passed": expected})


@pytest.mark.parametrize("name,valid", [
    ("synthetic-probe", "SHA-256 of canonical synthetic report "
     "856e655106087222fa6dc9d4da26d0c8b226c498eccaad442ebb7552cee7f105"),
    ("formula-probe", '{"synthetic_cases":{"augment":192,"board_switch":6,"economy":16,"single_frame":432},'
     '"differing_checks":{}}'),
])
def test_probe_must_match_output_and_status(name, valid):
    assert verify.probe_verdict(name, valid, 0)["ok"]
    assert not verify.probe_verdict(name, valid, 1)["ok"]
    for bad in ("", "[]", "{}", valid.replace("432", "431").replace("856e", "856a"),
                valid.replace('":{}', '":{"mismatch":1}') + " bad"):
        assert not verify.probe_verdict(name, bad, 0)["ok"]
