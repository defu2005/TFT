from dataclasses import replace
from pathlib import Path

import pytest

pytest.importorskip("tft_goat")


def test_gesture_target_and_round_are_revalidated(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    from tool_student import new_env, observe, tools_for, arena_input
    env = new_env()
    env.reset(seed=919100)
    o = observe(env._state, "player_0")
    unit = ("A",1,0,())
    o = replace(o, bench=(unit,), board=(), level=2, gold=5, shop=(("A",2),None,None,None,None))
    calls = tools_for(o)
    for a in (1,2,3,17):
        assert arena_input(calls[a], o, o) == a
    assert arena_input(calls[3], o, replace(o, shop=(("B",2),None,None,None,None))) is None
    assert arena_input(calls[17], o, replace(o, bench=(("B",1,0,()),))) is None
    assert arena_input(calls[3], o, replace(o, round_index=o.round_index+1)) is None
