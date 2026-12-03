"""Per-frame Set 19 guard shared by replay and screen capture."""
import json
import os
from pathlib import Path
import subprocess

from PIL import Image, ImageChops

from hud_ocr import pixel_box
from hud_set19 import bench_vacancy_regions, observed_bench_slot
from set19_replay_context import ReplayContext
from set19_augment_reader import AugmentReader


class FrameDetector:
    def __init__(self, profile, size, *, track_economy=False, track_bench=False, track_context=False, augment_profile=None):
        self.shop_boxes = []
        for box in profile["shop"]:
            x1, y1, x2, y2 = pixel_box(box, size)
            margin = (y2 - y1) // 2  # Keep lifted card labels in view.
            self.shop_boxes.append((x1, max(0, y1 - 3 * (y2 - y1)), x2, min(size[1], y2 + margin)))
        left, top, right, bottom = pixel_box(profile["viewport"], size)
        viewport_size = right - left, bottom - top

        def hud_box(box):
            x1, y1, x2, y2 = pixel_box(box, viewport_size)
            return x1 + left, y1 + top, x2 + left, y2 + top

        self.economy_boxes = [hud_box(profile[field]) for field in ("gold", "level", "xp")] if track_economy else []
        self.previous_economy = []
        self.bench_regions = bench_vacancy_regions(profile.get("bench_empty")) if track_bench else []
        self.bench_boxes = [hud_box(box) for box, _, _ in self.bench_regions]
        self.context = None
        if track_context:
            self.context = ReplayContext(profile.get("replay_context"), size,
                                         confirmation_frames=profile.get("replay_context_confirmation_frames", 2))
        self.augments = AugmentReader(augment_profile) if augment_profile is not None else None
        if self.augments and (self.context is None or self.augments.size != size):
            raise ValueError("augment tracking requires automatic context and a matching resolution")
        boxes = self.shop_boxes + self.economy_boxes + self.bench_boxes
        if self.context is not None:
            boxes.extend(self.context.boxes)
        if self.augments:
            boxes.extend(self.augments.boxes)
        x1, y1, x2, y2 = zip(*boxes)
        self.bounds = (min(x1), min(y1), max(x2), max(y2))
        self.rust = None

    def __enter__(self):
        root = Path(__file__).resolve().parent.parent
        executable = "shop-change.exe" if os.name == "nt" else "shop-change"
        binary = root / "rust/shop-change/target/release" / executable
        if not binary.is_file():
            raise RuntimeError("build the persistent detector first: cargo build --release --manifest-path rust/shop-change/Cargo.toml")
        self.rust = subprocess.Popen([binary], stdin=subprocess.PIPE, stdout=subprocess.PIPE, cwd=root)
        return self

    def __exit__(self, exc_type, *_):
        self.rust.stdin.close()
        try:
            self.rust.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.rust.kill()
            self.rust.wait()
        finally:
            self.rust.stdout.close()
        if exc_type is None and self.rust.returncode != 0:
            raise RuntimeError(f"Rust shop detector exited with status {self.rust.returncode}")

    def observe(self, crop, pts):
        pixels = bytearray()
        for box in self.shop_boxes:
            pixels.extend(crop(box).resize((16, 16), Image.Resampling.BOX).convert("L").tobytes())
        self.rust.stdin.write(pts.to_bytes(8, "little", signed=True) + pixels)
        self.rust.stdin.flush()
        result = json.loads(self.rust.stdout.readline())
        if self.economy_boxes:
            economy = [crop(box).convert("L") for box in self.economy_boxes]
            result["economyChanged"] = any(
                sum(ImageChops.difference(before, after).histogram()[35:])
                >= max(4, after.width * after.height * .02)
                for before, after in zip(self.previous_economy, economy))
            self.previous_economy = economy
        if self.bench_boxes:
            result["benchFreeSlot"] = observed_bench_slot(crop, self.bench_regions, self.bench_boxes)
        if self.augments:
            result["augmentOffer"] = self.augments.observe(crop, f"augment-pts-{pts}")
        if self.context is not None:
            if result.get("augmentOffer", {}).get("value") is not None:
                self.context.readable_frames = 0
                result["context"] = {"phase": "occluded", "view": "self", "eligible": False,
                                     "reason": "augment_offer", "evidence": ["augment_offer"]}
            else:
                result["context"] = self.context.observe(crop)
        return result

    def lose_frame(self, reason):
        self.previous_economy.clear()
        if self.context is not None:
            self.context.readable_frames = 0
        result = {"type": "shopProgress", "benchFreeSlot": None,
                  "context": {"phase": "unknown", "view": "unknown", "eligible": False,
                              "reason": reason, "evidence": []}}
        if self.augments:
            result["augmentOffer"] = {"status": "untested", "value": None, "evidence_ids": [], "reason": reason}
        return result
