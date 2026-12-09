"""Read XP and the displayed reroll cost from the English 16:9 Set 19 shop."""
import re

from PIL import ImageOps


def read_shop_controls(image, reader):
    width, height = image.size
    unknown = {"xp": None, "rerollPrice": None}
    if width * 9 != height * 16:
        return unknown

    def read(box, digits=False):
        scaled = tuple(round(n * width / 1280) for n in box)
        tile = ImageOps.grayscale(image.crop(scaled))
        if min(tile.size) < 2:
            return ""
        tile = ImageOps.invert(tile.resize((tile.width * 4, tile.height * 4)))
        text, confidence = reader.read_line(tile, digits=digits)
        return text.strip() if confidence >= max(80, reader.min_confidence) else ""

    xp = re.fullmatch(r"(\d{1,3})\s*/\s*(\d{1,3})", read((309, 588, 344, 606)))
    if xp:
        current, needed = map(int, xp.groups())
        if current < needed:
            unknown["xp"] = {"current": current, "needed": needed}
    cost = read((250, 691, 270, 711), digits=True)
    if re.fullmatch(r"[0-9]", cost):
        unknown["rerollPrice"] = int(cost)
    return unknown
