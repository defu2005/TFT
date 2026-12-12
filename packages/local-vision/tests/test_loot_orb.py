from PIL import Image, ImageDraw

from tft_local_vision.loot_orb import BlueLootOrb, LootRegistry, LootTemplate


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


def test_tracking_one_orb_can_distinguish_it_from_others():
    reference = Image.new("RGB", (180, 120))
    ImageDraw.Draw(reference).ellipse((22, 22, 37, 37), fill="cyan")
    detector = BlueLootOrb(reference, (20, 20, 40, 40), (10, 10, 160, 100))
    both = reference.copy()
    ImageDraw.Draw(both).ellipse((92, 52, 107, 67), fill="cyan")
    assert detector.observe(both)[0] == "ambiguous"
    first = detector.find(both, allow_multiple=True)
    assert first["point"] in ([30, 30], [100, 60])
    assert detector.find(both, near=[100, 60])["point"] == [100, 60]
    assert detector.observe(reference, near=[100, 60])[0] == "absent"
    assert detector.observe(reference, near=[30, 30])[0] == "visible"


def test_registry_abstains_on_identical_gold_and_coin_masks():
    frame = Image.new("RGB", (180, 120))
    ImageDraw.Draw(frame).ellipse((22, 22, 37, 37), fill=(240, 190, 25))
    box, area = (20, 20, 40, 40), (10, 10, 160, 100)
    orb = LootTemplate(frame, box, area, kind="gold")
    coin = LootTemplate(frame, box, area, kind="loose_coin")
    detector = LootRegistry([(orb, True), (coin, True)])
    assert detector.observe(frame, allow_multiple=True)[0] == "ambiguous"
    assert detector.observe(frame, near=(30, 30), expected="loose_coin")[0] == "ambiguous"


def test_shadow_class_can_be_observed_but_cannot_supply_a_click_target():
    frame = Image.new("RGB", (180, 120))
    ImageDraw.Draw(frame).ellipse((22, 22, 37, 37), fill="white")
    detector = LootRegistry([(LootTemplate(frame, (20, 20, 40, 40), (10, 10, 160, 100),
                                          kind="white_gray"), False)])
    assert detector.find(frame, allow_multiple=True)["kind"] == "white_gray"
    assert detector.find(frame, allow_multiple=True, actionable_only=True) is None
    assert detector.observe(frame, expected="prismatic") == ("unknown", None)


def test_planning_can_select_another_orb_when_the_first_waypoints_are_exhausted():
    reference = Image.new("RGB", (180, 120))
    ImageDraw.Draw(reference).ellipse((22, 22, 37, 37), fill="cyan")
    registry = LootRegistry([(BlueLootOrb(reference, (20, 20, 40, 40), (10, 10, 160, 100)), True)])
    both = reference.copy()
    ImageDraw.Draw(both).ellipse((92, 52, 107, 67), fill="cyan")
    picked, _ = registry.planning_candidates(both, allow_multiple=True, excluded=(("blue", (30, 30)),))
    assert picked["point"] == [100, 60]
    assert registry.observe(both, near=(30, 30), expected="blue")[0] == "visible"


def test_near_uses_only_local_pixels_and_preserves_grid_at_odd_edges(monkeypatch):
    import tft_local_vision.loot_orb as loot

    for step in (1, 2):
        frame = Image.new("RGB", (640, 360))
        shape = (9, 7, 28, 24)
        ImageDraw.Draw(frame).ellipse((10, 8, 26, 22), fill="cyan")
        area = (9, 7, 628, 344)
        detector = LootTemplate(frame, shape, area, kind="blue", sample_step=step)
        patch = frame.crop(shape)
        frame.paste(patch, (609, 327))
        centers = [(9 + detector.width//2*step, 7 + detector.height//2*step),
                   (609 + detector.width//2*step, 327 + detector.height//2*step)]
        real = loot.loot_pixels
        sizes = []
        with monkeypatch.context() as context:
            def measured(crop, *args):
                sizes.append(crop.size)
                return real(crop, *args)
            context.setattr(loot, "loot_pixels", measured)
            for center in centers:
                state, candidate = detector.observe(frame, near=center)
                assert state == "visible" and candidate["point"] == list(center)
                assert candidate["score"] == 1.0
                assert detector.observe(frame, near=center, excluded=[center]) == ("absent", None)
            assert detector.observe(frame, near=(310, 150)) == ("absent", None)
            assert detector.observe(frame, near=(-100, 70)) == ("absent", None)
        assert sizes and all(w <= 34 and h <= 31 for w, h in sizes)


def test_near_keeps_other_classes_in_conflict_check():
    frame = Image.new("RGB", (320, 180))
    ImageDraw.Draw(frame).rectangle((66, 63, 79, 81), fill=(230, 170, 70))
    shapes = [LootTemplate(frame, (63, 61, 83, 84), (13, 15, 300, 160), kind=k, sample_step=2)
              for k in ("gold", "loose_coin")]
    registry = LootRegistry([(shapes[0], True), (shapes[1], False)])
    assert registry.observe(frame, near=(73, 71), expected="gold", actionable_only=True) == ("ambiguous", None)
