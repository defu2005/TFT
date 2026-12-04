"""Record client pixels and map clip frames to the runner's monotonic clock."""

import hashlib
import shutil
import subprocess
import time
from pathlib import Path


def clip_sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class Recorder:
    def __init__(self, directory, window, log):
        self.directory = directory
        self.window = window
        self.log = log
        self.ffmpeg = shutil.which("ffmpeg")
        if self.ffmpeg is None:
            raise RuntimeError("ffmpeg_required")
        self.frames = []
        self.next_frame = 0
        self.staging = directory / "frames"
        self.staging.mkdir()

    def sample(self):
        if time.monotonic_ns() < self.next_frame:
            return
        started = time.monotonic_ns()
        image = self.window.capture()
        stamped = time.monotonic_ns()
        # Map to an explicit 1 ms clip time base while recording the original ns.
        pts = (stamped - self.frames[0][0]) // 1_000_000 if self.frames else 0
        name = f"frame-{len(self.frames):05}.png"
        image.save(self.staging / name)
        self.frames.append((stamped, pts, name))
        self.log("clip_frame", clipPtsMs=pts, captureStartedNs=started, capturedNs=stamped)
        self.next_frame = started + 100_000_000

    def has_preroll(self):
        return len(self.frames) >= 2 and self.frames[-1][1] >= 400

    def finish(self):
        if not self.frames:
            self.staging.rmdir()
            return
        listing = self.staging / "clip.ffconcat"
        lines = ["ffconcat version 1.0"]
        for index, (_, pts, name) in enumerate(self.frames):
            lines += [f"file {name}", "option framerate 1000"]
            if index + 1 < len(self.frames):
                delta = self.frames[index + 1][1] - pts
                lines.append(f"duration {delta / 1000:.3f}")
        listing.write_text("\n".join(lines) + "\n", encoding="ascii")
        staged = self.directory / "game.partial.mkv"
        output = self.directory / "game.mkv"
        try:
            subprocess.run([
                self.ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0",
                "-i", str(listing), "-an", "-fps_mode", "vfr", "-enc_time_base", "1:1000",
                "-c:v", "ffv1", str(staged),
            ], capture_output=True, check=True, timeout=60)
        except (OSError, subprocess.SubprocessError) as exc:
            staged.unlink(missing_ok=True)
            raise RuntimeError("clip_encoding_failed_frames_retained") from exc
        staged.replace(output)
        shutil.rmtree(self.staging)
        self.log("clip_written", file=Path(output).name, frames=len(self.frames), timeBase=[1, 1000],
                 clipSha256=clip_sha256(output))
