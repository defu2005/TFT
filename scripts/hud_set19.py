"""Patch 19.1 HUD fields beyond the shared shop, gold, and level reader."""

import re
from statistics import correlation

from PIL import Image, ImageOps

from hud_ocr import HudReader, darkest_channel, text_row


FIELD_NAMES = ("hp", "stage_round", "xp", "reroll_price")
EMPTY_TILE_SIZE = (8, 8)
EMPTY_MAX_MEAN_ERROR = 4
EMPTY_MIN_CORRELATION = 0.25


def matches_empty_icon(region, signature):
    if min(region.size) < 2:
        return False
    pixels = ImageOps.grayscale(region).resize(EMPTY_TILE_SIZE, Image.Resampling.BOX).tobytes()
    mean_error = sum(abs(a - b) for a, b in zip(pixels, signature)) / len(signature)
    # Dark overlays can have the right brightness but lack the icon's shape.
    return (mean_error <= EMPTY_MAX_MEAN_ERROR and max(pixels) - min(pixels) >= 6
            and correlation(pixels, signature) >= EMPTY_MIN_CORRELATION)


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
        try:
            for name in FIELD_NAMES:
                if not self.valid_box(self.profile.get(name)):
                    raise ValueError(f"Set 19 replay profile requires normalized {name} bounds")
            self.shop_text_boxes = self.profile.get("shop_text", self.profile["shop"])
            if not self.valid_shop_boxes(self.shop_text_boxes):
                raise ValueError("shop_text requires five normalized boxes")
            empty = self.profile.get("shop_empty")
            if empty is not None:
                if (not isinstance(empty, dict) or not self.valid_shop_boxes(empty.get("boxes"))
                        or not isinstance(empty.get("signature"), str)):
                    raise ValueError("shop_empty requires five normalized boxes and a hex signature")
                signature = bytes.fromhex(empty["signature"])
                if len(signature) != 64 or max(signature) - min(signature) < 6:
                    raise ValueError("shop_empty signature requires 64 grayscale bytes with visible contrast")
                self.empty_boxes = empty["boxes"]
                self.empty_signature = signature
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
                *(self.profile[name] for name in FIELD_NAMES), *self.empty_boxes]

    def read_crops(self, image, boxes):
        field_end = len(boxes) - len(self.empty_boxes)
        field_start = field_end - len(FIELD_NAMES)
        hud = super().read_crops(image, boxes[:field_start])
        if not hud["hudDetected"]:
            return hud
        if self.empty_boxes:
            hud = {**hud, "shopSlots": [
                {"kind": "empty"} if slot is None and matches_empty_icon(image.crop(box), self.empty_signature) else slot
                for slot, box in zip(hud["shopSlots"], boxes[field_end:], strict=True)
            ]}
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
