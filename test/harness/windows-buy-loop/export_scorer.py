"""Export one finalized BUY bundle for the #64 scorer."""

import argparse
from bisect import bisect_right
import json
from pathlib import Path
import subprocess

from recorder import CLIP_TIME_BASE, capture_pts, clip_sha256


def require(condition, message):
    if not condition:
        raise ValueError(message)


def uint(value):
    return type(value) is int and 0 <= value <= 2**53 - 1


def nanoseconds(value):
    return type(value) is int and value >= 0


def named(value):
    return isinstance(value, str) and bool(value.strip())


def load_timeline(bundle):
    rows = [json.loads(line) for line in (bundle / "timeline.jsonl").read_text(encoding="utf-8").splitlines()]
    require(rows and all(isinstance(row, dict) for row in rows) and rows[0].get("type") == "run",
            "timeline needs a run header")
    times = [row.get("monotonicNs") for row in rows]
    require(all(map(nanoseconds, times)) and times == sorted(times), "timeline monotonicNs must be ordered integers")
    require(rows[-1].get("type") == "outcome", "timeline needs a final outcome")
    return rows


def clip_frames(bundle, rows):
    clips = [row for row in rows if row.get("type") == "clip_written"]
    require(len(clips) == 1 and clips[0].get("file") == "game.mkv" and clips[0].get("timeBase") == list(CLIP_TIME_BASE),
            "expected a finalized game.mkv with a 1/1000 time base")
    clip = bundle / "game.mkv"
    digest = clip_sha256(clip)
    require(digest == clips[0].get("clipSha256"), "clip SHA-256 does not match finalized timeline")
    frames = [row for row in rows if row.get("type") == "clip_frame"]
    captured = [row.get("capturedNs") for row in frames]
    pts = [row.get("clipPtsMs") for row in frames]
    require(frames and len(frames) == clips[0].get("frames") and all(map(nanoseconds, captured)) and all(map(uint, pts))
            and captured == sorted(set(captured)) and pts == sorted(set(pts))
            and all(rows[0]["monotonicNs"] <= stamp <= row["monotonicNs"] for stamp, row in zip(captured, frames)),
            "invalid frame index or timestamps in the clip timeline")
    first_captured_ns = captured[0]
    for frame, (stamp, recorded_pts) in enumerate(zip(captured, pts)):
        expected_pts = capture_pts(stamp, first_captured_ns)
        require(recorded_pts == expected_pts,
                f"frame {frame}: clipPtsMs {recorded_pts} disagrees with capture clock PTS {expected_pts}")
    probe = subprocess.run([
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=time_base:frame=best_effort_timestamp", "-of", "json", str(clip),
    ], check=True, capture_output=True, text=True, timeout=60)
    media = json.loads(probe.stdout)
    require(len(media["streams"]) == 1 and media["streams"][0].get("time_base") == "{}/{}".format(*CLIP_TIME_BASE)
            and [frame.get("best_effort_timestamp") for frame in media["frames"]] == pts,
            "FFprobe frame/PTS disagree with the clip timeline")
    return digest, frames, captured


def export(bundle, review=None):
    rows = load_timeline(bundle)
    digest, frames, captured = clip_frames(bundle, rows)
    run = rows[0]
    origin = run["monotonicNs"]

    def us(ns):
        require(nanoseconds(ns) and ns >= origin, "timestamp precedes run clock")
        relative = (ns - origin) // 1_000
        require(uint(relative), "relative microseconds exceed JSON safe integer range")
        return relative

    def frame_at(index):
        return {"frame": index, "pts": frames[index]["clipPtsMs"]}

    def preceding(ns):
        index = bisect_right(captured, ns) - 1
        require(index >= 0, "suggestion has no preceding clip frame")
        return frame_at(index)

    mode = run.get("mode")
    require(named(run.get("commitSha")), "timeline lacks runner commit SHA")
    require(mode in ("synthetic", "synthetic_controlled", "dry_run", "execute"), "unknown runner mode")
    source = "synthetic" if mode.startswith("synthetic") else "windows_recording"
    session = {
        "type": "session", "schemaVersion": "tft.simulator.replay.v1",
        "sessionId": f'{run["commitSha"][:12]}-{origin}', "source": source, "clock": "monotonic_us",
        "timeBase": list(CLIP_TIME_BASE), "observationWindowUs": 2_000_000, "clipSha256": digest,
        "runnerCommitSha": run["commitSha"], "runnerDirty": run.get("runnerDirty"),
        "runnerMode": mode, "live": rows[-1].get("live", "NOT_RUN"),
    }
    result = [session]
    cards, attempts, dispatched = {}, {}, {}
    capture_ready = False
    for row in rows:
        kind = row.get("type")
        ns = row["monotonicNs"]
        timing = {"tUs": us(ns)}
        suggestion = row.get("suggestionId")
        if kind == "clip_frame" and not capture_ready:
            capture_ready = True
            result.append({"type": "capture", "status": "ready", **timing})
        elif kind == "capture_lost":
            result.append({"type": "capture", "status": "lost", **timing})
        elif kind == "suggestion":
            action = {"kind": "buy", "unitId": row.get("unitId"), "slot": row.get("slot")}
            require(named(suggestion) and row.get("action") == "buy" and named(action["unitId"])
                    and uint(action["slot"]) and 1 <= action["slot"] <= 5, "invalid BUY card identity")
            card = {"type": "suggestion", "id": suggestion, "at": preceding(ns),
                    "stateRevision": row["stateRevision"], "deadlineUs": us(row["expiresMonotonicNs"]),
                    "action": action, **timing}
            if row.get("coachAt"):
                card["coachAt"] = row["coachAt"]
            if row.get("snapshotId"):
                card["snapshotId"] = row["snapshotId"]
            cards.setdefault(suggestion, card)
            result.append(card)
        elif kind in ("input_attempt", "input_skipped"):
            attempt = row.get("attemptId")
            require(named(attempt) and attempt not in attempts and suggestion in cards,
                    "request needs a unique attemptId and an earlier suggestion")
            attempts[attempt] = (suggestion, kind)
            result.append({"type": "actionRequested", "attemptId": attempt, "suggestionId": suggestion,
                           "action": cards[suggestion]["action"], **timing})
        elif kind == "input_sent":
            attempt = row.get("attemptId")
            require(mode in ("execute", "synthetic_controlled")
                    and attempts.get(attempt) == (suggestion, "input_attempt"),
                    "dispatch requires an execute-mode input_attempt for this suggestion")
            # Pass all dispatches through in file order so the scorer can find duplicates.
            dispatched.setdefault(attempt, (ns, suggestion))
            result.append({"type": "actionDispatched", "attemptId": attempt, **timing})
        elif kind == "invalidate" and suggestion in cards:
            invalidation = {"type": "invalidate", "suggestionId": suggestion, "reason": row["reason"], **timing}
            if row.get("coachAt"):
                invalidation["coachAt"] = row["coachAt"]
            result.append(invalidation)

    if review is not None:
        require(isinstance(review, dict) and review.get("attemptId") in dispatched,
                "review must name a dispatched attempt")
        require(review.get("clipSha256") == digest, "review SHA-256 does not match the finalized clip")
    for attempt, (sent, suggestion) in dispatched.items():
        # HUD heuristics from the runner do not certify a BUY. Require a review of both clip frames.
        observation = {"type": "actionObserved", "attemptId": attempt, "status": "unknown",
                       "tUs": us(rows[-1]["monotonicNs"])}
        if review is not None and review["attemptId"] == attempt:
            before, after = review.get("beforeFrame"), review.get("afterFrame")
            evidence = "simulator_event" if source == "synthetic" else "clip_review"
            action = review.get("action")
            # Check chronology in raw monotonic ns. The scorer also needs the
            # after-frame to be strictly later after conversion to whole us.
            if (uint(before) and uint(after) and cards[suggestion]["at"]["frame"] <= before < after < len(frames)
                    and captured[before] <= sent < captured[after]
                    and us(sent) < us(captured[after])
                    and review.get("evidence") == evidence
                    and isinstance(action, dict) and action.get("kind") == "buy"
                    and named(action.get("unitId")) and uint(action.get("slot")) and 1 <= action["slot"] <= 5):
                observation.update(status="confirmed", evidence=evidence,
                                   action={key: action[key] for key in ("kind", "unitId", "slot")},
                                   before={**frame_at(before), "capturedUs": us(captured[before])},
                                   after={**frame_at(after), "capturedUs": us(captured[after])})
        result.append(observation)

    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--review", type=Path)
    args = parser.parse_args()
    try:
        review = json.loads(args.review.read_text(encoding="utf-8")) if args.review else None
        result = export(args.bundle, review)
        with args.out.open("x", encoding="utf-8") as handle:
            for row in result:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"BUY scorer export: {exc}\n")


if __name__ == "__main__":
    main()
