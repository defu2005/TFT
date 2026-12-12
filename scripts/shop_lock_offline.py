"""Offline only. Request a desired lock state and corroborate the visible result.

The checkpoint has no lock action. A separate, experimental rule can reserve a
card it would choose at one additional gold. The simulation owns all dispatch.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from PIL import Image

from client_gesture import plan_gesture
from propose_hud_image import frame_proposal
from student_batch_intent import _shop
from tft_local_vision.inspection_layout import robin_inspection_layout


@dataclass(frozen=True)
class LockFrame:
    capture_ms: int
    round_id: str
    home: bool
    phase: str
    hud: dict
    image: Image.Image


@dataclass(frozen=True)
class LockSignature:
    round_id: str
    size: tuple
    economy: tuple
    shop: tuple
    roster: tuple
    free: tuple


@dataclass(frozen=True)
class LockRequest:
    locked: bool
    slot: int
    unit: str
    signature: LockSignature
    capture_ms: int


@dataclass(frozen=True)
class ConfirmedHold:
    slot: int
    unit: str
    shop: tuple
    confirmed_ms: int


class LockCalibration:
    """Paired labelled open/closed icon crops. Unknown is never treated as open."""
    def __init__(self, opened, closed, box):
        self.size = width, height = opened.size
        left, top, right, bottom = box
        if (closed.size != self.size or width*9 != height*16
                or not all(type(n) is int for n in box)
                or not (.12*width <= left < right <= .88*width and .76*height <= top < bottom <= height)
                or not (8 <= right-left <= .07*width and 8 <= bottom-top <= .12*height)):
            raise ValueError("Invalid shop lock calibration")
        self.box = tuple(box)
        self.point = ((left+right)//2, (top+bottom)//2)
        self.samples = tuple(self._crop(frame) for frame in (opened, closed))
        self.mask = np.abs(self.samples[0]-self.samples[1]).max(axis=2) >= 40
        if self.mask.mean() < .05 or any(np.ptp(tile, axis=(0, 1)).max() < 20 for tile in self.samples):
            raise ValueError("Indistinguishable shop lock samples")

    def _crop(self, image):
        return np.asarray(image.crop(self.box).convert("RGB"), dtype=np.int16)

    def read(self, image):
        if image.size != self.size:
            return None
        current = self._crop(image)
        matches = []
        for locked, sample in zip((False, True), self.samples):
            delta = np.abs(sample-current).max(axis=2)
            if delta.mean() <= 10 and (delta[self.mask] <= 24).mean() >= .95:
                matches.append(locked)
        return matches[0] if len(matches) == 1 else None


def _signature(frame, bench):
    hud = frame.hud
    if (bench is None or frame.home is not True or frame.phase != "chuan_bi"
            or not isinstance(frame.round_id, str) or not frame.round_id.strip()
            or type(frame.capture_ms) is not int or frame.capture_ms < 0
            or not isinstance(hud, dict) or hud.get("hudDetected") is not True or hud.get("set") != 19
            or not isinstance(hud.get("xp"), dict) or frame.image.width*9 != frame.image.height*16):
        return None
    shop = _shop(hud.get("shopSlots"))
    values = tuple(hud.get(key) for key in ("gold", "level", "hp", "xpPrice", "rerollPrice"))
    values += (hud["xp"].get("current"), hud["xp"].get("needed"))
    if (shop is None or not all(type(n) is int and n >= 0 for n in values)
            or not 1 <= hud["level"] <= 10 or not hud["hp"] or hud["xpPrice"] != 4
            or hud["rerollPrice"] not in (0, 2) or values[-2] >= values[-1]):
        return None
    targets = robin_inspection_layout(frame.image)["targets"]
    free = tuple(sorted(i for i in bench.empty_slots(frame.image) if f"bench:{i}" not in targets))
    if not free:
        return None
    return LockSignature(frame.round_id, frame.image.size, values, tuple(zip(*shop)), tuple(sorted(targets)), free)


def retention_request(frame, weights, bench, *, held=None):
    """Ask for one counterfactual purchase. Never project unknown round income as actual gold."""
    signature = _signature(frame, bench)
    if signature is None:
        return None
    hud = frame.hud
    current = frame_proposal(frame.image, hud, weights, bench_vacancy=bench)
    if not current.get("verifiedEmptyBenchSlots"):
        return None
    if held is not None:
        # Release only the previously confirmed reservation of the very same offer.
        if (not isinstance(held, ConfirmedHold) or frame.capture_ms <= held.confirmed_ms
                or signature.shop != held.shop or not 1 <= held.slot <= 5
                or signature.shop[held.slot-1][1] != held.unit
                or current.get("proposal") != f"buy_{held.slot}"):
            return None
        return LockRequest(False, held.slot, held.unit, signature, frame.capture_ms)
    if current.get("proposal") != "hold":
        return None
    forecast = frame_proposal(frame.image, dict(hud, gold=hud["gold"]+1), weights, bench_vacancy=bench)
    action = forecast.get("proposal", "")
    if not action.startswith("buy_"):
        return None
    slot = int(action[4:])
    card = hud["shopSlots"][slot-1]
    if card["price"] != hud["gold"]+1:
        return None
    return LockRequest(True, slot, card["id"], signature, frame.capture_ms)


class LockAttempt:
    """One bounded attempt per intent. The caller cannot click twice through this object."""
    def __init__(self, calibration, request, bench):
        self.calibration = calibration
        self.bench = bench
        self.request = request
        self.planned_ms = self.image_ms = self.sent_ms = self.last_ms = None
        self.closed = False
        self.stable = 0
        self.confirmed_hold = None

    def plan(self, first, fresh, *, now_ms):
        if self.closed or self.planned_ms is not None:
            return {"status": "blocked"}
        self.closed = True
        request = self.request
        if (not isinstance(request, LockRequest) or type(request.locked) is not bool
                or type(request.slot) is not int or not 1 <= request.slot <= 5
                or not isinstance(request.unit, str) or not request.unit
                or type(now_ms) is not int or type(first.capture_ms) is not int
                or type(fresh.capture_ms) is not int or first.capture_ms != request.capture_ms
                or not first.capture_ms < fresh.capture_ms <= now_ms or now_ms-fresh.capture_ms > 250
                or now_ms-first.capture_ms >= 3000 or not request.signature
                or _signature(first, self.bench) != request.signature
                or _signature(fresh, self.bench) != request.signature
                or request.signature.shop[request.slot-1][1] != request.unit):
            return {"status": "replan", "reason": "lock_context_changed"}
        price = request.signature.shop[request.slot-1][0]
        gold = fresh.hud["gold"]
        if (request.locked and price != gold+1) or (not request.locked and price > gold):
            return {"status": "replan", "reason": "lock_price_changed"}
        before = self.calibration.read(first.image)
        if before is None or self.calibration.read(fresh.image) is not before:
            return {"status": "replan", "reason": "lock_unverified"}
        if before is request.locked:
            return {"status": "already_satisfied"}
        layout = {"size": list(fresh.image.size), "targets": {"control:lock": self.calibration.point}}
        gesture = plan_gesture(layout, "toggle-lock", "control:lock")
        self.closed = False
        self.planned_ms, self.image_ms = now_ms, fresh.capture_ms
        return dict(status="planned", decisionSource="shop_retention_rule", lockedBefore=before,
                    desiredLocked=request.locked, slot=request.slot, unit=request.unit, gesture=gesture)

    def dispatched(self, sent_ms):
        if (self.closed or self.planned_ms is None or self.sent_ms is not None
                or type(sent_ms) is not int or not self.planned_ms <= sent_ms <= self.image_ms+250):
            self.closed = True
            raise ValueError("Unexpected or late lock dispatch")
        self.sent_ms = self.last_ms = sent_ms

    def observe(self, frame):
        if self.closed:
            return {"status": "closed"}
        if type(frame.capture_ms) is not int:
            self.closed = True
            return {"status": "unknown", "reason": "lock_time_unverified"}
        if (self.sent_ms is None and self.planned_ms is not None
                and frame.capture_ms-self.planned_ms >= 3000):
            self.closed = True
            return {"status": "unknown", "reason": "lock_dispatch_missing"}
        if self.sent_ms is None or frame.capture_ms <= self.last_ms:
            return {"status": "waiting"}
        self.last_ms = frame.capture_ms
        if frame.capture_ms-self.sent_ms >= 3000 or _signature(frame, self.bench) != self.request.signature:
            self.closed = True
            return {"status": "unknown", "reason": "lock_timeout_or_context_change"}
        visible = self.calibration.read(frame.image)
        self.stable = self.stable+1 if visible is self.request.locked else 0
        if self.stable < 2:
            return {"status": "waiting"}
        self.closed = True
        if visible:
            self.confirmed_hold = ConfirmedHold(self.request.slot, self.request.unit,
                                                self.request.signature.shop, frame.capture_ms)
        return {"status": "matches_proposal", "locked": visible}
