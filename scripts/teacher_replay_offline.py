"""Offline paired timing checks for synthetic plans. No media, RPC, scoring or input dispatch."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
from math import isfinite
from typing import Callable, Sequence

SPEC_SHA256 = "6d8e3d66439034361f4d257fcd07417c48c4997fbbdfe959576c91be60b0d5aa"
AVAILABILITY_SHA256 = "65c8700280d553f8671da49d931463549e8d9e9f80c675947f622887d1d0123b"
PHASES = ("chuan_bi", "bang_loi", "giao_tranh", "vong_chon_chung",
          "da_loai", "man_khac", "khong_ro")
ACCEPTED = ("would_execute", "hold")


def _seconds(value):
    if type(value) not in (float, int) or not isfinite(value) or value < 0:
        raise ValueError("invalid monotonic seconds")
    return Decimal(str(value))


@dataclass(frozen=True, slots=True)
class Observation:
    """Closed schema for the as-of stream. Slot tokens include identity and price."""
    captureMonotonicSeconds: float
    phase: str
    home_view: bool | None
    shop: tuple[str, ...] | None
    legal: tuple[str, ...] | None
    gold: int | None = None
    level: int | None = None

    def __post_init__(self):
        _seconds(self.captureMonotonicSeconds)
        if type(self.phase) is not str or self.phase not in PHASES:
            raise ValueError("invalid phase")
        if self.home_view is not None and type(self.home_view) is not bool:
            raise ValueError("invalid view")
        for tokens in (self.shop, self.legal):
            if tokens is not None and (type(tokens) is not tuple or
                    any(type(x) is not str or not x.strip() for x in tokens)):
                raise ValueError("expected immutable tokens")
        if self.shop is not None and len(self.shop) != 5:
            raise ValueError("expected five shop slots")
        for n in (self.gold, self.level):
            if n is not None and (type(n) is not int or n < 0):
                raise ValueError("invalid HUD number")


@dataclass(frozen=True, slots=True)
class HudTimes:
    """Availability metadata kept outside both policy inputs, even for old frames."""
    capture_s: float
    phase: float
    home_view: float
    shop: float
    legal: float
    gold: float
    level: float
    auxiliary: float  # latest remaining input, e.g. HP, XP, roster or image

    @classmethod
    def instant(cls, t):
        """Only for synthetic cases that explicitly assume zero delivery time."""
        return cls(t, t, t, t, t, t, t, t)

    @property
    def fields(self):
        return (self.phase, self.home_view, self.shop, self.legal,
                self.gold, self.level, self.auxiliary)

    def __post_init__(self):
        captured = _seconds(self.capture_s)
        if any(_seconds(t) < captured for t in self.fields):
            raise ValueError("HUD data available before capture")


@dataclass(frozen=True, slots=True)
class Response:
    action: str | None
    latency_s: float
    cache_hit: bool | None = None

    def __post_init__(self):
        _seconds(self.latency_s)
        if self.action is not None and (type(self.action) is not str or not self.action.strip()):
            raise ValueError("invalid action")
        if self.cache_hit is not None and type(self.cache_hit) is not bool:
            raise ValueError("invalid cache flag")


@dataclass(frozen=True, slots=True)
class Result:
    response: Response
    reason: str
    # The first eligible-time observation or earlier veto, never an execution receipt.
    checked_at_s: float | None = None
    # The selected capture can be older than the last needed OCR result.
    hud_ready_s: float | None = None


@dataclass(frozen=True, slots=True)
class Pair:
    checkpoint: Result
    teacher: Result


Policy = Callable[[tuple[Observation, ...]], Response]


def _veto(frame, shop, action):
    if frame.home_view is not True:
        return "view_unverified"
    if frame.phase == "khong_ro":
        return "phase_unverified"
    if frame.phase != "chuan_bi":
        return "planning_ended"
    if frame.shop is None:
        return "shop_unverified"
    if frame.shop != shop:
        return "shop_changed"
    if frame.legal is None:
        return "legality_unverified"
    if action not in frame.legal:
        return "illegal"
    return None


def _availability(past, future, cut, hud_times):
    frames = past + future
    if hud_times is None:  # v1 synthetic fixtures predate delivery metadata
        return tuple(f.captureMonotonicSeconds for f in frames)
    clocks = tuple(hud_times)
    if len(clocks) != len(frames):
        raise ValueError("require one HUD timing row per frame")
    received = []
    for i, (frame, times) in enumerate(zip(frames, clocks)):
        if type(times) is not HudTimes or times.capture_s != frame.captureMonotonicSeconds:
            raise ValueError("HUD timing row does not match capture")
        last = max(times.fields)
        if i < len(past) and _seconds(last) > cut:
            raise ValueError("HUD field crosses decision cut")
        received.append(last)
    return tuple(received)


def _replay(frames, received, cut, expires, response):
    start = frames[0]
    if type(response) is not Response:
        raise TypeError("expected timed response")
    if response.action is None:
        return Result(response, "abstain")
    rejected = _veto(start, start.shop, response.action)
    if rejected:
        return Result(response, rejected, start.captureMonotonicSeconds)
    ready = cut + _seconds(response.latency_s)
    if ready >= expires:
        return Result(response, "response_expired")
    for i, frame in enumerate(frames):
        ts = frame.captureMonotonicSeconds
        time = _seconds(ts)
        if time >= expires:
            return Result(response, "frame_expired", ts)
        delivered = _seconds(received[i])
        if delivered >= expires:
            return Result(response, "hud_expired", ts)
        if i + 1 < len(frames) and delivered >= _seconds(frames[i + 1].captureMonotonicSeconds):
            return Result(response, "hud_superseded", ts)
        rejected = _veto(frame, start.shop, response.action)
        if rejected:
            return Result(response, rejected, ts, received[i])
        if time >= ready:
            reason = "hold" if response.action == "hold" else "would_execute"
            return Result(response, reason, ts, received[i])
    return Result(response, "insufficient_followup")


def compare(history, followup, *, decision_s, ttl_s, checkpoint: Policy, teacher: Policy,
            hud_times: Sequence[HudTimes] | None = None):
    """Reject leaks rather than silently dropping injected events. Lookahead is verifier-only."""
    past, future = tuple(history), tuple(followup)
    cut, ttl = _seconds(decision_s), _seconds(ttl_s)
    if not past or not ttl:
        raise ValueError("require history and positive TTL")
    previous = None
    for group, is_history in ((past, True), (future, False)):
        for frame in group:
            if type(frame) is not Observation:
                raise TypeError("unexpected observation")
            ts = _seconds(frame.captureMonotonicSeconds)
            if (ts <= cut) != is_history:
                raise ValueError("event crosses decision cut")
            if previous is not None and ts <= previous:
                raise ValueError("out of order or duplicate timestamp")
            previous = ts
    received = _availability(past, future, cut, hud_times)[len(past) - 1:]
    frames = (past[-1], *future)
    # Both calls finish before the verifier inspects any later HUD state.
    first, second = checkpoint(past), teacher(past)
    return Pair(_replay(frames, received, cut, cut + ttl, first),
                _replay(frames, received, cut, cut + ttl, second))


def _ratio(num, den):
    return num / den if den else None


def _times(responses):
    times = sorted(r.latency_s for r in responses)

    def percentile(p):
        return times[(p * len(times) + 99) // 100 - 1] if times else None

    return dict(n=len(times), p50_s=percentile(50), p95_s=percentile(95))


def _report(results):
    responses = [r.response for r in results]
    hits = [r for r in responses if r.cache_hit is True]
    misses = [r for r in responses if r.cache_hit is False]
    known = len(hits) + len(misses)
    counts = Counter(r.reason for r in results)
    proposals = len(results) - counts["abstain"]
    valid = sum(counts[name] for name in ACCEPTED)
    return dict(proposals=proposals, abstentions=counts["abstain"], valid=valid,
                valid_fraction=_ratio(valid, proposals), holds=counts["hold"],
                cancellations={k: n for k, n in counts.items() if k not in (*ACCEPTED, "abstain")},
                latency=_times(responses), cache_hits=_times(hits), cache_misses=_times(misses),
                cache_unknown=len(results) - known, cache_hit_fraction=_ratio(len(hits), known))


def summarize(pairs):
    pairs = tuple(pairs)
    intents = [(p.checkpoint.response.action, p.teacher.response.action) for p in pairs]
    comparable = [(a, b) for a, b in intents if a is not None and b is not None]
    return dict(spec_sha256=SPEC_SHA256, availability_sha256=AVAILABILITY_SHA256,
                scope="synthetic_only", pairs=len(pairs),
                checkpoint=_report([p.checkpoint for p in pairs]),
                teacher=_report([p.teacher for p in pairs]), comparable=len(comparable),
                intent_agreement=_ratio(sum(a == b for a, b in comparable), len(comparable)))
