"""Observe a pinned Windows planning window and evaluate the HUD student in memory."""
import argparse
from contextlib import contextmanager
import hashlib
import io
import json
from pathlib import Path
import runpy
import struct
import subprocess
import sys
import time

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT / "packages/hud-ocr/profiles/set19-1080p.json"


def ocr_worker():
    module = runpy.run_path(str(ROOT/"scripts/hud-reader.py"))
    reader = module["build_reader"](PROFILE, "eng", "tesseract")
    try:
        recognize = module["full_frame_reader"](reader, False, True)
        pipe = sys.stdin.buffer
        while header := pipe.read(4):
            size, = struct.unpack("!I", header)
            if not 0 < size <= 128*1024*1024:
                raise ValueError("Invalid frame length")
            data = pipe.read(size)
            if len(data) != size:
                raise EOFError("Incomplete input frame")
            with Image.open(io.BytesIO(data)) as image:
                print(json.dumps(dict(recognize(image), set=19)), flush=True)
    finally:
        reader.close()


@contextmanager
def open_reader(distro):
    if distro:
        command = ["wsl", "-d", distro, "--", "python3", "scripts/window-student.py", "--ocr-worker"]
    else:
        command = [sys.executable, str(Path(__file__).resolve()), "--ocr-worker"]
    with subprocess.Popen(command, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
        def read(image):
            data = io.BytesIO()
            image.save(data, format="BMP")
            payload = data.getbuffer()
            process.stdin.write(struct.pack("!I", len(payload)))
            process.stdin.write(payload)
            process.stdin.flush()
            line = process.stdout.readline()
            if not line:
                raise RuntimeError("OCR worker exited without returning a reading")
            return json.loads(line)
        try:
            yield read
        finally:
            process.stdin.close()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--ocr-worker", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--window-handle", type=lambda v: int(v, 0))
    p.add_argument("--checkpoint", type=Path)
    p.add_argument("--wsl-distro", help="use this WSL distro's installed Tesseract and Python")
    p.add_argument("--samples", type=int, default=1)
    p.add_argument("--self-planning", action="store_true", help="operator has selected a self-planning window")
    args = p.parse_args()
    if args.ocr_worker:
        return ocr_worker()
    if not args.window_handle or not args.checkpoint or not args.self_planning or args.samples < 1:
        p.error("Specify HWND, checkpoint, --self-planning and a positive sample count")
    import numpy as np
    sys.path.insert(0, str(ROOT/"tft-sim/scripts"))
    from propose_hud_image import frame_proposal
    capture = runpy.run_path(str(ROOT/"scripts/hud-reader.py"))["WindowCapture"]("window", args.window_handle)
    model_bytes = args.checkpoint.read_bytes()
    checkpoint_hash = hashlib.sha256(model_bytes).hexdigest()
    with np.load(io.BytesIO(model_bytes), allow_pickle=False) as saved, open_reader(args.wsl_distro) as read:
        model = {k: saved[k] for k in ("w","v")}
        for index in range(args.samples):
            start = time.perf_counter()
            image = capture.read()
            captured = time.perf_counter()
            record = dict(frame=index, windowHandle=capture.hwnd, windowPid=capture.pid,
                          checkpointSha256=checkpoint_hash, executed=False)
            if image is None:
                record["missing"] = "window_lost" if capture.lost else "capture_unavailable"
            else:
                hud = read(image)
                recognized = time.perf_counter()
                decision = (frame_proposal(image, hud, model) if capture.same_window()
                            else {"missing": "window_lost"})
                record.update(hud=hud, decision=decision, ocrMs=round((recognized-captured)*1000,2),
                              policyMs=round((time.perf_counter()-recognized)*1000,2))
            record.update(captureMs=round((captured-start)*1000,2),
                          totalMs=round((time.perf_counter()-start)*1000,2))
            print(json.dumps(record), flush=True)
            if image is None:
                break


if __name__ == "__main__":
    main()
