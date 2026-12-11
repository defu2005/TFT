from pathlib import Path
import json
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from clone17_eval import _check_resume, _read_jsonl, _read_rows

SHA = "a" * 64
OTHER = "b" * 64


def _row(seed, branch, sha=SHA, allow=""):
    return {"seed": seed, "branch": branch, "ckpt_sha256": sha, "allow": allow}


def _write(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return path


def test_empty_resume_passes():
    _check_resume([], SHA, "")


def test_matching_rows_pass():
    _check_resume([_row(1, "A", allow="EQUIP"), _row(1, "B", allow="EQUIP")], SHA, "EQUIP")


def test_other_checkpoint_hash_is_refused():
    with pytest.raises(SystemExit, match="ckpt_sha256 khac"):
        _check_resume([_row(1, "A"), _row(2, "A", sha=OTHER)], SHA, "")


def test_row_without_hash_is_refused():
    with pytest.raises(SystemExit, match="ckpt_sha256 khac"):
        _check_resume([{"seed": 1, "branch": "A", "allow": ""}], SHA, "")


def test_other_allow_variant_is_refused():
    with pytest.raises(SystemExit, match="allow khac"):
        _check_resume([_row(1, "A", allow="EQUIP")], SHA, "")


def test_stale_row_before_current_duplicate_is_refused(tmp_path):
    path = _write(tmp_path / "clone17_seeds.jsonl", [_row(42, "A", sha=OTHER), _row(42, "A")])
    with pytest.raises(SystemExit, match="ckpt_sha256 khac"):
        _check_resume(_read_rows(path), SHA, "")


def test_current_row_before_stale_duplicate_is_refused(tmp_path):
    path = _write(tmp_path / "clone17_seeds.jsonl", [_row(42, "A"), _row(42, "A", sha=OTHER)])
    with pytest.raises(SystemExit, match="ckpt_sha256 khac"):
        _check_resume(_read_rows(path), SHA, "")
    assert _read_jsonl(path)[(42, "A")]["ckpt_sha256"] == OTHER  # bộ đọc dict chỉ giữ dòng cuối


def test_row_without_allow_field_is_refused_even_when_tag_empty():
    row = {"seed": 1, "branch": "A", "ckpt_sha256": SHA}
    with pytest.raises(SystemExit, match="thieu truong allow"):
        _check_resume([row], SHA, "")


def test_row_with_empty_allow_and_empty_tag_still_passes():
    _check_resume([_row(1, "A", allow="")], SHA, "")
