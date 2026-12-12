"""Local fixtures only. No remote or credentials needed."""
import subprocess
from pathlib import Path

import pytest

from audit_pr_inventory import audit


def git(*args):
    return subprocess.check_output(["git", "-c", "user.name=Test", "-c", "user.email=test@invalid",
                                    "-c", "commit.gpgSign=false", *args], text=True).strip()


def save(message):
    git("commit", "-qm", message)
    return git("rev-parse", "HEAD")


def pr(n, base, head, **kwargs):
    return dict(number=n, baseRefOid=base, headRefOid=head, baseRefName="master", headRefName=f"pr-{n}",
                isDraft=True, mergeable="MERGEABLE", isCrossRepository=False, changedFiles=1) | kwargs


@pytest.fixture
def example(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    git("init", "-q", "-b", "master")
    Path("old").write_bytes(b"base")
    git("add", "old")
    base = save("base")
    git("switch", "-qc", "candidate")
    Path("with space").write_bytes(b"new")
    git("add", "with space")
    head = save("change")
    git("switch", "-q", "master")
    Path("with space").write_bytes(b"new")
    Path("unrelated").write_bytes(b"unchanged scope")
    git("add", ".")
    target = save("separate integration")
    return base, head, target


def test_uses_own_delta_and_tracks_dependents(example):
    base, head, target = example
    git("switch", "-q", "candidate")
    Path("child").write_bytes(b"not integrated")
    git("add", "child")
    child = save("outstanding work")
    prs = [pr(1, base, head), pr(2, head, child, baseRefName="pr-1")]
    data = audit(prs, target)
    assert data["exact_candidates"] == [1]
    assert data["prs"][0]["dependent_prs"] == [2]
    assert data["prs"][0]["counts"] == {"identical": 1}


@pytest.mark.parametrize("overrides", [
    {"changedFiles": 2}, {"isDraft": False}, {"mergeable": "UNKNOWN"},
    {"isCrossRepository": True}, {"mergeable": "CONFLICTING"},
])
def test_insufficient_evidence(example, overrides):
    base, head, target = example
    assert not audit([pr(1, base, head, **overrides)], target)["exact_candidates"]


def test_rejects_mode_only_changes_and_deletions(example):
    base, head, target = example
    git("update-index", "--chmod=+x", "with space")
    changed = save("chmod")
    assert audit([pr(1, base, head)], changed)["prs"][0]["counts"] == {"mode": 1}
    git("rm", "-q", "old")
    removed = save("delete")
    result = audit([pr(1, changed, removed)], removed)
    assert result["prs"][0]["counts"] == {"removed": 1}
    assert not result["exact_candidates"]


def test_stale_dependent_or_bad_snapshot(example):
    base, head, target = example
    p = pr(1, base, head)
    result = audit([p, pr(2, base, target, baseRefName="pr-1")], target)
    assert "base_changed" in result["prs"][0]["manual_reasons"]
    with pytest.raises(ValueError):
        audit([p, p], target)
    with pytest.raises(ValueError):
        audit([p | {"headRefOid": "HEAD"}], target)
