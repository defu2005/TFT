"""Read XP and the displayed reroll cost from the English 16:9 Set 19 shop."""
import re

from statistics import median

from PIL import Image, ImageOps

from .set19_postprocess import is_empty_crop


def read_shop_controls(image, reader):
    width, height = image.size
    unknown = {"xp": None, "rerollPrice": None, "xpPrice": None}
    if width * 9 != height * 16:
        return unknown

    def read(box, digits=False, *, retry=False):
        scaled = tuple(round(n * width / 1280) for n in box)
        tile = ImageOps.grayscale(image.crop(scaled))
        if min(tile.size) < 2:
            return ""
        scale = 6 if retry else 4
        if retry:
            tile = ImageOps.autocontrast(tile)
        tile = ImageOps.invert(tile.resize((tile.width * scale, tile.height * scale), Image.Resampling.BICUBIC))
        if retry:
            tile = ImageOps.expand(tile, border=12, fill=255)
        text, confidence = reader.read_line(tile, digits=digits)
        return text.strip() if confidence >= max(80, reader.min_confidence) else ""

    xp_box = (309, 588, 344, 606)
    xp_pattern = r"(\d{1,3})\s*/\s*(\d{1,3})"
    xp = re.fullmatch(xp_pattern, read(xp_box))
    if xp is None:
        xp = re.fullmatch(xp_pattern, read(xp_box, retry=True))
    if xp:
        current, needed = map(int, xp.groups())
        if current < needed:
            unknown["xp"] = {"current": current, "needed": needed}
    for key, box in (("rerollPrice", (250, 691, 270, 711)), ("xpPrice", (249, 640, 269, 659))):
        cost = read(box, digits=True)
        if re.fullmatch(r"[0-9]", cost):
            unknown[key] = int(cost)
    return unknown

def mark_empty_offers(image, slots):
    """Require a dark card plus the inset rim and embossed center of an empty slot."""
    if len(slots) != 5 or image.width * 9 != image.height * 16:
        return slots
    found = list(slots)
    for index, card in enumerate(slots):
        if card is not None:
            continue
        offset = round((index-2) * 134.7)
        box = tuple(round(n * image.width / 1280) for n in (638+offset, 622, 758+offset, 713))
        tile = image.crop(box).convert("L").resize((120, 91), Image.Resampling.BILINEAR)
        if not is_empty_crop(tile, max_range=40):
            continue
        def middle(bounds):
            return median(tile.crop(bounds).tobytes())
        rim = max(middle((22,y,100,y+1)) for y in range(11,17))
        outside = middle((22,3,100,9))
        center = middle((51,31,69,61))
        side = middle((20,31,35,61))
        if rim >= outside+9 and center >= side+2 and side >= outside+3:
            found[index] = {"kind": "empty"}
    return found
