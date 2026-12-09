from types import SimpleNamespace

from PIL import Image, ImageDraw
from tft_hud_ocr.augment_choices import HEADER, TITLES, read_augment_choices, shows_augment_layout


def test_choice_reader_requires_header_and_preserves_unknown_slots():
    frame = Image.new("RGB", (1280, 720), "black")
    assert not shows_augment_layout(frame)
    draw = ImageDraw.Draw(frame)
    for left, top, _, _ in (HEADER, *TITLES):
        draw.rectangle((left + 10, top + 9, left + 60, top + 14), fill="white")
    assert shows_augment_layout(frame)
    messages = iter([("Choose One", 98), ("Label A", 99), ("garbled", 21), ("Label C", 95)])
    reader = SimpleNamespace(read_line=lambda _: next(messages), min_confidence=80)
    assert read_augment_choices(frame, reader) == [
        {"slot": 1, "title": "Label A", "point": [353, 410]},
        {"slot": 2, "title": None, "point": [640, 410]},
        {"slot": 3, "title": "Label C", "point": [927, 410]},
    ]
    reader.read_line = lambda _: ("Wrong screen", 99)
    assert read_augment_choices(frame, reader) is None


def test_stage_reader_requires_two_agreeing_reads():
    from tft_hud_ocr.augment_choices import read_augment_stage

    frame = Image.new("RGB", (1280, 720))
    reader = SimpleNamespace(min_confidence=80)
    messages = iter([("4-2", 95), ("4-2", 91)])
    reader.read_line = lambda _: next(messages)
    assert read_augment_stage(frame, reader) == "4-2"
    messages = iter([("4-2", 95), ("4-3", 91)])
    assert read_augment_stage(frame, reader) is None
