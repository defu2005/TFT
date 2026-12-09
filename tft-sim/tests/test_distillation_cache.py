from pathlib import Path

import pytest

pytest.importorskip("tft_goat")


def test_verified_cache_replay_and_invalid_teacher(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import distill_macro_pilot as pilot

    rows = [{"now": [1]*7, "previous_round": [1]*7, "legal": [0,1], "demo": 1}]
    with pytest.raises(ValueError, match="Missing offline"):
        pilot.labels(rows, cache_dir=tmp_path, offline=True)
    reply = dict(ok=True, applied=dict(thinking_mode="extra_high", requested_verified=True,
                                       thinking_verified=True),
                 text='[{"id":0,"rank":[1,1],"cue":"gold"}]')
    monkeypatch.setattr(pilot, "complete", lambda *a, **k: reply)
    with pytest.raises(ValueError, match="Invalid ranking"):
        pilot.labels(rows, cache_dir=tmp_path)
    assert not list(tmp_path.iterdir())
    reply["text"] = '[{"id":0,"rank":[1,0],"cue":"gold"}]'
    expected, receipt = pilot.labels(rows, cache_dir=tmp_path)
    assert expected == {0:[1,0]} and not receipt["cache_hit"]
    monkeypatch.setattr(pilot, "complete", lambda *a, **k: pytest.fail("unexpected gateway call"))
    ranks, replay = pilot.labels(rows, cache_dir=tmp_path, offline=True)
    assert replay["cache_hit"] and ranks == expected
    rows[0]["now"][0] += 1
    with pytest.raises(ValueError, match="Missing offline"):
        pilot.labels(rows, cache_dir=tmp_path, offline=True)
