"""Temporal smoothing for normalized HUD anchors and perspective quads."""

from __future__ import annotations

import math
from typing import Any

SCHEMA_AR_TRACKER = "tft.local_vision.ar_tracker.v1"
VALID_EVIDENCE_KINDS = frozenset({"real", "synthetic", "unknown"})
UNKNOWN_POLICY = "unknown != 0"


def _finite_number(value: Any, name: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a finite number")
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{name} must be a finite number") from exc
    if not math.isfinite(result):
        raise ValueError(f"{name} must be a finite number")
    return result


def _positive(value: Any, name: str) -> float:
    result = _finite_number(value, name)
    if result <= 0.0:
        raise ValueError(f"{name} must be positive")
    return result


class OneEuroFilter:
    """Classic adaptive low-pass filter introduced by Casiez et al."""

    def __init__(self, min_cutoff: float = 1.0, beta: float = 0.05,
                 d_cutoff: float = 1.0) -> None:
        self.min_cutoff = _positive(min_cutoff, "min_cutoff")
        self.beta = _finite_number(beta, "beta")
        if self.beta < 0.0:
            raise ValueError("beta must be non-negative")
        self.d_cutoff = _positive(d_cutoff, "d_cutoff")
        self.reset()

    @staticmethod
    def _alpha(cutoff: float, dt: float) -> float:
        tau = 1.0 / (2.0 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / dt)

    def reset(self) -> None:
        self._last_t: float | None = None
        self._last_raw: float | None = None
        self._last_filtered: float | None = None
        self._last_derivative: float | None = None

    def filter(self, value: float, timestamp_s: float) -> float:
        value = _finite_number(value, "value")
        timestamp_s = _finite_number(timestamp_s, "timestamp_s")
        if self._last_t is not None:
            if timestamp_s < self._last_t:
                raise ValueError("timestamp_s must be monotonic")
            if timestamp_s == self._last_t:
                assert self._last_filtered is not None
                return self._last_filtered
        if self._last_t is None:
            self._last_t = timestamp_s
            self._last_raw = self._last_filtered = value
            self._last_derivative = 0.0
            return value

        assert self._last_raw is not None and self._last_filtered is not None
        assert self._last_derivative is not None
        dt = timestamp_s - self._last_t
        if dt <= 1e-12:
            return self._last_filtered
        derivative = (value - self._last_raw) / dt
        derivative_alpha = self._alpha(self.d_cutoff, dt)
        derivative_hat = derivative_alpha * derivative + (1.0 - derivative_alpha) * self._last_derivative
        cutoff = self.min_cutoff + self.beta * abs(derivative_hat)
        alpha = self._alpha(cutoff, dt)
        filtered = alpha * value + (1.0 - alpha) * self._last_filtered
        self._last_t = timestamp_s
        self._last_raw = value
        self._last_filtered = filtered
        self._last_derivative = derivative_hat
        return filtered


class _TemporalTracker:
    """Shared lock/coast/occlusion state machine for fixed-size coordinates."""

    def __init__(self, *, coordinate_count: int, min_cutoff: float, beta: float,
                 d_cutoff: float, max_coast_s: float, max_jump_norm: float,
                 min_confidence: float, evidence_kind: str) -> None:
        self.min_cutoff = _positive(min_cutoff, "min_cutoff")
        self.beta = _finite_number(beta, "beta")
        if self.beta < 0.0:
            raise ValueError("beta must be non-negative")
        self.d_cutoff = _positive(d_cutoff, "d_cutoff")
        self.max_coast_s = _positive(max_coast_s, "max_coast_s")
        self.max_jump_norm = _positive(max_jump_norm, "max_jump_norm")
        self.min_confidence = _finite_number(min_confidence, "min_confidence")
        if not 0.0 <= self.min_confidence <= 1.0:
            raise ValueError("min_confidence must be in [0, 1]")
        if evidence_kind not in VALID_EVIDENCE_KINDS:
            raise ValueError(f"invalid evidence_kind: {evidence_kind!r}")
        self.evidence_kind = evidence_kind
        self._coordinate_count = coordinate_count
        self.reset()

    def reset(self) -> None:
        self._filters = [OneEuroFilter(self.min_cutoff, self.beta, self.d_cutoff)
                         for _ in range(self._coordinate_count)]
        self._last_timestamp: float | None = None
        self._last_valid_t: float | None = None
        self._last_value: tuple[float, ...] | None = None
        self._locked = False
        self._has_ever_locked = False

    def _validate_value(self, value: Any) -> tuple[float, ...]:
        raise NotImplementedError

    def _valid_smoothed(self, values: tuple[float, ...]) -> bool:
        return True

    def _jump(self, new: tuple[float, ...], old: tuple[float, ...]) -> float:
        return max(abs(a - b) for a, b in zip(new, old))

    def _result(self, state: str, value: Any, confidence: float, stale_s: float,
                unknown: bool, reacquired: bool) -> dict[str, Any]:
        return {
            "schema": SCHEMA_AR_TRACKER,
            "evidence_kind": self.evidence_kind,
            "unknown_policy": UNKNOWN_POLICY,
            "state": state,
            self._value_key: value,
            "confidence": confidence,
            "stale_s": stale_s,
            "unknown": unknown,
            "reacquired": reacquired,
        }

    def _update(self, value: Any, *, timestamp_s: float, confidence: float = 1.0,
                occluded: bool = False) -> dict[str, Any]:
        timestamp_s = _finite_number(timestamp_s, "timestamp_s")
        confidence = _finite_number(confidence, "confidence")
        if not 0.0 <= confidence <= 1.0:
            raise ValueError("confidence must be in [0, 1]")
        if not isinstance(occluded, bool):
            raise ValueError("occluded must be a bool")
        if self._last_timestamp is not None and timestamp_s < self._last_timestamp:
            raise ValueError("timestamp_s must be monotonic")

        elapsed = (max(0.0, timestamp_s - self._last_valid_t)
                   if self._last_valid_t is not None else 0.0)
        if occluded:
            self._last_timestamp = timestamp_s
            for filt in self._filters:
                filt.reset()
            self._locked = False
            self._last_value = None
            return self._result("occluded", None, confidence, elapsed, True, False)

        if value is not None and confidence >= self.min_confidence:
            raw = self._validate_value(value)
            self._last_timestamp = timestamp_s
            reacquired = self._has_ever_locked and not self._locked
            if self._locked and self._last_value is not None and self._jump(raw, self._last_value) > self.max_jump_norm:
                reacquired = True
                for filt in self._filters:
                    filt.reset()
            filtered = tuple(filt.filter(component, timestamp_s)
                             for filt, component in zip(self._filters, raw))
            if not self._valid_smoothed(filtered):
                for filt in self._filters:
                    filt.reset()
                filtered = tuple(filt.filter(component, timestamp_s)
                                 for filt, component in zip(self._filters, raw))
                reacquired = True
            self._last_value = filtered
            self._last_valid_t = timestamp_s
            self._locked = True
            self._has_ever_locked = True
            return self._result("locked", self._format_value(filtered), confidence, 0.0, False, reacquired)

        self._last_timestamp = timestamp_s
        if self._locked and self._last_valid_t is not None and elapsed <= self.max_coast_s:
            return self._result("coasting", self._format_value(self._last_value), confidence, elapsed, False, False)
        for filt in self._filters:
            filt.reset()
        self._locked = False
        self._last_value = None
        return self._result("lost", None, confidence, elapsed, True, False)


class TemporalAnchorTracker(_TemporalTracker):
    """Smooth a normalized (x1, y1, x2, y2) anchor box."""

    _value_key = "smoothed_box_norm"

    def __init__(self, *, min_cutoff: float = 1.2, beta: float = 0.08,
                 d_cutoff: float = 1.0, max_coast_s: float = 1.0,
                 max_jump_norm: float = 0.18, min_confidence: float = 0.35,
                 evidence_kind: str = "unknown") -> None:
        super().__init__(coordinate_count=4, min_cutoff=min_cutoff, beta=beta,
                         d_cutoff=d_cutoff, max_coast_s=max_coast_s,
                         max_jump_norm=max_jump_norm, min_confidence=min_confidence,
                         evidence_kind=evidence_kind)

    def update(self, box_norm: tuple[float, float, float, float] | None, *,
               timestamp_s: float, confidence: float = 1.0,
               occluded: bool = False) -> dict[str, Any]:
        return self._update(box_norm, timestamp_s=timestamp_s,
                            confidence=confidence, occluded=occluded)

    def _validate_value(self, value: Any) -> tuple[float, ...]:
        try:
            if len(value) != 4:
                raise ValueError
            box = tuple(_finite_number(v, "box_norm coordinate") for v in value)
        except (TypeError, ValueError) as exc:
            raise ValueError("box_norm must contain four finite coordinates") from exc
        x1, y1, x2, y2 = box
        if not (0.0 <= x1 < x2 <= 1.0 and 0.0 <= y1 < y2 <= 1.0):
            raise ValueError("box_norm must be ordered and lie within [0, 1]")
        return box

    def _valid_smoothed(self, values: tuple[float, ...]) -> bool:
        if len(values) != 4:
            return False
        x1, y1, x2, y2 = values
        return 0.0 <= x1 < x2 <= 1.0 and 0.0 <= y1 < y2 <= 1.0

    def _format_value(self, values: tuple[float, ...]) -> tuple[float, float, float, float]:
        x1, y1, x2, y2 = (max(0.0, min(1.0, value)) for value in values)
        epsilon = 1e-9
        if x2 <= x1:
            if x1 >= 1.0:
                x1 = 1.0 - epsilon
            x2 = min(1.0, x1 + epsilon)
        if y2 <= y1:
            if y1 >= 1.0:
                y1 = 1.0 - epsilon
            y2 = min(1.0, y1 + epsilon)
        return x1, y1, x2, y2


class TemporalQuadTracker(_TemporalTracker):
    """Smooth four normalized perspective corners in their supplied order."""

    _value_key = "smoothed_quad"

    def __init__(self, *, min_cutoff: float = 1.2, beta: float = 0.08,
                 d_cutoff: float = 1.0, max_coast_s: float = 1.0,
                 max_jump_norm: float = 0.18, min_confidence: float = 0.35,
                 evidence_kind: str = "unknown") -> None:
        super().__init__(coordinate_count=8, min_cutoff=min_cutoff, beta=beta,
                         d_cutoff=d_cutoff, max_coast_s=max_coast_s,
                         max_jump_norm=max_jump_norm, min_confidence=min_confidence,
                         evidence_kind=evidence_kind)

    def update(self, quad: tuple[tuple[float, float], tuple[float, float],
                                 tuple[float, float], tuple[float, float]] | None, *,
               timestamp_s: float, confidence: float = 1.0,
               occluded: bool = False) -> dict[str, Any]:
        return self._update(quad, timestamp_s=timestamp_s,
                            confidence=confidence, occluded=occluded)

    def _validate_value(self, value: Any) -> tuple[float, ...]:
        try:
            if len(value) != 4:
                raise ValueError
            points = tuple(tuple(_finite_number(v, "quad coordinate") for v in point)
                           for point in value)
            if any(len(point) != 2 for point in points):
                raise ValueError
        except (TypeError, ValueError) as exc:
            raise ValueError("quad must contain four finite coordinate pairs") from exc
        if any(not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0) for x, y in points):
            raise ValueError("quad coordinates must lie within [0, 1]")
        flat = tuple(component for point in points for component in point)
        if not self._valid_smoothed(flat):
            raise ValueError("quad corners must form a non-degenerate convex polygon")
        return flat

    def _valid_smoothed(self, values: tuple[float, ...]) -> bool:
        if len(values) != 8:
            return False
        pts = tuple((values[i], values[i + 1]) for i in range(0, 8, 2))
        crosses = []
        for i in range(4):
            ax, ay = pts[(i + 1) % 4][0] - pts[i][0], pts[(i + 1) % 4][1] - pts[i][1]
            bx, by = pts[(i + 2) % 4][0] - pts[(i + 1) % 4][0], pts[(i + 2) % 4][1] - pts[(i + 1) % 4][1]
            crosses.append(ax * by - ay * bx)
        return all(c > 1e-12 for c in crosses) or all(c < -1e-12 for c in crosses)

    def _format_value(self, values: tuple[float, ...]) -> tuple[tuple[float, float], ...]:
        return tuple((max(0.0, min(1.0, values[i])),
                      max(0.0, min(1.0, values[i + 1]))) for i in range(0, 8, 2))

