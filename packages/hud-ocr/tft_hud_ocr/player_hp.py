"""Read the expanded player's HP badge in the English 16:9 Set 19 HUD."""
import re

from PIL import Image, ImageOps

HEALTH_TEXT = re.compile(r"[1-9][0-9]?|100")


def player_hp_box(image):
    if image.width * 9 != image.height * 16:
        return None
    # Normalize the right HUD strip. The expanded badge has a large chevron
    # and dark padding above and below its digits.
    strip = image.crop((round(image.width*1176/1280), 0, image.width, image.height))
    strip = strip.resize((104, 720), Image.Resampling.BILINEAR).convert("RGB")
    px = strip.load()

    # A bit denotes a possible chevron pixel at x. Dilate each row by one
    # pixel on either side, just like the three-pixel edge probe.
    rows = [0] * 582
    for y in range(53, 582):
        mask = 0
        for x in range(3, 23):
            r, g, b = px[x, y]
            if r > g > b and r > 85 and r-b > 48:
                mask |= 1 << x
        rows[y] = mask | (mask >> 1) | (mask << 1)

    candidates = []
    offsets = ((0,0),(3,-4),(6,-8),(10,-12),(3,4),(6,8),(10,12))
    eligible = sum(1 << x for x in range(4, 12))
    for y in range(65, 570):
        perfect = eligible
        one_missing = 0
        for dx, dy in offsets:
            hit = rows[y+dy] >> dx
            one_missing = (one_missing & hit) | (perfect & ~hit)
            perfect &= hit
            if not (perfect | one_missing):
                break
        if not (perfect | one_missing):
            continue
        best = 0
        best_x = None
        for x in range(4, 12):
            bit = 1 << x
            if not (perfect | one_missing) & bit:
                continue
            edge = 7 if perfect & bit else 6
            dark = sum(max(px[x+dx, y+dy]) < 90 for dx in (16,22,28,34) for dy in (-8,8))
            if dark >= 7 and edge+dark > best:
                best, best_x = edge+dark, x
        if best_x is not None:
            candidates.append((y,best,best_x))
    if not candidates or candidates[-1][0]-candidates[0][0] > 7:
        return None
    top_score = max(row[1] for row in candidates)
    peaks = [row for row in candidates if row[1] == top_score]
    y, _, x = peaks[len(peaks)//2]
    bounds = (1176+x+5, y-8, 1176+x+35, y+7)
    return tuple(round(n*image.width/1280) for n in bounds)


def read_player_hp(image, reader):
    box = player_hp_box(image)
    if box is None:
        return None
    tile = ImageOps.grayscale(image.crop(box))
    binary = tile.point(lambda value: 0 if value > 155 else 255)
    text, confidence = reader.read_line(binary.resize((tile.width*4, tile.height*4)), digits=True)
    text = text.strip()
    threshold = max(80, reader.min_confidence)
    if confidence >= threshold and HEALTH_TEXT.fullmatch(text):
        return int(text)

    # The double-digit glyphs can look like separate words in the binary tile.
    # Restrict the retry to the middle of the badge to remove the chevron and portrait.
    width, height = tile.size
    inset_x, inset_y = round(width * 8/45), round(height * 3/22)
    middle = ImageOps.invert(tile.crop((inset_x, inset_y, width-inset_x, height-inset_y-1)))
    retry, score = reader.read_line(middle.resize((middle.width*5, middle.height*5), Image.Resampling.NEAREST),
                                    digits=True, single_word=True)
    retry = retry.strip()
    if (score >= threshold and HEALTH_TEXT.fullmatch(retry) and
            (confidence <= 0 or not HEALTH_TEXT.fullmatch(text) or retry == text)):
        return int(retry)
    return None
