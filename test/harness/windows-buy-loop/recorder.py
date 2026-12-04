"""Record client pixels and map clip frames to the runner's monotonic clock."""

import hashlib
import shutil
import subprocess
import time
from pathlib import Path


CLIP_TIME_BASE = (1, 1000)
NS_PER_CLIP_TICK = 1_000_000_000 * CLIP_TIME_BASE[0] // CLIP_TIME_BASE[1]


def capture_pts(captured_ns, first_captured_ns):
    """Floor elapsed capture nanoseconds to the recorder's 1 ms PTS tick."""
    return (captured_ns - first_captured_ns) // NS_PER_CLIP_TICK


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
        first_captured_ns = self.frames[0][0] if self.frames else stamped
        pts = capture_pts(stamped, first_captured_ns)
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
        _, ticks_per_second = CLIP_TIME_BASE
        lines = ["ffconcat version 1.0"]
        for index, (_, pts, name) in enumerate(self.frames):
            lines += [f"file {name}", f"option framerate {ticks_per_second}"]
            if index + 1 < len(self.frames):
                delta = self.frames[index + 1][1] - pts
                seconds, milliseconds = divmod(delta, ticks_per_second)
                lines.append(f"duration {seconds}.{milliseconds:03d}")
        listing.write_text("\n".join(lines) + "\n", encoding="ascii")
        staged = self.directory / "game.partial.mkv"
        output = self.directory / "game.mkv"
        try:
            subprocess.run([
                self.ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0",
                "-i", str(listing), "-an", "-fps_mode", "vfr", "-enc_time_base", f"{CLIP_TIME_BASE[0]}:{ticks_per_second}",
                "-c:v", "ffv1", str(staged),
            ], capture_output=True, check=True, timeout=60)
        except (OSError, subprocess.SubprocessError) as exc:
            staged.unlink(missing_ok=True)
            raise RuntimeError("clip_encoding_failed_frames_retained") from exc
        staged.replace(output)
        shutil.rmtree(self.staging)
        self.log("clip_written", file=Path(output).name, frames=len(self.frames), timeBase=list(CLIP_TIME_BASE),
                 clipSha256=clip_sha256(output))
