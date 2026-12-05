"""Exercise the BUY runner and the pinned #64 scorer using only synthetic pixels."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

from recorder import Recorder
from run import (Clock, PROTOCOL_REFERENCE, ROOT, Stream, SyntheticWindow, load_config, run_case,
                 synthetic_capture_fields, synthetic_event_stream)

HERE = Path(__file__).resolve().parent
CONFIG = load_config(HERE / "synthetic-buy.json", synthetic=True)


def write_rows(path, rows):
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


def load_rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


class PurchaseModel(SyntheticWindow):
    def __init__(self, feed, clock):
        self.feed = feed
        self.clock = clock
        self.occupied = True
        self.changed = False
        self.states = []

    def capture(self):
        from PIL import ImageDraw

        image = super().capture()
        draw = ImageDraw.Draw(image)
        draw.rectangle((90, 116, 230, 167), fill="#427d67" if self.occupied else "#253044")
        draw.text((100, 132), "SyntheticUnit | 10g" if self.occupied else "EMPTY | 8g", fill="white")
        self.states.append(self.occupied)
        if self.changed:
            self.changed = False
            now = int(self.clock.wall_at(time.monotonic_ns()))
            at = {"frame": 8, "pts": 2100, "timeBase": [1, 1000],
                  "captureStartedAtMs": now - 1, "capturedAtMs": now}
            hud = {"type": "hud", **synthetic_capture_fields(), "capturedShopVersion": 2,
                   "observation": {"source": "screen", "at": at,
                                   "gold": {"status": "observed", "value": 8},
                                   "shop": [None, {"status": "observed", "value": {"kind": "empty"}}, None, None, None]}}
            gone = {"type": "invalidate", "suggestionFrame": 7, "stateRevision": 3, "at": at,
                    "reason": "shop_changed", "emittedAtMs": now}
            with self.feed.open("ab") as destination:
                destination.write("".join(json.dumps(event) + "\n" for event in (hud, gone)).encode())
        return image

    def buy(self, pending, deadline):
        pending()
        deadline()
        assert self.occupied
        self.occupied = False
        self.changed = True


def controlled_bundle(bundle):
    bundle.mkdir()
    feed = bundle / "synthetic-events.jsonl"
    feed.touch()
    clock = Clock()
    model = PurchaseModel(feed, clock)
    sha = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip()
    with (bundle / "timeline.jsonl").open("x", encoding="utf-8") as output, feed.open("rb") as stream:
        def log(kind, **fields):
            # Leave room to shift capturedNs by one millisecond while keeping
            # it within the original log bounds. Measure the wait in the same
            # clock as the timestamps rather than assuming a sleep duration.
            if kind == "clip_frame":
                while time.monotonic_ns() < fields["capturedNs"] + 1_000_000:
                    time.sleep(0.001)
            print(json.dumps({"type": kind, "monotonicNs": time.monotonic_ns(), **fields}), file=output)

        log("run", commitSha=sha, runnerVersion=1, coachReferenceSha=PROTOCOL_REFERENCE,
            mode="synthetic_controlled", live="NOT_RUN")
        recorder = Recorder(bundle, model, log)
        outcome = run_case(CONFIG, Stream(stream), model, recorder, clock, True, log,
                           lambda: synthetic_event_stream(feed, CONFIG, clock))
        assert outcome == "input_feedback_and_invalidate_observed", outcome
        recorder.finish()
        log("outcome", outcome=outcome, live="NOT_RUN")

    timeline = load_rows(bundle / "timeline.jsonl")
    finalized = next(row for row in timeline if row["type"] == "clip_written")
    sent = [row for row in timeline if row["type"] == "input_sent"]
    assert len(sent) == 1
    # Derive the independent review from the simulator's rendered states.
    after = model.states.index(False)
    assert after > 0 and all(model.states[:after]) and not any(model.states[after:])
    review = {"attemptId": sent[0]["attemptId"], "clipSha256": finalized["clipSha256"],
              "beforeFrame": after - 1, "afterFrame": after, "evidence": "simulator_event",
              "action": {"kind": "buy", "unitId": CONFIG["unitId"], "slot": CONFIG["slot"]}}
    (bundle / "review.json").write_text(json.dumps(review, indent=2) + "\n", encoding="utf-8")
    return timeline, review


def export(bundle, output, review=None):
    args = [sys.executable, "-B", str(HERE / "export_scorer.py"), "--bundle", str(bundle), "--out", str(output)]
    if review is not None:
        args += ["--review", str(review)]
    return subprocess.run(args, capture_output=True, text=True, timeout=70)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scorer-root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    out = args.out.resolve()
    scorer = args.scorer_root.resolve() / "scripts" / "score-set19-simulator.js"
    out.mkdir()

    def score(log, label, verdict, reason=None):
        completed = subprocess.run(["node", str(scorer), "--log", str(log)],
                                   capture_output=True, text=True, check=True, timeout=15)
        rows = [json.loads(line) for line in completed.stdout.splitlines()]
        assert len(rows) == 1 and rows[0]["verdict"] == verdict, (label, rows)
        if reason is not None:
            assert rows[0]["reason"] == reason, (label, rows)
        (out / f"{label}.verdict.jsonl").write_text(completed.stdout, encoding="utf-8")
        print(f"{label}: {rows[0]['verdict']} / {rows[0]['reason']}")

    dry = out / "dry-run"
    result = subprocess.run([sys.executable, "-B", str(HERE / "run.py"), "--config", str(HERE / "synthetic-buy.json"),
                             "--synthetic", "--out", str(dry)], timeout=15, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    dry_log = out / "dry-run.scorer.jsonl"
    result = export(dry, dry_log)
    assert result.returncode == 0, result.stderr
    assert not any(row["type"] in ("actionDispatched", "actionObserved") for row in load_rows(dry_log))
    score(dry_log, "dry-run", "not_dispatched", "dispatch_missing")

    matched = out / "controlled"
    rows, review = controlled_bundle(matched)
    matched_log = out / "controlled.scorer.jsonl"
    result = export(matched, matched_log, matched / "review.json")
    assert result.returncode == 0, result.stderr
    score(matched_log, "controlled", "matched", "action_confirmed")

    missing = out / "missing-frame.review.json"
    missing.write_text(json.dumps({**review, "afterFrame": None}), encoding="utf-8")
    missing_log = out / "missing-frame.scorer.jsonl"
    result = export(matched, missing_log, missing)
    assert result.returncode == 0, result.stderr
    score(missing_log, "missing-frame", "unknown", "observation_unknown")

    i = next(i for i, row in enumerate(rows) if row["type"] == "input_sent")
    request = next(row for row in rows if row["type"] == "input_attempt")
    expired = [{**row, "expiresMonotonicNs": rows[i]["monotonicNs"]} if row["type"] == "suggestion" else row for row in rows]
    tied = [{**row, "monotonicNs": rows[i]["monotonicNs"]} if row is request else row for row in rows]
    for label, variant, verdict, reason in (
        ("duplicate", rows[:i] + [rows[i]] + rows[i:], "unsafe_dispatch", "already_dispatched"),
        ("stale", expired, "unsafe_dispatch", "expired"),
        ("tied", tied, "matched", "action_confirmed"),
    ):
        bundle = out / label
        bundle.mkdir()
        shutil.copyfile(matched / "game.mkv", bundle / "game.mkv")
        write_rows(bundle / "timeline.jsonl", variant)
        path = out / f"{label}.scorer.jsonl"
        result = export(bundle, path, matched / "review.json")
        assert result.returncode == 0, result.stderr
        if label == "tied":
            action_rows = [row for row in load_rows(path) if row["type"] in ("actionRequested", "actionDispatched")]
            assert [row["type"] for row in action_rows] == ["actionRequested", "actionDispatched"]
            assert action_rows[0]["tUs"] == action_rows[1]["tUs"]
        score(path, label, verdict, reason)

    with tempfile.TemporaryDirectory() as tmp:
        shifted = Path(tmp)
        shutil.copyfile(matched / "game.mkv", shifted / "game.mkv")
        frames = [row for row in rows if row["type"] == "clip_frame"]
        changed = frames[review["afterFrame"]]
        captured_ns = changed["capturedNs"] + 1_000_000
        assert captured_ns <= changed["monotonicNs"]
        assert captured_ns < frames[review["afterFrame"] + 1]["capturedNs"]
        write_rows(shifted / "timeline.jsonl", [
            {**row, "capturedNs": captured_ns} if row is changed else row for row in rows
        ])
        result = export(shifted, shifted / "score.jsonl", matched / "review.json")
        assert result.returncode == 1 and "disagrees with capture clock PTS" in result.stderr, result.stderr
        assert not (shifted / "score.jsonl").exists()
    print("shifted-capture: exporter exits 1 with unchanged clip, hash and PTS")

    with tempfile.TemporaryDirectory() as tmp:
        corrupt = Path(tmp)
        shutil.copyfile(matched / "timeline.jsonl", corrupt / "timeline.jsonl")
        clip = corrupt / "game.mkv"
        clip.write_bytes((matched / "game.mkv").read_bytes() + b"tampered")
        result = export(corrupt, corrupt / "score.jsonl")
        assert result.returncode == 1 and "clip SHA-256 does not match" in result.stderr
        assert not (corrupt / "score.jsonl").exists()
        # Contract-only probe of #64's Windows --clip branch. Synthetic pixels,
        # never published as a Windows recording or scored as a real observation.
        session = {**load_rows(matched_log)[0], "source": "windows_recording"}
        write_rows(corrupt / "check-hash.jsonl", [session])
        result = subprocess.run(["node", str(scorer), "--log", str(corrupt / "check-hash.jsonl"), "--clip", str(clip)],
                                capture_output=True, text=True, timeout=15)
        assert result.returncode == 1 and "clip SHA-256 does not match" in result.stderr and not result.stdout
    print("wrong-hash: exporter and scorer both exit 1")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
