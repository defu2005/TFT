"""Classify only context with current visible evidence from one source frame."""
from math import ceil

from PIL import ImageChops

from hud_ocr import pixel_box
from hud_set19 import decode_signature, matches_signature


POSITIVE = ("capacity", "arena", "controls")
NEGATIVE = ("scouting", "combat", "transition", "occluded")
PORTAL_RED = [255 if value < 65 else 0 for value in range(256)]
PORTAL_GREEN = [255 if value < 140 else 0 for value in range(256)]
PORTAL_BLUE = [255 if value > 155 else 0 for value in range(256)]


def blue_portal_matches(region, minimum_fraction):
    red, green, blue = region.convert("RGB").split()
    blue_ring = ImageChops.multiply(red.point(PORTAL_RED), green.point(PORTAL_GREEN))
    blue_ring = ImageChops.multiply(blue_ring, blue.point(PORTAL_BLUE))
    return blue_ring.histogram()[255] >= ceil(region.width * region.height * minimum_fraction)


def anchor_matches(region, signatures, error, correlation):
    if signatures is None:
        return blue_portal_matches(region, error)
    return any(matches_signature(region, signature, max_error=error, min_correlation=correlation)
               for signature in signatures)


class ReplayContext:
    def __init__(self, profile, frame_size, *, confirmation_frames=2):
        if type(confirmation_frames) is not int or confirmation_frames < 2:
            raise ValueError("replay context requires at least two confirmation frames")
        self.confirmation_frames = confirmation_frames
        self.readable_frames = 0
        self.groups = {}
        for name, entries in (profile or {}).items():
            if name not in (*POSITIVE, *NEGATIVE) or not entries:
                raise ValueError(f"invalid replay context evidence group: {name}")
            anchors = []
            for entry in entries:
                normalized = entry["box"]
                if len(normalized) != 4 or not all(0 <= value <= 1 for value in normalized):
                    raise ValueError(f"invalid replay context box: {name}")
                box = pixel_box(normalized, frame_size)
                if box[2] - box[0] < 8 or box[3] - box[1] < 8:
                    raise ValueError(f"replay context box is too small: {name}")
                if name == "transition" and entry.get("blue_portal") is True:
                    fraction = entry.get("minimum_fraction", .0003)
                    if not 0 < fraction <= 1:
                        raise ValueError("invalid portal color fraction")
                    anchors.append((box, None, fraction, None))
                    continue
                signatures = tuple(map(decode_signature, entry["signatures"]))
                error, correlation = entry["max_error"], entry["min_correlation"]
                if not signatures or not 0 < error <= 255 or not 0 < correlation <= 1:
                    raise ValueError(f"invalid replay context anchor: {name}")
                anchors.append((box, signatures, error, correlation))
            self.groups[name] = anchors
        if self.groups and not all(name in self.groups for name in POSITIVE):
            raise ValueError("replay context requires capacity, arena and controls evidence")
        self.boxes = tuple(dict.fromkeys(box for group in self.groups.values()
                                        for box, *_ in group))

    def observe(self, crop):
        regions = {box: crop(box) for box in self.boxes}
        matches = []
        for name, anchors in self.groups.items():
            combine = all if name in POSITIVE else any
            if combine(anchor_matches(regions[box], signatures, error, correlation)
                       for box, signatures, error, correlation in anchors):
                matches.append(name)

        view = "unknown"
        if "scouting" in matches:
            view = "scouting"
        elif "arena" in matches and "controls" in matches:
            view = "self"

        phase = next((name for name in ("occluded", "transition", "combat") if name in matches), None)
        phase = phase or ("planning" if "capacity" in matches else "unknown")
        if phase == "planning" and view == "self":
            self.readable_frames = min(self.confirmation_frames, self.readable_frames + 1)
            reason = "confirmed" if self.readable_frames == self.confirmation_frames else "confirming"
        else:
            self.readable_frames = 0
            if not self.groups:
                reason = "profile_missing"
            elif view == "scouting":
                reason = "scouting"
            elif phase != "planning":
                reason = "capacity_missing" if phase == "unknown" else phase
            else:
                reason = "arena_missing" if "arena" not in matches else "controls_missing"
        return {"phase": phase, "view": view, "eligible": self.readable_frames == self.confirmation_frames,
                "reason": reason, "evidence": matches}
