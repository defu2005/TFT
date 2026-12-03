"""Read calibrated Set 19 board patches from the current replay frame."""
from dataclasses import dataclass
from math import isfinite

from PIL import Image

from hud_ocr import pixel_box


def reading(value, evidence, reason=None):
    return {"status": "observed" if value is not None else "untested",
            "value": value, "evidence_ids": [evidence], "reason": reason}


def sample(image):
    return image.convert("RGB").resize((8, 8), Image.Resampling.BOX).tobytes()


def signatures(encoded):
    values = tuple(bytes.fromhex(value) for value in encoded)
    if not values or any(len(value) != 192 for value in values):
        raise ValueError("board template requires at least one 8×8 RGB signature")
    return values


def distance(actual, expected):
    return min(sum(abs(a - b) for a, b in zip(actual, template, strict=True)) / len(actual)
               for template in expected)


@dataclass(frozen=True)
class Anchor:
    box: tuple
    templates: tuple

    def matches(self, crop, error):
        return distance(sample(crop(self.box)), self.templates) <= error


class BoardReader:
    """An unmatched crop remains unknown, including at a configured empty tile."""

    def __init__(self, profile, size):
        if tuple(profile["size"]) != size:
            raise ValueError("scout profile resolution differs from the source")
        self.match_id = profile["match_id"]
        self.error = profile.get("max_error", 6)
        self.margin = profile.get("min_margin", 3)
        if not self.match_id or any(not isfinite(x) or not 0 < x < 255 for x in (self.error, self.margin)):
            raise ValueError("invalid scout match or template thresholds")
        self.boxes = []

        def box(coords):
            if len(coords) != 4 or any(not 0 <= n <= 1 for n in coords):
                raise ValueError("board crop requires normalized bounds")
            result = pixel_box(coords, size)
            if result[2] - result[0] < 8 or result[3] - result[1] < 8:
                raise ValueError("board crop is too small")
            self.boxes.append(result)
            return result

        def anchor(item):
            return Anchor(box(item["box"]), signatures(item["signatures"]))

        scope = profile["round"]
        self.stage, self.round = scope["stage"], scope["round"]
        if type(self.stage) is not int or type(self.round) is not int or self.stage < 1 or not 1 <= self.round <= 7:
            raise ValueError("invalid scout round")
        self.round_anchor = anchor(scope)
        self.views = []
        for view in profile["views"]:
            name, owner, calibration = view["view"], view["owner"], view["calibration_id"]
            orientation = view["orientation"]
            if (name not in ("self", "scouting") or not owner or not calibration or
                orientation not in ("normal", "rot180") or len(view["anchors"]) < 2):
                raise ValueError("board view requires owner, orientation and independent camera anchors")
            anchors = tuple(map(anchor, view["anchors"]))
            if len({item.box for item in anchors}) != len(anchors):
                raise ValueError("board camera anchors must use distinct crops")
            portal_overlap = view.get("allow_portal_overlap", False) is True
            if portal_overlap and (name != "scouting" or len(anchors) < 3):
                raise ValueError("portal color overlap requires an opponent view and three camera anchors")
            cells = {}
            cell_boxes = set()
            for cell in view["cells"]:
                row, col = cell["row"], cell["col"]
                if type(row) is not int or type(col) is not int or not 0 <= row < 4 or not 0 <= col < 7:
                    raise ValueError("invalid board row or column")
                position = (3 - row, 6 - col) if orientation == "rot180" else (row, col)
                if position in cells or not cell["offers"]:
                    raise ValueError("duplicate board cell or missing templates")
                bounds = box(cell["box"])
                if bounds in cell_boxes:
                    raise ValueError("duplicate board crop")
                cell_boxes.add(bounds)
                cells[position] = (bounds, {key: signatures(value) for key, value in cell["offers"].items()})
            self.views.append((name, owner, calibration, anchors, cells, portal_overlap))
        self.boxes = tuple(dict.fromkeys(self.boxes))

    def observe(self, crop, context, pts):
        scope = {"matchId": self.match_id, "stage": self.stage, "round": self.round}
        view, phase = context["view"], context["phase"]
        portal_overlap = (view == "scouting" and phase == "transition" and
                          set(context.get("evidence", ())) == {"scouting", "transition"} and
                          any(item[5] for item in self.views))
        if not (context["eligible"] or
                (view == "scouting" and phase in ("unknown", "planning")) or portal_overlap):
            return {**scope, "reason": "board_context_closed"}
        if not self.round_anchor.matches(crop, self.error):
            return {**scope, "reason": "board_round_unknown"}
        matches = [item for item in self.views if item[0] == view and (not portal_overlap or item[5]) and
                   all(anchor.matches(crop, self.error) for anchor in item[3])]
        if len(matches) != 1:
            return {**scope, "reason": "board_owner_unknown"}
        _, owner, calibration, _, cells, _ = matches[0]
        units, empty = [], []
        evidence = f"board-pts-{pts}"
        for (row, col), (box, offers) in cells.items():
            actual = sample(crop(box))
            ranked = sorted((distance(actual, templates), unit) for unit, templates in offers.items())
            error, unit = ranked[0]
            if error > self.error or (len(ranked) > 1 and ranked[1][0] - error < self.margin):
                continue
            position = reading({"zone": "board", "row": row, "col": col,
                                "calibration_id": calibration}, evidence)
            if unit == "empty":
                empty.append(position)
            else:
                units.append({"track_id": f"{evidence}-{row}-{col}", "kind": reading("champion", evidence),
                              "identity": reading({"id": unit, "display_name": None}, evidence), "position": position,
                              "stars": reading(None, evidence, "stars not read"),
                              "items": reading(None, evidence, "items not read")})
        complete = len(units) + len(empty) == 28
        roster = ({"owner_id": reading(owner, evidence), "units": units,
                   "enumeration": "complete" if complete else "partial"} if units or complete else None)
        board = reading(roster, evidence, None if roster is not None else "no confirmed unit")
        return {**scope, "owner": owner, "empty_cells": empty,
                **({"confirmedScoutCamera": True} if portal_overlap else {}),
                **({"opponent_board": board} if view == "scouting" else {"self": {"board": board}})}
