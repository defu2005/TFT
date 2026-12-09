"""Observe a pinned Windows planning window and evaluate the HUD student in memory."""
import argparse
from contextlib import contextmanager
import hashlib
import io
import json
import math
from pathlib import Path
import runpy
import struct
import subprocess
import sys
import time

from PIL import Image, ImageChops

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


class PlanningAnchors:
    """Compare two HUD indicators against operator-labeled crops at native resolution."""

    def __init__(self, reference, view_box, phase_box):
        self.size = reference.size
        self.anchors = []
        for reason, box in (("view_unverified", view_box), ("phase_unverified", phase_box)):
            x, y, right, bottom = box
            if not (0 <= x < right <= reference.width and 0 <= y < bottom <= reference.height):
                raise ValueError(f"{reason}: anchor outside reference frame")
            crop = reference.crop(box).convert("RGB")
            if all(low == high for low, high in crop.getextrema()):
                raise ValueError(f"{reason}: uniform anchor")
            self.anchors.append((reason, box, crop))
        if view_box == phase_box:
            raise ValueError("View and phase require distinct indicators")

    def check(self, frame):
        if frame.size != self.size:
            return "context_resolution_changed"
        for reason, box, expected in self.anchors:
            if ImageChops.difference(expected, frame.crop(box).convert("RGB")).getbbox():
                return reason
        return None


def verify_planning_frame(capture, original, decision, *, recheck=None, context=None):
    from tft_local_vision.inspection_layout import robin_inspection_layout
    fresh = capture.read()
    if fresh is None or fresh.size != original.size:
        return "capture_changed_during_ocr"
    if context and (reason := context(fresh)):
        return reason
    width, height = fresh.size
    # Recheck shop cards, economy controls and the expanded player HP sidebar.
    for box in ((.17,.80,.81,1), (.92,.08,1,.78)):
        rect = tuple(round(v*n) for v,n in zip(box,(width,height,width,height)))
        if ImageChops.difference(original.crop(rect), fresh.crop(rect)).getbbox():
            if recheck is None:
                return "hud_changed_during_ocr"
            return recheck(fresh)
    targets = robin_inspection_layout(fresh)["targets"]
    if "rosterTargets" in decision and sorted(targets) != decision["rosterTargets"]:
        return "roster_changed_during_ocr"
    board = sum(k.startswith("hex:") for k in targets)
    if (board, len(targets)-board) != (decision["boardCandidates"], decision["benchCandidates"]):
        return "roster_changed_during_ocr"
    return None


def verify_changed_hud(fresh, original_hud, decision, read, model):
    from propose_hud_image import frame_proposal
    hud = read(fresh)
    if any(hud.get(key) != original_hud.get(key) for key in
           ("set", "hudDetected", "shopSlots", "gold", "level", "xp", "rerollPrice", "xpPrice")):
        return "hud_changed_during_ocr"
    latest = frame_proposal(fresh, hud, model)
    if latest.get("proposal") != decision["proposal"]:
        return "proposal_changed_after_refresh"
    if latest.get("rosterTargets") != decision.get("rosterTargets"):
        return "roster_changed_during_ocr"
    if any(latest[key] != decision[key] for key in ("boardCandidates", "benchCandidates")):
        return "roster_changed_during_ocr"
    return None


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--ocr-worker", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--window-handle", type=lambda v: int(v, 0))
    p.add_argument("--checkpoint", type=Path)
    p.add_argument("--wsl-distro", help="use this WSL distro's installed Tesseract and Python")
    p.add_argument("--max-refresh-age-ms", type=float, default=250,
                   help="maximum age of the final capture for a dry-run shop plan")
    p.add_argument("--samples", type=int, default=1)
    p.add_argument("--self-planning", action="store_true", help="operator has selected a self-planning window")
    p.add_argument("--planning-reference", type=Path, help="labeled own-board planning screenshot")
    p.add_argument("--view-box", type=int, nargs=4, help="own-board indicator L T R B in reference pixels")
    p.add_argument("--phase-box", type=int, nargs=4, help="planning indicator L T R B in reference pixels")
    args = p.parse_args()
    if args.ocr_worker:
        return ocr_worker()
    if not math.isfinite(args.max_refresh_age_ms) or args.max_refresh_age_ms <= 0:
        p.error("--max-refresh-age-ms must be positive and finite")
    if not args.window_handle or not args.checkpoint or not args.self_planning or args.samples < 1:
        p.error("Specify HWND, checkpoint, --self-planning and a positive sample count")
    if not args.planning_reference or not args.view_box or not args.phase_box:
        p.error("Supply a labeled --planning-reference, --view-box and --phase-box")
    with Image.open(args.planning_reference) as reference:
        anchors = PlanningAnchors(reference, args.view_box, args.phase_box)
    import numpy as np
    sys.path.insert(0, str(ROOT/"tft-sim/scripts"))
    from propose_hud_image import frame_proposal
    from replay_hud_purchase import ShopObserver
    observer = ShopObserver(json.loads(PROFILE.read_text())["shop"])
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
            elif reason := anchors.check(image):
                record["missing"] = reason
                record["unresolvedPlan"] = observer.finish(reason)
                observer = ShopObserver(observer.boxes)
            else:
                hud = read(image)
                recognized = time.perf_counter()
                decision = (frame_proposal(image, hud, model) if capture.same_window()
                            else {"missing": "window_lost"})
                policy_end = time.perf_counter()
                hud["resolution"] = list(image.size)
                def verify():
                    refreshed_at = time.perf_counter()
                    def recheck(fresh):
                        started = time.perf_counter()
                        reason = verify_changed_hud(fresh, hud, decision, read, model)
                        record["refreshMs"] = round((time.perf_counter()-started)*1000,2)
                        if not capture.same_window():
                            return "window_lost"
                        return reason
                    reason = verify_planning_frame(capture, image, decision, recheck=recheck, context=anchors.check)
                    age_ms = (time.perf_counter()-refreshed_at)*1000
                    record["refreshAgeMs"] = round(age_ms,2)
                    return reason or ("refresh_expired" if age_ms > args.max_refresh_age_ms else None)
                plan = observer.feed(index, hud, decision, verify)
                record.update(hud=hud, decision=decision, shopPlan=plan, ocrMs=round((recognized-captured)*1000,2),
                              policyMs=round((policy_end-recognized)*1000,2),
                              planMs=round((time.perf_counter()-policy_end)*1000,2))
            record.update(captureMs=round((captured-start)*1000,2),
                          totalMs=round((time.perf_counter()-start)*1000,2))
            if image is None or index+1 == args.samples:
                if final := observer.finish(record.get("missing", "sample_limit")):
                    record["unresolvedPlan"] = final
            print(json.dumps(record), flush=True)
            if image is None:
                break


if __name__ == "__main__":
    main()
