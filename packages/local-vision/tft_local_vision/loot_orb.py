"""Locate calibrated loot in visible board screenshots."""
import json
from math import ceil, dist, floor
from pathlib import Path

import numpy as np
from PIL import Image


LOOT_KINDS = frozenset(("white_gray", "blue", "gold", "prismatic", "component", "loose_coin"))


def cyan_pixels(image, step=1):
    red, green, blue = np.asarray(image.convert("RGB"))[::step, ::step].astype(np.int16).transpose(2, 0, 1)
    return (green > 145) & (blue > 185) & (green - red > 55) & (blue - red > 65)


def loot_pixels(image, kind, step=1):
    if kind == "blue":
        return cyan_pixels(image, step)
    red, green, blue = np.asarray(image.convert("RGB"))[::step, ::step].astype(np.int16).transpose(2, 0, 1)
    high, low = np.maximum(np.maximum(red, green), blue), np.minimum(np.minimum(red, green), blue)
    if kind == "white_gray":
        return (low >= 128) & (high-low <= 65)
    if kind in ("gold", "loose_coin"):
        return (red >= 150) & (green >= 108) & (red-blue >= 42) & (green-blue >= 25)
    return (high >= 205) & (high-low >= 55)


class LootTemplate:
    """Match a silhouette calibrated from an operator-labeled crop."""

    def __init__(self, reference, orb_box, search_box, min_score=.60, *, kind, sample_step=1):
        if kind not in LOOT_KINDS or not 0 < min_score <= 1 or sample_step not in (1, 2):
            raise ValueError("Invalid loot template kind or threshold")
        self.kind = kind
        self.sample_step = sample_step
        self.size = reference.size
        self.search_box = search_box
        self.min_score = min_score
        for box in (orb_box, search_box):
            left, top, right, bottom = box
            if not (0 <= left < right <= reference.width and 0 <= top < bottom <= reference.height):
                raise ValueError("Loot calibration crop is outside the screenshot")
        self.template = loot_pixels(reference.crop(orb_box), self.kind, sample_step)
        self.template_area = int(self.template.sum())
        self.height, self.width = self.template.shape
        left, top, right, bottom = search_box
        search_h, search_w = ((bottom-top+sample_step-1)//sample_step, (right-left+sample_step-1)//sample_step)
        if not self.template_area or self.width > search_w or self.height > search_h:
            raise ValueError("Loot calibration needs a visible template inside a larger search area")
        full_shape = search_h + self.height - 1, search_w + self.width - 1
        self.fft_shape = tuple(1 << (size - 1).bit_length() for size in full_shape)
        self.template_fft = np.fft.rfft2(self.template[::-1, ::-1], s=self.fft_shape, axes=(0, 1))

    def find(self, frame, **options):
        return self.observe(frame, **options)[1]

    def _near_box(self, near):
        """Bound the original center filter on the calibration's sampling grid."""
        step = self.sample_step
        left, top, right, bottom = self.search_box

        def span(start, end, center, cells):
            radius = cells * step // 3
            first = max(0, ceil((center-radius-start)/step) - cells//2)
            last = min((end-start+step-1)//step - cells,
                       floor((center+radius-start)/step) - cells//2)
            if first > last:
                return None
            return start + first*step, min(end, start + (last+cells)*step)

        xs = span(left, right, near[0], self.width)
        ys = span(top, bottom, near[1], self.height)
        if xs and ys:
            return xs[0], ys[0], xs[1], ys[1]
        return None

    def observe(self, frame, *, near=None, allow_multiple=False, expected=None, excluded=()):
        if expected and expected != self.kind:
            return "unknown", None
        if frame.size != self.size:
            return "unknown", None
        step = self.sample_step
        box = self.search_box if near is None else self._near_box(near)
        if box is None:
            return "absent", None
        mask = loot_pixels(frame.crop(box), self.kind, step)
        shape, kernel = self.fft_shape, self.template_fft
        if near is not None:
            # Only the valid convolution is used. Wraparound affects the discarded border.
            shape = tuple(1 << (n-1).bit_length() for n in mask.shape)
            kernel = np.fft.rfft2(self.template[::-1, ::-1], s=shape, axes=(0, 1))
        hits = np.fft.irfft2(np.fft.rfft2(mask, s=shape, axes=(0, 1)) *
                             kernel, s=shape, axes=(0, 1))
        hits = np.rint(hits[self.height-1:mask.shape[0], self.width-1:mask.shape[1]])
        counts = np.pad(mask, ((1, 0), (1, 0))).cumsum(axis=0).cumsum(axis=1)
        h, w = self.height, self.width
        area = counts[h:, w:] - counts[:-h, w:] - counts[h:, :-w] + counts[:-h, :-w]
        scores = hits / (area + self.template_area - hits)
        left, top, _, _ = box
        xs = left + (np.arange(scores.shape[1]) + w//2) * step
        ys = top + (np.arange(scores.shape[0]) + h//2) * step
        for x, y in excluded:
            duplicate = (abs(ys-y)[:, None] <= h*step//3) & (abs(xs-x)[None, :] <= w*step//3)
            scores[duplicate] = 0
        y, x = np.unravel_index(scores.argmax(), scores.shape)
        score = float(scores[y, x])
        if score < self.min_score:
            return "absent", None
        # Adjacent offsets represent the same glyph. Reject another separated candidate.
        scores[max(0, y-h//2):y+h//2+1, max(0, x-w//2):x+w//2+1] = 0
        if not allow_multiple and scores.max() >= self.min_score:
            return "ambiguous", None
        target = f"loot:{self.kind}_orb" if self.kind != "loose_coin" else "loot:loose_coin"
        return "visible", {"target": target, "point": [int(left + (x + w//2) * step), int(top + (y + h//2) * step)],
                "score": round(score, 3)}


class BlueLootOrb(LootTemplate):
    def __init__(self, reference, orb_box, search_box, min_score=.60):
        super().__init__(reference, orb_box, search_box, min_score, kind="blue")


class LootRegistry:
    """Combine available calibrations without authorizing shadow-only classes."""

    def __init__(self, templates, *, margin=.12, overlap_radius=20):
        if not templates or not 0 < margin <= 1 or overlap_radius <= 0:
            raise ValueError("Invalid loot registry")
        if any(type(enabled) is not bool for _, enabled in templates):
            raise ValueError("Loot calibrations need a boolean dispatch flag")
        if len({template.size for template, _ in templates}) != 1:
            raise ValueError("Loot templates require the same input resolution")
        self.templates = templates
        self.margin = margin
        self.overlap_radius = overlap_radius

    @classmethod
    def load(cls, manifest):
        manifest = Path(manifest).resolve()
        data = json.loads(manifest.read_text(encoding="utf-8"))
        templates = []
        for entry in data["templates"]:
            name = entry["reference"]
            if not isinstance(name, str) or Path(name).name != name or name in (".", ".."):
                raise ValueError("Loot reference must name a file beside the manifest")
            with Image.open(manifest.parent / name) as image:
                detector = LootTemplate(image, tuple(entry["referenceBox"]), tuple(entry["searchBox"]),
                                        entry.get("minScore", .60), kind=entry["kind"], sample_step=entry.get("sampleStep", 1))
            templates.append((detector, entry.get("dispatchable", False)))
        return cls(templates)

    def find(self, frame, **options):
        return self.observe(frame, **options)[1]

    def _scan(self, frame, near, allow_multiple, expected, excluded=()):
        candidates = []
        unclear = False
        for template, enabled in self.templates:
            omit = tuple(point for kind, point in excluded if template.kind == kind)
            state, candidate = template.observe(frame, near=near, allow_multiple=allow_multiple, excluded=omit)
            if state in ("unknown", "ambiguous"):
                unclear = True
            if candidate:
                candidates.append(dict(candidate, kind=template.kind, dispatchable=enabled))
        return unclear, candidates

    def _select(self, candidates, near, allow_multiple, expected, actionable_only):
        selected = [item for item in candidates if (expected is None or expected == item["kind"])
                    and (not actionable_only or item["dispatchable"])]
        if not selected:
            # A different class at the tracked location is not proof of disappearance.
            return ("ambiguous" if candidates and near is not None else "absent"), None
        best = max(selected, key=lambda item: item["score"])
        if not allow_multiple and expected is None and any(
                dist(item["point"], best["point"]) > self.overlap_radius for item in selected):
            return "ambiguous", None
        for contender in candidates:
            if contender["kind"] != best["kind"] and dist(contender["point"], best["point"]) <= self.overlap_radius:
                if best["score"] - contender["score"] < self.margin:
                    return "ambiguous", None
        return "visible", best

    def observe(self, frame, *, near=None, allow_multiple=False, expected=None, actionable_only=False):
        if expected and not any(template.kind == expected for template, _ in self.templates):
            return "unknown", None
        unclear, candidates = self._scan(frame, near, allow_multiple, expected)
        if unclear:
            return "unknown", None
        return self._select(candidates, near, allow_multiple, expected, actionable_only)

    def planning_candidates(self, frame, *, allow_multiple=False, excluded=()):
        unclear, candidates = self._scan(frame, None, allow_multiple, None, excluded)
        if unclear:
            return None, None
        approved = self._select(candidates, None, allow_multiple, None, True)[1]
        all_classes = self._select(candidates, None, allow_multiple, None, False)[1]
        shadow = all_classes if all_classes and not all_classes["dispatchable"] else None
        return approved, shadow
