"""Validate a local synthetic calibration manifest and its evidence files."""
import argparse
import hashlib
from io import BytesIO
import json
import math
from pathlib import Path

from PIL import Image

from set19_replay_context import NEGATIVE, ReplayContext, positive_pair


LABELS = {"self_planning", "scout", "combat", "transition", "occlusion"}
SPLITS = {"calibration", "evaluation"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def name(value):
    return isinstance(value, str) and bool(value.strip())


def integer(value):
    return type(value) is int


def local_file(root, value):
    require(name(value), "expected a relative evidence path")
    relative = Path(value)
    require(not relative.is_absolute(), f"absolute evidence path: {value}")
    path = (root / relative).resolve()
    require(path.is_relative_to(root) and path.is_file(), f"missing or out-of-bundle file: {value}")
    return path


def check_bundle(manifest_path):
    path = manifest_path.resolve()
    manifest = json.loads(path.read_text(encoding="utf-8"))
    require(isinstance(manifest, dict) and manifest.get("schemaVersion") == "tft.set19.calibration-bundle.v1"
            and manifest.get("source") == "synthetic" and manifest.get("live") == "NOT_RUN",
            "expected a synthetic calibration bundle with live NOT_RUN")
    layout = manifest.get("layout")
    require(isinstance(layout, dict) and name(layout.get("patch"))
            and all(type(layout.get(key)) in (int, float) and 0 < layout[key] < math.inf
                    for key in ("uiScalePercent", "dpiScalePercent"))
            and layout.get("backend") in ("window", "screen"),
            "invalid patch, UI scale, DPI scale or capture backend")
    size = layout.get("clientSizePx")
    origin = layout.get("clientOriginPx")
    require(positive_pair(size) and isinstance(origin, list) and len(origin) == 2 and all(map(integer, origin)),
            "invalid client geometry")

    if "profile" in manifest:
        profile = json.loads(local_file(path.parent, manifest["profile"]).read_text(encoding="utf-8"))
        require(isinstance(profile, dict) and bool(profile), "profile must be a nonempty candidate")
        missing = sorted(set(NEGATIVE) - profile.keys())
        require(not missing, f"profile: missing negative groups: {', '.join(missing)}")
        # Reuse the detector's aspect, anchor, signature and threshold checks.
        ReplayContext(profile, size)

    streams = manifest.get("streams")
    require(isinstance(streams, list) and streams, "expected capture streams")
    by_stream = {}
    session_splits = {}
    for stream in streams:
        require(isinstance(stream, dict), "invalid stream")
        stream_id, session_id, split = (stream.get(key) for key in ("streamId", "sessionId", "split"))
        require(name(stream_id) and stream_id not in by_stream and name(session_id)
                and isinstance(split, str) and split in SPLITS and positive_pair(stream.get("timeBase"))
                and stream.get("clock") == "monotonic_ns", "invalid or duplicate stream")
        require(session_splits.setdefault(session_id, split) == split, "session crosses calibration/evaluation")
        by_stream[stream_id] = split

    samples = manifest.get("samples")
    require(isinstance(samples, list) and samples, "expected frame evidence")
    labels = {split: set() for split in SPLITS}
    identities = set()
    previous = {}
    previous_evidence = {}
    planning_pairs = set()
    path_splits = {}
    sha_splits = {}
    pixel_splits = {}
    for sample in samples:
        require(isinstance(sample, dict), "invalid frame evidence")
        stream, label = sample.get("streamId"), sample.get("label")
        require(name(stream) and stream in by_stream and isinstance(label, str) and label in LABELS,
                "unknown stream or label")
        number, pts = sample.get("frame"), sample.get("pts")
        started, captured = sample.get("captureStartedNs"), sample.get("capturedNs")
        require(all(map(integer, (number, pts, started, captured))) and number >= 0 and 0 <= started <= captured,
                f"{stream}: invalid frame, PTS or capture clock")
        key = (stream, number, pts)
        require(key not in identities, f"duplicate frame identity: {key}")
        identities.add(key)
        current = (number, pts, started, captured)
        require(stream not in previous or all(now > before for now, before in zip(current, previous[stream])),
                f"{stream}: frame, PTS and capture times must advance")
        previous[stream] = current

        file = local_file(path.parent, sample.get("image"))
        split = by_stream[stream]
        frame_name = f"{stream}/{number}"
        require(path_splits.setdefault(file, split) == split, f"{frame_name}: image path crosses calibration/evaluation")
        data = file.read_bytes()
        sha256 = hashlib.sha256(data).hexdigest()
        require(sha256 == sample.get("sha256"), f"{frame_name}: image SHA-256 mismatch")
        require(sha_splits.setdefault(sha256, split) == split, f"{frame_name}: image SHA-256 crosses calibration/evaluation")
        with Image.open(BytesIO(data)) as image:
            require(image.format == "PNG" and image.size == tuple(size), f"{frame_name}: image geometry or format mismatch")
            image.verify()
        with Image.open(BytesIO(data)) as image:
            pixel_digest = hashlib.sha256(image.convert("RGBA").tobytes()).digest()
        require(pixel_splits.setdefault(pixel_digest, split) == split,
                f"{frame_name}: image pixel digest crosses calibration/evaluation")
        prior_label, prior_file = previous_evidence.get(stream, (None, None))
        if label == prior_label == "self_planning" and file != prior_file:
            planning_pairs.add(split)
        previous_evidence[stream] = label, file
        labels[split].add(label)

    for split, seen in sorted(labels.items()):
        missing = sorted(LABELS - seen)
        require(not missing, f"{split}: missing labels: {', '.join(missing)}")
        require(split in planning_pairs, f"{split}: expected two successive self_planning frames in one stream")
    return {"status": "bundle_valid", "live": "NOT_RUN", "frames": len(samples),
            "coverage": {split: sorted(seen) for split, seen in sorted(labels.items())}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(check_bundle(args.manifest)))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Calibration bundle: {exc}\n")


if __name__ == "__main__":
    main()
