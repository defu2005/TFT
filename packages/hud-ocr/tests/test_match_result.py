from types import SimpleNamespace

from PIL import Image, ImageDraw

from tft_hud_ocr.match_result import PLACEMENT, read_match_result


def test_match_result_requires_the_heading_and_a_valid_ordinal():
    frame = Image.new("RGB", (1280, 720))
    draw = ImageDraw.Draw(frame)
    left, top, right, bottom = PLACEMENT
    draw.rectangle((left, top + 1, right, bottom - 1), fill="white")
    reader = SimpleNamespace(min_confidence=80, read_line=lambda _: ("Wrong screen", 99))
    assert read_match_result(frame, reader) is None
    readings = iter([("YOU FINISHED", 96), ("9TH PLACE", 95)])
    reader.read_line = lambda _: next(readings)
    assert read_match_result(frame, reader) == {"placement": None}
    readings = iter([("YOU FINISHED", 96), ("7TH PLACE", 95)])
    assert read_match_result(frame, reader) == {"placement": 7}
    for digit, expected in (("5", 5), ("1", None), ("9", None)):
        readings = iter([("YOU FINISHED", 96), ("STH PLACE", 95), (digit, 95)])
        reader.read_line = lambda *args, **kwargs: next(readings)
        assert read_match_result(frame, reader) == {"placement": expected}
    readings = iter([("YOU FINISHED", 96), ("35RD PLACE", 40), ("PLACE", 95), ("3", 96)])
    assert read_match_result(frame, reader) == {"placement": 3}
