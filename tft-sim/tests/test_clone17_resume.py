from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from clone17_eval import _check_resume

SHA = "a" * 64
OTHER = "b" * 64


def _row(seed, branch, sha=SHA, allow=""):
    return {"seed": seed, "branch": branch, "ckpt_sha256": sha, "allow": allow}


def test_empty_resume_passes():
    _check_resume({}, SHA, "")


def test_matching_rows_pass():
    done = {(1, "A"): _row(1, "A", allow="EQUIP"), (1, "B"): _row(1, "B", allow="EQUIP")}
    _check_resume(done, SHA, "EQUIP")


def test_other_checkpoint_hash_is_refused():
    done = {(1, "A"): _row(1, "A"), (2, "A"): _row(2, "A", sha=OTHER)}
    with pytest.raises(SystemExit, match="ckpt_sha256 khac"):
        _check_resume(done, SHA, "")


def test_row_without_hash_is_refused():
    done = {(1, "A"): {"seed": 1, "branch": "A", "allow": ""}}
    with pytest.raises(SystemExit, match="ckpt_sha256 khac"):
        _check_resume(done, SHA, "")


def test_other_allow_variant_is_refused():
    done = {(1, "A"): _row(1, "A", allow="EQUIP")}
    with pytest.raises(SystemExit, match="allow khac"):
        _check_resume(done, SHA, "")
