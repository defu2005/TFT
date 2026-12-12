"""Closed synthetic timing fixtures. No game files, teacher API or desktop."""
from dataclasses import FrozenInstanceError, replace
from hashlib import sha256
import json
from pathlib import Path

import pytest

from teacher_replay_offline import Observation, Response, SPEC_SHA256, compare, summarize

SHOP = ("A@2", "B@3", "C@1", "D@1", "E@4")
BASE = Observation(10.0, "chuan_bi", True, SHOP, ("buy_1", "level", "hold"), 20, 5)


def at(t, **kw):
    return replace(BASE, captureMonotonicSeconds=t, **kw)


def plan(delay, action="buy_1", hit=None):
    return lambda history: Response(action, delay, hit)


def pair(*future, **kw):
    options = dict(history=[BASE], decision_s=10, ttl_s=1,
                   checkpoint=plan(0.1), teacher=plan(0.3))
    return compare(followup=future, **(options | kw))


def test_metric_definition_pinned():
    data = (Path(__file__).parents[1] / "docs/teacher-replay-timing-v1.json").read_bytes()
    assert sha256(data.replace(b"\r\n", b"\n")).hexdigest() == SPEC_SHA256
    assert json.loads(data)["external_calls"] == 0


def test_rejects_future_injection_before_any_call():
    calls = []
    spy = lambda x: calls.append(x)
    with pytest.raises(ValueError, match="cut"):
        pair(history=[at(9), BASE, at(10.000001)], checkpoint=spy, teacher=spy)
    with pytest.raises(ValueError, match="cut"):
        pair(BASE, checkpoint=spy, teacher=spy)
    assert not calls


def test_same_immutable_prefix_and_independent_response_time():
    seen = []

    def spy(past):
        assert type(past) is tuple and past == (at(9), BASE)
        with pytest.raises(FrozenInstanceError):
            past[-1].gold = 0
        seen.append(past)
        return Response("level", 0.1 if len(seen) == 1 else 0.3)

    p = pair(at(10.09999), at(10.1), at(10.29999), at(10.31),
             history=[at(9), BASE], checkpoint=spy, teacher=spy)
    assert seen[0] is seen[1]
    assert p.checkpoint.checked_at_s == 10.1 and p.teacher.checked_at_s == 10.31
    assert p.teacher.reason == p.checkpoint.reason == "would_execute"


@pytest.mark.parametrize("change,reason", [
    ({"shop": ("B@3", "A@2", *SHOP[2:])}, "shop_changed"),
    ({"shop": ("A@3", *SHOP[1:])}, "shop_changed"),
    ({"shop": None}, "shop_unverified"),
    ({"phase": "khong_ro"}, "phase_unverified"),
    ({"home_view": None}, "view_unverified"),
    ({"home_view": False}, "view_unverified"),
    ({"phase": "giao_tranh"}, "planning_ended"),
    ({"phase": "bang_loi"}, "planning_ended"),
    ({"legal": None}, "legality_unverified"),
    ({"legal": ("hold",)}, "illegal"),
])
def test_cancel_on_change_even_when_initial_state_returns(change, reason):
    p = pair(at(10.1), at(10.2, **change), at(10.3))
    assert p.checkpoint.reason == "would_execute"
    assert (p.teacher.reason, p.teacher.checked_at_s) == (reason, 10.2)
    both = pair(at(10.1, **change), at(10.5))
    assert both.checkpoint.reason == both.teacher.reason == reason


def test_no_backdating_or_late_rescue():
    p = pair(at(10.0999), at(11.0))
    assert p.checkpoint.reason == p.teacher.reason == "frame_expired"
    p = pair(at(10.2), teacher=plan(1))
    assert p.checkpoint.reason == "would_execute" and p.teacher.reason == "response_expired"
    assert pair(at(10.29999)).teacher.reason == "insufficient_followup"
    assert pair(at(10.3), at(10.4, home_view=False)) == pair(at(10.3))


def test_decimal_boundary_and_zero_latency():
    p = pair(at(0.3), history=[at(0.1)], decision_s=0.1, ttl_s=0.3,
             checkpoint=plan(0), teacher=plan(0.2))
    assert p.checkpoint.checked_at_s == 0.1 and p.teacher.checked_at_s == 0.3
    assert pair(history=[at(9.9)], checkpoint=plan(0)).checkpoint.reason == "insufficient_followup"


@pytest.mark.parametrize("args", [
    {"history": []}, {"history": [BASE, BASE]}, {"history": [BASE, at(9)]},
    {"history": [at(10, home_view=True), {"future_label": 1}]},
    {"decision_s": True}, {"ttl_s": 0}, {"ttl_s": -1}, {"ttl_s": float("inf")},
    {"teacher": plan(-0.1)}, {"teacher": plan(float("nan"))},
    {"checkpoint": plan(0, hit=1)}, {"checkpoint": plan(0, action="")},
])
def test_bad_inputs_fail_closed(args):
    with pytest.raises((TypeError, ValueError)):
        pair(at(10.4), **args)


def test_never_convert_unknown_to_hold():
    assert pair(at(10.4), history=[at(10, shop=None)]).teacher.reason == "shop_unverified"
    assert pair(at(10.4), teacher=plan(0.2, None)).teacher.reason == "abstain"
    assert pair(at(10.4), teacher=plan(0.2, "hold")).teacher.reason == "hold"
    with pytest.raises(ValueError):
        at(10, legal=["hold"])


def test_metrics_differentiate_coverage_cache_latency_and_intent():
    rows = [pair(at(10.15), at(10.4), teacher=plan(0.3, hit=False)),
            pair(at(10.15), at(10.4, home_view=False), teacher=plan(0.4, hit=False)),
            pair(at(10.1), teacher=plan(0.02, "hold", True)),
            pair(at(10.1), teacher=plan(0.2, None))]
    report = summarize(rows)
    assert report["scope"] == "synthetic_only"
    assert report["pairs"] == 4 and report["comparable"] == 3
    assert report["intent_agreement"] == 2 / 3
    assert report["checkpoint"]["valid_fraction"] == 1
    assert report["checkpoint"]["cache_hit_fraction"] is None
    t = report["teacher"]
    assert t["latency"] == {"n": 4, "p50_s": 0.2, "p95_s": 0.4}
    assert t["cancellations"] == {"view_unverified": 1}
    assert t["valid"] == 2 and t["proposals"] == 3 and t["holds"] == 1
    assert t["cache_hit_fraction"] == 1 / 3 and t["cache_unknown"] == 1
    assert t["cache_hits"]["p95_s"] == 0.02 and t["cache_misses"]["p50_s"] == 0.3
    assert summarize([])["teacher"]["valid_fraction"] is None
    assert summarize([])["intent_agreement"] is None
