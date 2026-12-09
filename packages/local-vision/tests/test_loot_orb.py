from PIL import Image, ImageDraw

from tft_local_vision.loot_orb import BlueLootOrb


def test_loot_detection_tracks_one_candidate_and_rejects_ambiguous_or_missing_evidence():
    reference = Image.new("RGB", (160, 120), "black")
    draw = ImageDraw.Draw(reference)
    draw.ellipse((10, 10, 30, 30), outline="cyan", width=2)
    draw.line((14, 20, 25, 26), fill="cyan", width=2)
    template = reference.crop((8, 8, 32, 32))
    detector = BlueLootOrb(reference, (8, 8, 32, 32), (5, 5, 150, 110))
    current = Image.new("RGB", reference.size, "black")
    assert detector.find(current) is None
    current.paste(template, (60, 50))
    assert detector.find(current) == {"target": "loot:blue_orb", "point": [72, 62], "score": 1.0}
    current.paste(template, (100, 50))
    assert detector.find(current) is None
    assert detector.find(current.resize((80, 60))) is None
