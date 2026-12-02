"""Patch 19.1 HUD fields beyond the shared shop, gold, and level reader."""

import re
from statistics import correlation

from PIL import Image, ImageOps

from hud_ocr import HudReader, darkest_channel, text_row


FIELD_NAMES = ("hp", "stage_round", "xp", "reroll_price")
SIGNATURE_SIZE = (8, 8)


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


class Set19HudReader(HudReader):
    def __init__(self, profile):
        super().__init__(profile, set_number=19)
        self.empty_boxes = []
        self.empty_signature = b""
        self.bench_box = None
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
            bench = self.profile.get("bench_empty")
            if bench is not None:
                slot = bench.get("slot") if isinstance(bench, dict) else None
                if type(slot) is not int or not 1 <= slot <= 9 or not self.valid_box(bench.get("box")):
                    raise ValueError("bench_empty requires a slot from 1 to 9, normalized box and hex signature")
                self.bench_slot = slot
                self.bench_box = bench["box"]
                self.bench_signature = decode_signature(bench.get("signature"))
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
                *([self.bench_box] if self.bench_box is not None else [])]

    def read_crops(self, image, boxes):
        shop_end = len(boxes) - (self.bench_box is not None)
        field_end = shop_end - len(self.empty_boxes)
        field_start = field_end - len(FIELD_NAMES)
        hud = super().read_crops(image, boxes[:field_start])
        if not hud["hudDetected"]:
            return hud
        if self.empty_boxes:
            slots = []
            for slot, box in zip(hud["shopSlots"], boxes[field_end:shop_end], strict=True):
                # A lifted card can overlap just an icon's edge, leaving the
                # aggregate match close even though part of the slot is obscured.
                if slot is None and matches_signature(image.crop(box), self.empty_signature,
                                                      max_error=4, min_correlation=0.25, max_tile_error=12):
                    slot = {"kind": "empty"}
                slots.append(slot)
            hud = {**hud, "shopSlots": slots}
        if self.bench_box is not None:
            visibly_empty = matches_signature(image.crop(boxes[-1]), self.bench_signature,
                                               max_error=24, min_correlation=0.97)
            hud = {**hud, "benchFreeSlot": self.bench_slot if visibly_empty else None}
        regions = [image.crop(box) for box in boxes[field_start:field_end]]
        masks = [text_row(channel, threshold=cutoff, height=75)
                 for region in regions
                 for channel, cutoff in ((ImageOps.grayscale(region), 155), (darkest_channel(region), 125))]
        visible = [i for i, mask in enumerate(masks) if mask.getextrema()[0] == 0]
        readings = [("", 0)] * len(masks)
        if visible:
            tiles = [ImageOps.expand(masks[i], border=16, fill=255) for i in visible]
            for i, row in zip(visible, self.recognize(tiles, len(tiles), single_line=True)):
                readings[i] = row
        return {**hud, **parse_fields([readings[i:i + 2] for i in range(0, len(readings), 2)])}
