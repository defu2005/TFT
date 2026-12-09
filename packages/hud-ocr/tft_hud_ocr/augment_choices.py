"""Read visible English Set 19 augment options from the 16:9 choice panel."""
import re

from PIL import Image, ImageOps


HEADER = (552, 115, 724, 153)
STAGE = (509, 0, 546, 22)
TITLES = ((266, 350, 442, 378), (552, 350, 728, 378), (839, 350, 1014, 378))
CENTERS = ((353, 410), (640, 410), (927, 410))


def crop(frame, box):
    return frame.crop(tuple(round(value * frame.width / 1280) for value in box))


def shows_augment_layout(frame):
    if frame.width * 9 != frame.height * 16:
        return False
    # Thin white title strokes are expected in four fixed caption bands.
    for box in (HEADER, *TITLES):
        region = ImageOps.grayscale(crop(frame, box))
        if not region.width or not region.height:
            return False
        hist = region.histogram()
        bright = sum(hist[220:]) / (region.width * region.height)
        if not .012 <= bright <= .22:
            return False
    return True


def read_caption(frame, box, reader):
    line = ImageOps.grayscale(crop(frame, box))
    line = ImageOps.invert(line.resize((line.width * 3, line.height * 3), Image.Resampling.BICUBIC))
    text, confidence = reader.read_line(line)
    return " ".join(text.split()) if confidence >= max(72, reader.min_confidence) else None


def read_augment_stage(frame, reader):
    area = ImageOps.grayscale(crop(frame, STAGE))
    readings = []
    for patch in (area, ImageOps.autocontrast(area)):
        enlarged = patch.resize((patch.width * 6, patch.height * 6))
        tile = ImageOps.expand(ImageOps.invert(enlarged), border=12, fill=255)
        text, confidence = reader.read_line(tile)
        stage = text.strip()
        if confidence < max(80, reader.min_confidence) or not re.fullmatch(r"[1-9]-[1-9]", stage):
            return None
        readings.append(stage)
    return readings[0] if readings[0] == readings[1] else None


def read_augment_choices(frame, reader):
    """Return visible slot titles and coordinates without inferring an identity."""
    if not shows_augment_layout(frame):
        return None

    heading = read_caption(frame, HEADER, reader)
    if heading is None or not re.fullmatch(r"choose\s+one", heading.lower()):
        return None
    scale = frame.width / 1280
    return [{"slot": index, "title": read_caption(frame, box, reader), "point": [round(v * scale) for v in point]}
            for index, (box, point) in enumerate(zip(TITLES, CENTERS), start=1)]
