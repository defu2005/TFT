from PIL import Image, ImageDraw

from tft_hud_ocr.shop_controls import mark_empty_offers


def test_empty_offer_requires_frame_detail_and_preserves_known_cards():
    frame = Image.new("RGB", (1280, 720))
    slots = [None] * 5
    assert mark_empty_offers(frame, slots) == slots
    draw = ImageDraw.Draw(frame)
    draw.rectangle((651, 635, 748, 700), fill="#0a0a0a", outline="#171717", width=2)
    draw.ellipse((688, 649, 713, 685), fill="#121212")
    assert mark_empty_offers(frame, slots) == [None, None, {"kind": "empty"}, None, None]
    slots[2] = {"id": "senna", "price": 3}
    assert mark_empty_offers(frame, slots) == slots
    draw.text((684, 660), "Menu", fill="white")
    assert mark_empty_offers(frame, [None]*5) == [None]*5
