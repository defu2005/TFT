"""Offline context classifier for one ordered stream of source frames."""
from dataclasses import dataclass

from hud_ocr import pixel_box
from hud_set19 import decode_signature, matches_signature


POSITIVE = ("capacity", "arena", "controls")
NEGATIVE = ("scouting", "combat", "transition", "occluded")
ANCHOR_FIELDS = {"box", "signatures", "max_error", "min_correlation"}


def positive_pair(value):
    return (isinstance(value, (tuple, list)) and len(value) == 2
            and all(type(n) is int and n > 0 for n in value))


@dataclass(frozen=True)
class FrameIdentity:
    stream_id: str
    frame: int
    pts: int
    time_base: tuple[int, int]
    frame_size: tuple[int, int]


def closed(reason):
    return {"phase": "unknown", "view": "unknown", "eligible": False, "reason": reason, "evidence": []}


class ReplayContext:
    def __init__(self, profile, frame_size):
        self._profile = profile
        self._detector = _ContextEvidence(profile, frame_size)
        self._frame_size = tuple(frame_size)
        self._stream_key = None
        self._last_point = None

    def observe(self, crop, identity=None):
        """Check the source envelope before counting evidence from the crop."""
        if (not isinstance(identity, FrameIdentity)
                or not isinstance(identity.stream_id, str) or not identity.stream_id.strip()
                or type(identity.frame) is not int or identity.frame < 0
                or type(identity.pts) is not int
                or not positive_pair(identity.time_base) or not positive_pair(identity.frame_size)):
            self._detector.readable_frames = 0
            return closed("frame_identity_missing")

        frame_size = tuple(identity.frame_size)
        stream_key = (identity.stream_id, tuple(identity.time_base), frame_size)
        point = (identity.frame, identity.pts)
        if stream_key != self._stream_key:
            self._detector.readable_frames = 0
            if frame_size != self._frame_size:
                try:
                    self._detector = _ContextEvidence(self._profile, frame_size)
                except ValueError:
                    return closed("frame_geometry_invalid")
                self._frame_size = frame_size
            previous_stream = self._stream_key
            self._stream_key = stream_key
            if previous_stream is not None:
                self._last_point = point
                return closed("frame_source_changed")
        elif point == self._last_point:
            self._detector.readable_frames = 0
            return closed("duplicate_frame")
        elif point[0] <= self._last_point[0] or point[1] <= self._last_point[1]:
            self._detector.readable_frames = 0
            return closed("frame_order_invalid")

        self._last_point = point
        return self._detector.observe(crop)


class _ContextEvidence:
    def __init__(self, profile, frame_size):
        if not positive_pair(frame_size):
            raise ValueError("invalid replay frame size")
        self.readable_frames = 0
        self.groups = {}
        self.boxes = ()
        if profile is None or profile == {}:
            return
        if not isinstance(profile, dict) or not positive_pair(profile.get("aspect_ratio")):
            raise ValueError("replay context requires a positive aspect_ratio pair")
        width, height = frame_size
        ref_width, ref_height = profile["aspect_ratio"]
        if width * ref_height != height * ref_width:
            raise ValueError("replay frame aspect ratio does not match context profile")
        if not all(name in profile for name in POSITIVE):
            raise ValueError("replay context requires capacity, arena and controls evidence")

        for name, entries in profile.items():
            if name == "aspect_ratio":
                continue
            if name not in (*POSITIVE, *NEGATIVE) or not isinstance(entries, list) or not entries:
                raise ValueError(f"invalid replay context evidence group: {name}")
            anchors = []
            for entry in entries:
                if not isinstance(entry, dict) or entry.keys() != ANCHOR_FIELDS:
                    raise ValueError(f"invalid replay context anchor: {name}")
                normalized = entry["box"]
                if (not isinstance(normalized, list) or len(normalized) != 4
                        or not all(type(value) in (float, int) and 0 <= value <= 1 for value in normalized)
                        or not (normalized[0] < normalized[2] and normalized[1] < normalized[3])):
                    raise ValueError(f"invalid replay context box: {name}")
                box = pixel_box(normalized, frame_size)
                values = entry["signatures"]
                if (not isinstance(values, list) or not values
                        or any(not isinstance(value, str) or len(value) != 128 for value in values)):
                    raise ValueError(f"invalid replay context signatures: {name}")
                signatures = tuple(map(decode_signature, values))
                error, correlation = entry["max_error"], entry["min_correlation"]
                if (box[2] - box[0] < 8 or box[3] - box[1] < 8
                        or type(error) not in (int, float) or type(correlation) not in (int, float)
                        or not 0 < error <= 255 or not 0 < correlation <= 1):
                    raise ValueError(f"invalid replay context anchor: {name}")
                anchors.append((box, signatures, error, correlation))
            self.groups[name] = anchors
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
