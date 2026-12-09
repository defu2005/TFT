from PIL import Image

from tft_hud_ocr import player_hp


class BadgeReader:
    min_confidence = 80

    def __init__(self, primary, retry):
        self.primary = primary
        self.retry = retry
        self.calls = []

    def read_line(self, tile, digits=False, *, single_word=False):
        assert digits
        self.calls.append(single_word)
        return self.retry if single_word else self.primary


def test_compact_health_badge_retries_as_a_single_word(monkeypatch):
    monkeypatch.setattr(player_hp, "player_hp_box", lambda _: (0, 0, 45, 22))
    image = Image.new("RGB", (45, 22), "#151515")
    reader = BadgeReader(("7", 0), ("77", 85))

    assert player_hp.read_player_hp(image, reader) == 77
    assert reader.calls == [False, True]


def test_expanded_health_keeps_a_confident_primary_and_rejects_an_unsafe_retry(monkeypatch):
    monkeypatch.setattr(player_hp, "player_hp_box", lambda _: (0, 0, 45, 22))
    image = Image.new("RGB", (45, 22), "#151515")
    primary = BadgeReader(("100", 93), ("7", 96))
    assert player_hp.read_player_hp(image, primary) == 100
    assert primary.calls == [False]

    for retry in (("77", 79), ("101", 95), ("0", 95), ("71", 95)):
        reader = BadgeReader(("77", 67), retry)
        assert player_hp.read_player_hp(image, reader) is None
