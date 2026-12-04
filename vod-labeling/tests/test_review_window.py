import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

from review_window import extract_window
from validate import file_sha256
from pack import probe


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg")
class ReviewWindowTests(unittest.TestCase):
    def test_exports_adjacent_source_frames_across_a_part_boundary(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            parts = []
            for index, color in enumerate(("red", "blue")):
                part = root / f"part-{index}.mp4"
                subprocess.run([
                    "ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i",
                    f"color={color}:s=32x24:r=4:d=1", "-c:v", "mpeg4", str(part),
                ], check=True)
                _, tick, _ = probe(part)
                parts.append({
                    "filename": part.name, "sha256": file_sha256(part),
                    "source_frame_range": [4 * index, 4 * index + 4],
                    "transport_time_base": tick, "source_time_offset_seconds": [index + 2, 1],
                })
            frame_map = root / "frame-map.json"
            data = {
                "media_sha256": "f" * 64, "height": 24, "width": 32,
                "time_base": [1, 90000], "pts": [180000 + f * 22500 for f in range(8)],
                "transports": parts,
            }
            frame_map.write_text(json.dumps(data))
            output = root / "review"
            manifest = extract_window(frame_map, output, 3, 5, crop=(3, 2, 17, 12))
            self.assertEqual([(row["frame"], row["pts"], row["transport"]) for row in manifest["images"]],
                             [(3, 247500, "part-0.mp4"), (4, 270000, "part-1.mp4")])
            for row in manifest["images"]:
                self.assertEqual(file_sha256(output / row["asset"]), row["sha256"])
                with (output / row["asset"]).open("rb") as png:
                    header = png.read(24)
                self.assertEqual((int.from_bytes(header[16:20]), int.from_bytes(header[20:24])), (14, 10))

            data["pts"][4] += 1
            frame_map.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "source PTS"):
                extract_window(frame_map, root / "bad", 3, 5)
            self.assertFalse((root / "bad").exists())
