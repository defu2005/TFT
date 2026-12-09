from tft_local_vision.loot_receipt import PickupReceipt


def hud(gold):
    return {"hudDetected": True, "gold": gold, "level": 4, "xp": {"current": 2, "needed": 10}}


def test_orb_disappearance_can_leave_a_coin_and_gold_is_only_hud_delta():
    receipt = PickupReceipt(4, hud(5), target="loot:gold_orb")
    receipt.update(5, "absent", hud(5), same_round=True, spawned_coin=True)
    result = receipt.update(6, "absent", hud(5), same_round=True, spawned_coin=True)
    assert result["status"] == "coins_pending" and "goldDelta" not in result
    coin = PickupReceipt(7, hud(5), target="loot:loose_coin")
    assert coin.update(8, "absent", hud(6), same_round=True)["status"] == "waiting"
    assert coin.update(8, "absent", hud(6), same_round=True)["status"] == "waiting"
    result = coin.update(9, "absent", hud(6), same_round=True)
    assert result["goldObservedDelta"] == 1 and result["status"] == "gold_source_unverified"
    assert "goldDelta" not in result
    assert coin.update(10, "absent", hud(6), same_round=True)["status"] == "already_settled"
    verified = PickupReceipt(7, hud(5), target="loot:loose_coin")
    assert verified.update(8, "absent", hud(6), same_round=True, gold_source_verified=True)["status"] == "waiting"
    assert verified.update(9, "absent", hud(6), same_round=True, gold_source_verified=True)["goldDelta"] == 1


def test_round_change_and_occlusion_cannot_confirm_gold():
    receipt = PickupReceipt(4, hud(5), target="loot:white_gray_orb")
    receipt.update(5, "absent", hud(10), same_round=False)
    receipt.update(6, "unknown", hud(10), same_round=True)
    assert receipt.update(7, "absent", hud(10), same_round=True)["status"] == "waiting"
    result = receipt.update(8, "absent", hud(10), same_round=True)
    assert result["status"] == "ambiguous_reward" and "goldDelta" not in result


def test_ocr_timeout_preserves_observed_target_disappearance_without_reward_claim():
    receipt = PickupReceipt(32, hud(19), target="loot:white_gray_orb")
    receipt.update(36, "absent", {}, same_round=True)
    receipt.update(37, "absent", hud(19), same_round=True)
    receipt.update(38, "absent", hud(19), same_round=True)
    result = receipt.update(42, "absent", {}, same_round=True, expired=True)
    assert result["status"] == "target_disappeared" and result["goldAfter"] == 19
    assert "goldDelta" not in result


def test_pickup_timeout_distinguishes_still_visible_loot_from_an_uncertain_view():
    receipt = PickupReceipt(4, hud(5), target="loot:blue_orb")
    assert receipt.update(5, "visible", {}, same_round=True)["status"] == "waiting"
    assert receipt.update(6, "visible", {}, same_round=True, expired=True)["status"] == "no_observed_effect"

    obscured = PickupReceipt(4, hud(5), target="loot:blue_orb")
    obscured.update(5, "visible", {}, same_round=True)
    assert obscured.update(6, "unknown", {}, same_round=True, expired=True)["status"] == "waiting"

    changed = PickupReceipt(4, hud(5), target="loot:blue_orb")
    changed.update(5, "visible", {}, same_round=True)
    assert changed.update(6, "visible", {}, same_round=False, expired=True)["status"] == "waiting"


def test_pickup_confirms_a_stable_new_inventory_slot_without_gold_gain():
    receipt = PickupReceipt(4, hud(5), target="loot:blue_orb", inventory=(1, 2))
    assert receipt.update(5, "absent", hud(5), same_round=True, inventory=(1, 2, 3))["status"] == "waiting"
    result = receipt.update(6, "absent", hud(5), same_round=True, inventory=(1, 2, 3))
    assert result["status"] == "matches_proposal" and result["inventorySlotAdded"] == 3
    assert "goldDelta" not in result

    changed_round = PickupReceipt(4, hud(5), target="loot:blue_orb", inventory=(1, 2))
    changed_round.update(5, "absent", hud(5), same_round=False, inventory=(1, 2, 3))
    assert changed_round.update(6, "absent", hud(5), same_round=True,
                                inventory=(1, 2, 3))["status"] == "ambiguous_reward"
