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
