"""Classify only context with current visible evidence from one source frame."""
from hud_ocr import pixel_box
from hud_set19 import decode_signature, matches_signature


POSITIVE = ("capacity", "arena", "controls")
NEGATIVE = ("scouting", "combat", "transition", "occluded")


class ReplayContext:
    def __init__(self, profile, frame_size):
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
                signatures = tuple(map(decode_signature, entry["signatures"]))
                error, correlation = entry["max_error"], entry["min_correlation"]
                if (box[2] - box[0] < 8 or box[3] - box[1] < 8 or not signatures
                        or not 0 < error <= 255 or not 0 < correlation <= 1):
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
            if all(any(matches_signature(regions[box], signature, max_error=error,
                                         min_correlation=correlation)
                       for signature in signatures) for box, signatures, error, correlation in anchors):
                matches.append(name)

        view = "unknown"
        if "scouting" in matches:
            view = "scouting"
        elif "arena" in matches and "controls" in matches:
            view = "self"

        phase = next((name for name in ("occluded", "transition", "combat") if name in matches), None)
        phase = phase or ("planning" if "capacity" in matches else "unknown")
        if phase == "planning" and view == "self":
            self.readable_frames = min(2, self.readable_frames + 1)
            reason = "confirmed" if self.readable_frames == 2 else "confirming"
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
        return {"phase": phase, "view": view, "eligible": self.readable_frames == 2,
                "reason": reason, "evidence": matches}
