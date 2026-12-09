"""Evidence for one visible loot attempt, independent of capture and mouse dispatch."""

import numpy as np


def inventory_slots(image):
    """Read slot occupancy on the Robin HUD, leaving mixed or overlaid slots unknown."""
    if image.size != (1920, 1080):
        return None
    slots = []
    for slot, y in enumerate(range(283, 770, 54), start=1):
        rgb = np.asarray(image.crop((17, y-13, 47, y+13)).convert("RGB"), dtype=np.int16)
        bright = (rgb.max(axis=2) > 75).mean()
        colored = (rgb.max(axis=2)-rgb.min(axis=2) > 40).mean()
        if bright > .18 and colored > .12:
            slots.append(slot)
        elif bright > .04:
            return None
    return tuple(slots)


class PickupReceipt:
    def __init__(self, frame, hud, *, target, inventory=None):
        if (not target or hud.get("hudDetected") is not True or type(hud.get("gold")) is not int
                or type(hud.get("level")) is not int or not isinstance(hud.get("xp"), dict)):
            raise ValueError("Loot receipt needs a visible economy baseline")
        self.frame = frame
        self.target = target
        self.inventory = inventory
        self.gold = hud["gold"]
        self.economy = (hud["level"], hud["xp"])
        self.previous = None
        self.last_frame = frame
        self.ambiguous = False
        self.absent_frames = 0
        self.visible_frames = 0
        self.last_visible_gold = None
        self.settled = False

    def update(self, frame, state, hud, *, same_round, spawned_coin=False, expired=False, gold_source_verified=False,
               inventory=None):
        result = {"status": "waiting", "plannedAt": self.frame, "target": self.target,
                  "targetState": state, "goldBefore": self.gold}
        if self.settled:
            result["status"] = "already_settled"
            return result
        if frame <= self.last_frame:
            return result
        self.last_frame = frame
        if same_round is not True:
            self.ambiguous = True
        self.absent_frames = self.absent_frames + 1 if state == "absent" else 0
        self.visible_frames = self.visible_frames + 1 if state == "visible" else 0
        gold = hud.get("gold")
        economy = (hud.get("level"), hud.get("xp"))
        valid = state == "absent" and hud.get("hudDetected") is True and type(gold) is int
        previous = self.previous
        self.previous = (gold, economy, spawned_coin, gold_source_verified, inventory) if valid else None
        if valid:
            self.last_visible_gold = gold
            if economy != self.economy:
                self.ambiguous = True
        if valid and self.previous == previous:
            result["goldAfter"] = gold
            if self.ambiguous or gold < self.gold:
                result["status"] = "ambiguous_reward"
            else:
                if gold > self.gold:
                    result["goldObservedDelta"] = gold - self.gold
                    if gold_source_verified:
                        result["goldDelta"] = gold - self.gold
                if spawned_coin:
                    result["status"] = "coins_pending"
                elif gold > self.gold:
                    result["status"] = "matches_proposal" if gold_source_verified else "gold_source_unverified"
                elif self.target != "loot:loose_coin" and self.inventory is not None and inventory is not None:
                    old, current = set(self.inventory), set(inventory)
                    added = current-old
                    if old <= current and len(added) == 1:
                        result.update(status="matches_proposal", inventorySlotAdded=added.pop())
                elif expired:
                    result["status"] = "target_disappeared"
        if expired and result["status"] == "waiting" and self.absent_frames >= 2:
            result["status"] = "target_disappeared"
            if self.last_visible_gold is not None:
                result["goldAfter"] = self.last_visible_gold
        if expired and result["status"] == "waiting" and self.visible_frames >= 2 and not self.ambiguous:
            result.update(status="no_observed_effect", reason="target_still_visible",
                          corroboratingSamples=self.visible_frames)
        self.settled = result["status"] != "waiting"
        return result
