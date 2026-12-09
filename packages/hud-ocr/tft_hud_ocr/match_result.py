"""Read the English TFT elimination or win panel from a captured 16:9 frame."""
from PIL import Image, ImageOps


TITLE = (585, 180, 695, 201)
PLACEMENT = (537, 203, 744, 236)
LABELS = {f"{i}{suffix} place": i for i, suffix in enumerate(
    ("st", "nd", "rd", "th", "th", "th", "th", "th"), start=1)}


def crop(frame, box):
    return frame.crop(tuple(round(value * frame.width / 1280) for value in box))


def shows_match_result(frame):
    if frame.width * 9 != frame.height * 16:
        return False
    # The rank has tall light text. Normal board, combat and augment banners
    # mostly occupy different screen rows.
    rank = ImageOps.grayscale(crop(frame, PLACEMENT))
    if not rank.width or not rank.height:
        return False
    return sum(rank.histogram()[215:]) >= .045 * rank.width * rank.height


def read_match_result(frame, reader):
    if not shows_match_result(frame):
        return None

    def text(box, *, rank=False):
        line = ImageOps.grayscale(crop(frame, box))
        line = line.point([0]*116+[255]*140) if rank else ImageOps.autocontrast(line)
        line = line.resize((line.width * 4, line.height * 4), Image.Resampling.BICUBIC)
        tile = ImageOps.expand(ImageOps.invert(line), border=12, fill=255)
        value, confidence = reader.read_line(tile)
        return " ".join(value.casefold().split()) if confidence >= max(78, reader.min_confidence) else ""

    if text(TITLE) != "you finished":
        return None
    return {"placement": LABELS.get(text(PLACEMENT, rank=True))}
