"""Exercise the real FFmpeg and Rust detector with original, nonzero PTS."""

import json
import random
import select
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from PIL import Image


ROOT = Path(__file__).resolve().parent.parent
DETECTOR = ROOT / "rust/shop-change/target/release/shop-change"


def make_clip(directory, *, cover=False, replace=True, economy=False):
    profile = directory / "profile.json"
    boxes = [(x, 112, x + 32, 128) for x in range(32, 225, 48)]
    regions = {"shop": [[x1 / 320, y1 / 160, x2 / 320, y2 / 160] for x1, y1, x2, y2 in boxes]}
    if economy:
        regions.update(gold=[0.1, 0.2, 0.2, 0.3], level=[0.3, 0.2, 0.4, 0.3], xp=[0.5, 0.2, 0.6, 0.3])
        tile = bytes(range(64))
        vacancy = Image.frombytes("L", (8, 8), tile).resize((32, 16), Image.Resampling.NEAREST)
        regions["bench_empty"] = {"slot": 4, "box": [0.1, 0.3, 0.2, 0.4], "signature": tile.hex()}
    profile.write_text(json.dumps(regions))
    frames = bytearray()
    for index in range(25):
        frame = Image.new("L", (320, 160), 30)
        if cover and 8 <= index < 12:
            frame.paste(19, (0, 64, 320, 136))
            frame.paste(126, (134, 96, 140, 104))
        else:
            for slot, (x, _, _, _) in enumerate(boxes):
                rng = random.Random(slot + (100 if replace and index >= 12 and slot == 2 else 0))
                card = Image.frombytes("L", (16, 16), bytes(rng.randrange(60, 220) for _ in range(256)))
                lift = 13 if slot == 2 and 3 <= index < 8 else 0
                frame.paste(card.resize((32, 72), Image.Resampling.NEAREST), (x, 64 - lift))
        if economy:
            frame.paste(190 if index >= 10 else 90, (35, 35, 51, 43))
            if index == 5:
                frame.putpixel((60, 41), 220)
            if not 9 <= index <= 12:
                frame.paste(vacancy, (32, 48))
        frames.extend(frame.tobytes())
    clip = directory / "shop.mkv"
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "gray",
                    "-video_size", "320x160", "-framerate", "20", "-i", "pipe:0", "-vf", "setpts=PTS+2/TB",
                    "-c:v", "ffv1", str(clip)], input=frames, check=True, timeout=10)
    return clip, profile


@unittest.skipUnless(DETECTOR.is_file(), "build the Rust release binary to run the video integration test")
class Set19ReplaySyncTests(unittest.TestCase):
    def test_synchronized_economy_and_bench_observations(self):
        with tempfile.TemporaryDirectory() as directory:
            clip, profile = make_clip(Path(directory), replace=False, economy=True)
            command = [sys.executable, str(ROOT / "scripts/detect-set19-shop.py"), "--video", str(clip),
                       "--profile", str(profile), "--sync-playback", "--track-economy", "--track-bench"]
            with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as detector:
                try:
                    self.assertTrue(select.select([detector.stdout], [], [], 5)[0])
                    self.assertEqual(json.loads(detector.stdout.readline())["firstPts"], 2000)
                    start = time.time_ns() // 1_000_000 + 25
                    output, _ = detector.communicate(json.dumps({"playbackStartMs": start}) + "\n", timeout=5)
                    self.assertEqual(detector.returncode, 0)
                finally:
                    if detector.poll() is None:
                        detector.kill()
            events = [json.loads(line) for line in output.splitlines()]
            self.assertEqual([(row["frame"], row["pts"]) for row in events if row["economyChanged"]], [(10, 2500)])
            self.assertEqual([row["benchFreeSlot"] for row in events], [4] * 9 + [None] * 4 + [4] * 12)
            self.assertTrue(all(row["type"] == "shopProgress" for row in events))

    def test_context_is_reported_at_every_source_pts_even_without_a_profile(self):
        with tempfile.TemporaryDirectory() as directory:
            clip, profile = make_clip(Path(directory), replace=False)
            command = [sys.executable, str(ROOT / "scripts/detect-set19-shop.py"), "--video", str(clip),
                       "--profile", str(profile), "--sync-playback", "--track-context"]
            with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as detector:
                self.assertTrue(select.select([detector.stdout], [], [], 5)[0])
                ready = json.loads(detector.stdout.readline())
                start = time.time_ns() // 1_000_000 + 25
                output, _ = detector.communicate(json.dumps({"playbackStartMs": start}) + "\n", timeout=5)
                self.assertEqual(detector.returncode, 0)
            self.assertEqual(ready["firstPts"], 2000)
            events = [json.loads(line) for line in output.splitlines()]
            self.assertEqual([event["pts"] for event in events], list(range(2000, 3250, 50)))
            for event in events:
                self.assertEqual(event["context"], {"phase": "unknown", "view": "unknown",
                                                    "eligible": False, "reason": "profile_missing", "evidence": []})
                self.assertGreaterEqual(event["detectedAtMs"], start + event["mediaTimeMs"])

    def test_detector_waits_for_start_and_differentiates_lift_from_one_slot_change(self):
        with tempfile.TemporaryDirectory() as directory:
            clip, profile = make_clip(Path(directory))
            with subprocess.Popen(
                [sys.executable, str(ROOT / "scripts/detect-set19-shop.py"), "--video", str(clip),
                 "--profile", str(profile), "--sync-playback"],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
            ) as detector:
                try:
                    self.assertTrue(select.select([detector.stdout], [], [], 5)[0], "detector never became ready")
                    ready = json.loads(detector.stdout.readline())
                    self.assertEqual(ready, {"type": "ready", "firstPts": 2000, "timeBase": [1, 1000]})
                    # Hold the detector longer than the frame-20 deadline to model slow OCR startup.
                    self.assertFalse(select.select([detector.stdout], [], [], 1.1)[0],
                                     "detector emitted before the shared start")
                    start_ms = time.time_ns() // 1_000_000 + 25
                    stdout, _ = detector.communicate(json.dumps({"playbackStartMs": start_ms}) + "\n", timeout=5)
                    self.assertEqual(detector.returncode, 0)
                finally:
                    if detector.poll() is None:
                        detector.kill()

            progress = [json.loads(line) for line in stdout.splitlines()]
            self.assertEqual([event["pts"] for event in progress], list(range(2000, 3250, 50)))
            self.assertEqual([event["nextMediaTimeMs"] for event in progress], [*range(50, 1250, 50), None])
            self.assertEqual([event["frame"] for event in progress if event["pendingChange"]], list(range(12, 20)))
            self.assertTrue(all(event["detectedAtMs"] >= start_ms + event["mediaTimeMs"] for event in progress))
            events = [event for event in progress if event["type"] != "shopProgress"]
            self.assertEqual([(event["slot"], event["frame"], event["pts"]) for event in events], [(3, 20, 3000)])
            self.assertEqual(events[0]["mediaTimeMs"], 1000)
            self.assertGreaterEqual(events[0]["detectedAtMs"], start_ms + 1000)

    def test_sell_panel_preserves_the_baseline_until_the_shop_is_visible_and_confirmed(self):
        for replace in (False, True):
            with self.subTest(replace=replace), tempfile.TemporaryDirectory() as directory:
                clip, profile = make_clip(Path(directory), cover=True, replace=replace)
                result = subprocess.run(
                    [sys.executable, str(ROOT / "scripts/detect-set19-shop.py"), "--video", str(clip),
                     "--profile", str(profile)], capture_output=True, check=True, text=True, timeout=5,
                )
                covered, reopened = [json.loads(line) for line in result.stdout.splitlines()]
                self.assertEqual((covered["type"], covered["pts"], covered["reason"]),
                                 ("shopCovered", 2400, "shop_panel_occluded"))
                if replace:
                    self.assertEqual((reopened["type"], reopened["pts"], reopened["shopVersion"]),
                                     ("shopChange", 3000, 1))
                    self.assertTrue(reopened["reopened"])
                else:
                    self.assertEqual((reopened["type"], reopened["pts"]), ("shopVisible", 2600))
                    self.assertNotIn("shopVersion", reopened)
