"""Patch 19.1 HUD fields beyond the shared shop, gold, and level reader."""

import re

from PIL import ImageOps

from hud_ocr import HudReader, darkest_channel, text_row


FIELD_NAMES = ("hp", "stage_round", "xp", "reroll_price")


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
        for name in FIELD_NAMES:
            box = self.profile.get(name)
            if not isinstance(box, list) or len(box) != 4 or not (
                0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1
            ):
                self.close()
                raise ValueError(f"Set 19 replay profile requires normalized {name} bounds")

    def hud_boxes(self):
        return [*super().hud_boxes(), *(self.profile[name] for name in FIELD_NAMES)]

    def read_crops(self, image, boxes):
        field_start = len(boxes) - len(FIELD_NAMES)
        hud = super().read_crops(image, boxes[:field_start])
        if not hud["hudDetected"]:
            return hud
        regions = [image.crop(box) for box in boxes[field_start:]]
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
