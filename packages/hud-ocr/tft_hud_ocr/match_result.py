"""Read the English TFT elimination or win panel from a captured 16:9 frame."""
from PIL import Image, ImageOps


TITLE = (585, 180, 695, 201)
PLACEMENT = (537, 203, 744, 236)
PLACEMENT_DIGIT = (546, 203, 566, 236)
PLACEMENT_WORD = (626, 203, 742, 236)
SCOREBOARD_MODE = (70, 6, 140, 28)
SCOREBOARD_RANK = (168, 5, 268, 28)
PLAY_AGAIN = (1078, 645, 1200, 674)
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
    return sum(rank.histogram()[215:]) >= .045 * rank.width * rank.height or shows_scoreboard(frame)


def shows_scoreboard(frame):
    play = ImageOps.grayscale(crop(frame, PLAY_AGAIN))
    return bool(play.width and play.height and sum(play.histogram()[215:]) >= .045 * play.width * play.height)


def read_match_result(frame, reader):
    if not shows_match_result(frame):
        return None

    def text(box, *, rank=False, digits=False):
        line = ImageOps.grayscale(crop(frame, box))
        line = line.point([0]*116+[255]*140) if rank else ImageOps.autocontrast(line)
        line = line.resize((line.width * 4, line.height * 4), Image.Resampling.BICUBIC)
        tile = ImageOps.expand(ImageOps.invert(line), border=12, fill=255)
        if digits:
            value, confidence = reader.read_line(tile, digits=True, single_word=True)
        else:
            value, confidence = reader.read_line(tile)
        return " ".join(value.casefold().split()) if confidence >= max(78, reader.min_confidence) else ""

    if shows_scoreboard(frame) and text(PLAY_AGAIN) == "play again" and text(SCOREBOARD_MODE) == "normal":
        if placement := LABELS.get(text(SCOREBOARD_RANK)):
            return {"placement": placement}
    if text(TITLE) != "you finished":
        return None
    ordinal = text(PLACEMENT, rank=True)
    placement = LABELS.get(ordinal)
    # Serif digits can be read as letters in an otherwise valid ordinal.
    if placement is None and ordinal[:1].isalpha() and ordinal[1:] in ("st place", "nd place", "rd place", "th place"):
        digit = text(PLACEMENT_DIGIT, rank=True, digits=True)
        placement = LABELS.get(digit + ordinal[1:])
    elif not ordinal and text(PLACEMENT_WORD, rank=True) == "place":
        # A low-confidence ordinal can spoil the whole line even when its
        # placement digit and the following word are both legible in isolation.
        digit = text(PLACEMENT_DIGIT, rank=True, digits=True)
        placement = int(digit) if len(digit) == 1 and digit in "12345678" else None
    return {"placement": placement}
