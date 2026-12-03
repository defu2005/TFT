"""Patch 19.1 HUD fields beyond the shared shop, gold, and level reader."""

import re
from statistics import correlation

from PIL import Image, ImageChops, ImageOps

from hud_ocr import HudReader, darkest_channel, text_row


FIELD_NAMES = ("hp", "stage_round", "xp", "reroll_price")
HP_BRIGHT_INK = [255 if value >= 150 else 0 for value in range(256)]
SIGNATURE_SIZE = (8, 8)
NAMEPLATE_EDGE = re.compile(rb"\x01+(?:\x00{1,4}\x01+)*")


def matches_signature(region, signature, *, max_error, min_correlation, max_tile_error=None):
    if min(region.size) < 2:
        return False
    pixels = ImageOps.grayscale(region).resize(SIGNATURE_SIZE, Image.Resampling.BOX).tobytes()
    errors = [abs(a - b) for a, b in zip(pixels, signature)]
    mean_error = sum(errors) / len(signature)
    # Dark overlays can have the right brightness but lack the icon's shape.
    return (mean_error <= max_error and max(pixels) - min(pixels) >= 6
            and (max_tile_error is None or max(errors) <= max_tile_error)
            and correlation(pixels, signature) >= min_correlation)


def decode_signature(value):
    signature = bytes.fromhex(value) if isinstance(value, str) else b""
    if len(signature) != 64 or max(signature) - min(signature) < 6:
        raise ValueError("HUD signature requires 64 grayscale bytes with visible contrast")
    return signature


def bench_vacancy_regions(config):
    if config is None:
        return []
    candidates = config if isinstance(config, list) else [config]
    regions = []
    slots = set()
    for candidate in candidates:
        slot = candidate.get("slot") if isinstance(candidate, dict) else None
        if (type(slot) is not int or not 1 <= slot <= 9 or slot in slots
                or not Set19HudReader.valid_box(candidate.get("box"))):
            raise ValueError("bench_empty requires distinct slots from 1 to 9, normalized boxes and hex signatures")
        slots.add(slot)
        regions.append((candidate["box"], slot, decode_signature(candidate.get("signature"))))
    return regions


def observed_bench_slot(crop, regions, boxes):
    return next((slot for (_, slot, signature), box in zip(regions, boxes, strict=True)
                 if matches_signature(crop(box), signature, max_error=24, min_correlation=0.97)), None)


def lifted_nameplates(image, search, name_height, slot_width):
    """Yield the horizontal span of each detached shop nameplate outline."""
    region = ImageOps.grayscale(image.crop(search))
    if name_height < 2 or slot_width < 2 or min(region.size) < 2:
        return
    # Normalize the measured name band so the edge tolerance scales with the HUD.
    scale = 35 / name_height
    if scale != 1:
        scaled_size = tuple(max(1, round(length * scale)) for length in region.size)
        region = region.resize(scaled_size, Image.Resampling.BOX)
    width, height = region.size
    if width < 8 or height < 39:
        return
    above = region.crop((0, 0, width, height - 2))
    below = region.crop((0, 2, width, height))
    lower_edges = ImageChops.subtract(above, below).point([int(n >= 24) for n in range(256)]).tobytes()
    horizontal = ImageChops.difference(above, below)
    vertical = ImageChops.difference(region.crop((0, 0, width - 2, height)),
                                    region.crop((2, 0, width, height)))
    nominal_width = slot_width * scale
    # A render seam or tooltip can have a strong horizontal edge. Require the
    # matching upper line and both sides of the card's narrow title rectangle.
    for y in range(36, height - 2):
        row = lower_edges[y * width:(y + 1) * width]
        for edge in NAMEPLATE_EDGE.finditer(row):
            left, right = edge.span()
            if not .88 * nominal_width <= right - left <= 1.03 * nominal_width:
                continue
            if left < 3 or right + 3 > vertical.width:
                continue
            top = horizontal.crop((left + 4, y - 36, right - 4, y - 28))
            if not any(sum(value >= 11 for value in top.crop((0, i, top.width, i + 1)).tobytes())
                       >= .72 * top.width for i in range(top.height)):
                continue
            sides = [vertical.crop((x - 3, y - 27, x + 3, y - 4)) for x in (left, right)]
            if all(sum(max(side.crop((0, i, side.width, i + 1)).tobytes()) >= 13
                       for i in range(side.height)) >= .72 * side.height for side in sides):
                yield (search[0] + left / scale, search[0] + right / scale)


def agreed_text(rows, pattern):
    values = [text.replace(" ", "") for text, score in rows if score >= 65]
    if len(values) == 2 and values[0] == values[1] and re.fullmatch(pattern, values[0]):
        return values[0]
    return None


def parse_fields(rows):
    hp_text = agreed_text(rows[0], r"[0-9]{1,3}")
    hp = int(hp_text) if hp_text is not None else None
    stage_round = agreed_text(rows[1], r"[1-9]-[1-7]")
    stage, round_number = map(int, stage_round.split("-")) if stage_round else (None, None)
    xp = agreed_text(rows[2], r"[0-9]{1,3}/[1-9][0-9]{0,2}")
    current, needed = map(int, xp.split("/")) if xp else (0, 0)
    roll_price = agreed_text(rows[3], r"[02]")
    return {
        "hp": hp if hp is not None and hp <= 100 else None,
        "stage": stage,
        "round": round_number,
        "xp": {"current": current, "needed": needed} if current < needed else None,
        "rerollPrice": int(roll_price) if roll_price is not None else None,
    }


class RankedHp:
    def __init__(self, config, hp_box, valid_box):
        row_count = config.get("row_count")
        anchor_row = config.get("anchor_row")
        step = config.get("row_step")
        if (type(row_count) is not int or not 1 <= row_count <= 8 or
                type(anchor_row) is not int or not 1 <= anchor_row <= row_count or
                type(step) not in (int, float) or not 0 < step < 1):
            raise ValueError("hp_rank_rows requires a valid anchor row, row count and row step")
        portrait = config.get("portrait", {})
        badge = config.get("badge", {})
        self.portrait = decode_signature(portrait.get("signature"))
        self.badge = decode_signature(badge.get("signature"))
        templates = [hp_box, portrait.get("box"), badge.get("box")]
        if not all(map(valid_box, templates)):
            raise ValueError("hp_rank_rows requires valid portrait and badge boxes")
        self.boxes = []
        for row in range(1, row_count + 1):
            offset = (row - anchor_row) * step
            self.boxes.extend([left, top + offset, right, bottom + offset]
                              for left, top, right, bottom in templates)
        if not all(map(valid_box, self.boxes)):
            raise ValueError("hp_rank_rows extends beyond the viewport")

    def locate(self, image, boxes):
        matches = []
        for row, i in enumerate(range(0, len(boxes), 3), start=1):
            hp, portrait, badge = boxes[i:i + 3]
            if (matches_signature(image.crop(portrait), self.portrait, max_error=24, min_correlation=.89)
                    and matches_signature(image.crop(badge), self.badge, max_error=24, min_correlation=.85)):
                matches.append((row, hp))
        if len(matches) == 1:
            row, hp = matches[0]
            return hp, {"rankRow": row, "reason": "confirmed"}
        return None, {"rankRow": None, "reason": "ambiguous_row" if matches else "row_missing"}


class Set19HudReader(HudReader):
    def __init__(self, profile):
        super().__init__(profile, set_number=19)
        self.empty_boxes = []
        self.empty_signature = b""
        self.lift_search_box = None
        try:
            for name in FIELD_NAMES:
                if not self.valid_box(self.profile.get(name)):
                    raise ValueError(f"Set 19 replay profile requires normalized {name} bounds")
            self.shop_text_boxes = self.profile.get("shop_text", self.profile["shop"])
            if not self.valid_shop_boxes(self.shop_text_boxes):
                raise ValueError("shop_text requires five normalized boxes")
            empty = self.profile.get("shop_empty")
            if empty is not None:
                if not isinstance(empty, dict) or not self.valid_shop_boxes(empty.get("boxes")):
                    raise ValueError("shop_empty requires five normalized boxes and a hex signature")
                self.empty_boxes = empty["boxes"]
                self.empty_signature = decode_signature(empty.get("signature"))
                if "lift_search" in empty:
                    self.lift_search_box = empty["lift_search"]
                    if not self.valid_box(self.lift_search_box):
                        raise ValueError("shop_empty lift_search requires normalized bounds")
            self.bench_regions = bench_vacancy_regions(self.profile.get("bench_empty"))
            ranked_hp = self.profile.get("hp_rank_rows")
            self.ranked_hp = RankedHp(ranked_hp, self.profile["hp"], self.valid_box) if ranked_hp is not None else None
        except ValueError:
            self.close()
            raise

    @staticmethod
    def valid_box(box):
        return (isinstance(box, list) and len(box) == 4 and all(isinstance(value, (int, float)) for value in box)
                and 0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1)

    @classmethod
    def valid_shop_boxes(cls, boxes):
        return isinstance(boxes, list) and len(boxes) == 5 and all(map(cls.valid_box, boxes))

    def hud_boxes(self):
        gold, level, *shop_and_prices = super().hud_boxes()
        return [gold, level, *self.shop_text_boxes, *shop_and_prices[5:],
                *(self.profile[name] for name in FIELD_NAMES), *self.empty_boxes,
                *([self.lift_search_box] if self.lift_search_box is not None else []),
                *(box for box, _, _ in self.bench_regions),
                *(self.ranked_hp.boxes if self.ranked_hp else [])]

    def read_crops(self, image, boxes):
        rank_start = len(boxes) - (len(self.ranked_hp.boxes) if self.ranked_hp else 0)
        bench_start = rank_start - len(self.bench_regions)
        shop_end = bench_start - (self.lift_search_box is not None)
        field_end = shop_end - len(self.empty_boxes)
        field_start = field_end - len(FIELD_NAMES)
        hud = super().read_crops(image, boxes[:field_start])
        if not hud["hudDetected"]:
            if self.ranked_hp:
                return {**hud, "hp": None, "hpObservation": {"rankRow": None, "reason": "hud_unobserved"}}
            return hud
        if self.empty_boxes:
            slots = list(hud["shopSlots"])
            empty = set()
            for i, (slot, box) in enumerate(zip(slots, boxes[field_end:shop_end], strict=True)):
                # A lifted card can overlap just an icon's edge, leaving the
                # aggregate match close even though part of the slot is obscured.
                if slot is None and matches_signature(image.crop(box), self.empty_signature,
                                                      max_error=4, min_correlation=0.25, max_tile_error=12):
                    empty.add(i)
            if empty and self.lift_search_box is not None:
                names = boxes[2:7]
                starts = [box[0] for box in names]
                slot_width = min(b - a for a, b in zip(starts, starts[1:]))
                name_height = names[0][3] - names[0][1]
                shop_options = hud.get("shopOptions", {})
                for left, right in lifted_nameplates(image, boxes[shop_end], name_height, slot_width):
                    # Attribute the nameplate only if it intersects a unique
                    # source slot without a visible champion or shop option.
                    origins = [i for i, x in enumerate(starts) if slots[i] is None
                               and i + 1 not in shop_options
                               and min(right, x + slot_width) - max(left, x) >= slot_width * .20]
                    if len(origins) == 1:
                        empty.discard(origins[0])
            for i in empty:
                slots[i] = {"kind": "empty"}
            hud = {**hud, "shopSlots": slots}
        if self.bench_regions:
            vacancy = observed_bench_slot(image.crop, self.bench_regions, boxes[bench_start:rank_start])
            hud = {**hud, "benchFreeSlot": vacancy}
        hp_box, *field_boxes = boxes[field_start:field_end]
        if self.ranked_hp:
            hp_box, hp_observation = self.ranked_hp.locate(image, boxes[rank_start:])
        hp_region = image.crop(hp_box) if hp_box is not None else Image.new("RGB", (2, 2))
        if self.ranked_hp and hp_box is not None:
            # TFT centers the complete HP value in the badge. A surviving digit at
            # an edge is insufficient, even if both OCR masks read it.
            bright = darkest_channel(hp_region).point(HP_BRIGHT_INK)
            ink = bright.getbbox()
            if ink and abs((ink[0] + ink[2]) / 2 - hp_region.width / 2) > .13 * hp_region.width:
                hp_region = Image.new("RGB", (2, 2))
                hp_observation["reason"] = "digits_off_center"
        regions = [hp_region, *(image.crop(box) for box in field_boxes)]
        masks = [text_row(channel, threshold=cutoff, height=75)
                 for region in regions
                 for channel, cutoff in ((ImageOps.grayscale(region), 155), (darkest_channel(region), 125))]
        visible = [i for i, mask in enumerate(masks) if mask.getextrema()[0] == 0]
        readings = [("", 0)] * len(masks)
        if visible:
            tiles = [ImageOps.expand(masks[i], border=16, fill=255) for i in visible]
            for i, row in zip(visible, self.recognize(tiles, len(tiles), single_line=True)):
                readings[i] = row
        fields = parse_fields([readings[i:i + 2] for i in range(0, len(readings), 2)])
        if self.ranked_hp:
            if hp_observation["reason"] == "confirmed" and fields["hp"] is None:
                hp_observation["reason"] = "digits_unobserved"
            fields["hpObservation"] = hp_observation
        return {**hud, **fields}
