"""Locate a calibrated blue loot orb in visible Set 19 board screenshots."""
import numpy as np


def cyan_pixels(image):
    red, green, blue = np.asarray(image.convert("RGB"), dtype=np.int16).transpose(2, 0, 1)
    return (green > 145) & (blue > 185) & (green - red > 55) & (blue - red > 65)


class BlueLootOrb:
    """Match a cyan silhouette from an operator-labeled loot screenshot."""

    def __init__(self, reference, orb_box, search_box, min_score=.60):
        self.size = reference.size
        self.search_box = search_box
        self.min_score = min_score
        for box in (orb_box, search_box):
            left, top, right, bottom = box
            if not (0 <= left < right <= reference.width and 0 <= top < bottom <= reference.height):
                raise ValueError("Loot calibration crop is outside the screenshot")
        self.template = cyan_pixels(reference.crop(orb_box))
        self.template_area = int(self.template.sum())
        self.height, self.width = self.template.shape
        left, top, right, bottom = search_box
        if not self.template_area or self.width > right - left or self.height > bottom - top:
            raise ValueError("Loot calibration needs a visible cyan template inside a larger search area")
        full_shape = bottom - top + self.height - 1, right - left + self.width - 1
        self.fft_shape = tuple(1 << (size - 1).bit_length() for size in full_shape)
        self.template_fft = np.fft.rfft2(self.template[::-1, ::-1], s=self.fft_shape, axes=(0, 1))

    def find(self, frame, **options):
        return self.observe(frame, **options)[1]

    def observe(self, frame, *, near=None, allow_multiple=False):
        if frame.size != self.size:
            return "unknown", None
        mask = cyan_pixels(frame.crop(self.search_box))
        hits = np.fft.irfft2(np.fft.rfft2(mask, s=self.fft_shape, axes=(0, 1)) *
                             self.template_fft, s=self.fft_shape, axes=(0, 1))
        hits = np.rint(hits[self.height-1:mask.shape[0], self.width-1:mask.shape[1]])
        counts = np.pad(mask, ((1, 0), (1, 0))).cumsum(axis=0).cumsum(axis=1)
        h, w = self.height, self.width
        area = counts[h:, w:] - counts[:-h, w:] - counts[h:, :-w] + counts[:-h, :-w]
        scores = hits / (area + self.template_area - hits)
        left, top, _, _ = self.search_box
        if near is not None:
            # A different visible orb cannot prove this target was still present.
            center_x, center_y = near
            xs = np.arange(scores.shape[1]) + left + w//2
            ys = np.arange(scores.shape[0]) + top + h//2
            within_target = (abs(ys-center_y)[:, None] <= h//3) & (abs(xs-center_x)[None, :] <= w//3)
            scores = np.where(within_target, scores, 0)
        y, x = np.unravel_index(scores.argmax(), scores.shape)
        score = float(scores[y, x])
        if score < self.min_score:
            return "absent", None
        # Adjacent offsets represent the same glyph. Reject another separated candidate.
        scores[max(0, y-h//2):y+h//2+1, max(0, x-w//2):x+w//2+1] = 0
        if not allow_multiple and scores.max() >= self.min_score:
            return "ambiguous", None
        return "visible", {"target": "loot:blue_orb", "point": [int(left + x + w//2), int(top + y + h//2)],
                "score": round(score, 3)}
