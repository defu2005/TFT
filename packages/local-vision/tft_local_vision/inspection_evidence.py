"""Locate a candidate unit when a newly visible panel coincides with a hover outline."""
import numpy as np

from .inspection_layout import refreshed_target, robin_inspection_layout


def outline_fraction(image, point):
    # Scale the crop with the height of the character under its health bar.
    radius = round(image.height * .03)
    x, y = point
    rgb = np.asarray(image.crop((x-radius, y-radius, x+radius, y+radius)).convert("RGB"), dtype=np.int16)
    r, g, b = rgb.transpose(2, 0, 1)
    cyan = (g > 130) & (g-r > 65) & (b-r > 70) & (b > 155) & (abs(b-g) < 70)
    return float(cyan.mean())


def inspection_candidate(before, onset, prior_panel, onset_panel, next_panel):
    """Caller supplies consecutive same-view samples around a panel opening, in order.

    A matching panel plus a localized outline is visual evidence only. No slot
    identity is committed to the policy roster by this observation.
    """
    if prior_panel is not None or not onset_panel or not next_panel:
        return None
    identity = (onset_panel.get("id"), onset_panel.get("stars"))
    if not identity[0] or identity != (next_panel.get("id"), next_panel.get("stars")):
        return None
    previous, current = map(robin_inspection_layout, (before, onset))
    candidates = []
    for key, point in previous["targets"].items():
        fresh = refreshed_target(previous, current, key)
        if fresh is None:
            continue
        position = current["targets"][fresh]
        gain = outline_fraction(onset, position) - outline_fraction(before, point)
        if gain >= .035:
            candidates.append(dict(target=fresh, position=position, outlineGain=round(gain, 4)))
    if len(candidates) == 1:
        return dict(status="visual_candidate", id=identity[0], stars=identity[1], **candidates[0])
    return None
