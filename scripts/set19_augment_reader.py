"""Read a calibrated Set 19 augment panel from the current image."""
from dataclasses import dataclass
from math import isfinite

from hud_ocr import pixel_box
from set19_board import Anchor, distance, reading, sample, signatures


@dataclass(frozen=True)
class ChoiceRegion:
    box: tuple
    templates: dict

    def match(self, crop, max_error, min_margin):
        pixels = sample(crop(self.box))
        ranked = sorted((distance(pixels, examples), label) for label, examples in self.templates.items())
        error, choice = ranked[0]
        if error > max_error or (len(ranked) > 1 and ranked[1][0] - error < min_margin):
            return None
        return choice


class AugmentReader:
    def __init__(self, profile):
        self.size = tuple(profile["size"])
        self.error = profile["max_error"]
        self.margin = profile["min_margin"]
        if (len(self.size) != 2 or any(type(n) is not int or n < 8 for n in self.size)
                or any(not isfinite(n) or not 0 < n < 255 for n in (self.error, self.margin))):
            raise ValueError("invalid augment profile geometry or threshold")

        def region(item):
            coordinates = item["box"]
            if len(coordinates) != 4 or any(not 0 <= v <= 1 for v in coordinates):
                raise ValueError("invalid augment crop")
            box = pixel_box(coordinates, self.size)
            if box[2] - box[0] < 8 or box[3] - box[1] < 8:
                raise ValueError("augment crop is too small")
            return box

        self.anchors = [Anchor(region(item), signatures(item["signatures"])) for item in profile["anchors"]]
        if len({anchor.box for anchor in self.anchors}) < 2 or len(profile["slots"]) != 3:
            raise ValueError("augment panels require two visible anchors and exactly three slots")

        def choice(item):
            if not item["templates"] or not all(isinstance(label, str) and label.strip() for label in item["templates"]):
                raise ValueError("augment choice has invalid labels")
            return ChoiceRegion(region(item), {label: signatures(values) for label, values in item["templates"].items()})

        self.slots = [(choice(slot["card"]), choice(slot["reroll"])) for slot in profile["slots"]]
        self.boxes = tuple(anchor.box for anchor in self.anchors) + tuple(part.box for slot in self.slots for part in slot)
        if len(set(self.boxes)) != len(self.boxes) or any(set(reroll.templates) != {"enabled", "disabled"} for _, reroll in self.slots):
            raise ValueError("augment slots require distinct crops and both reroll states")

    def read(self, image, evidence):
        if image.size != self.size:
            return reading(None, evidence, "augment_profile_size_mismatch")
        return self.observe(image.crop, evidence)

    def observe(self, crop, evidence):
        if not all(anchor.matches(crop, self.error) for anchor in self.anchors):
            return reading(None, evidence, "augment_panel_unconfirmed")
        slots = []
        for card, reroll in self.slots:
            name = card.match(crop, self.error, self.margin)
            button = reroll.match(crop, self.error, self.margin)
            identity = {"id": None, "display_name": name} if name is not None else None
            slots.append({
                "identity": reading(identity, evidence, "augment_identity_unreadable" if identity is None else None),
                "reroll_available": reading(None if button is None else button == "enabled", evidence,
                                            "augment_reroll_unreadable" if button is None else None),
            })
        return reading(slots, evidence)
