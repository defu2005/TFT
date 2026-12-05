"""One-case Windows BUY runner. It consumes, but does not define, Coach events."""

import argparse
import json
import math
import os
import re
import subprocess
import time
from pathlib import Path

from recorder import Recorder
from window_adapter import InputUncertain, WindowLost, WindowsWindow

ROOT = Path(__file__).resolve().parents[3]
PROTOCOL_REFERENCE = "0653c8c5f146bc27dc33bb01f7c95acaa72ba8a7"
READ_LIMIT = 64 * 1024
FRESH_MS = 250
SYNTHETIC_WINDOW = {"hwnd": 17, "pid": 25, "title": "TFT synthetic", "clientSize": [320, 180]}


class StopCase(Exception):
    """Stop this run without trying another operation."""


def integer(value):
    return type(value) is int and 0 <= value <= 2**53 - 1


def number(value):
    return type(value) in (int, float) and abs(value) <= 2**53 - 1 and math.isfinite(value)


def observed(field):
    return field.get("value") if isinstance(field, dict) and field.get("status") == "observed" else None


def source_point(at):
    if not isinstance(at, dict) or not integer(at.get("frame")) or not integer(at.get("pts")):
        return None
    point = {"frame": at["frame"], "pts": at["pts"]}
    base = at.get("timeBase")
    if isinstance(base, list) and len(base) == 2 and all(integer(x) and x > 0 for x in base):
        point["timeBase"] = base
    return point


def hud_fields(event):
    obs = event.get("observation")
    if event.get("source") != "screen" or not isinstance(obs, dict) or obs.get("source") != "screen":
        return None
    at = obs.get("at")
    if not isinstance(at, dict):
        return None
    captured = at.get("capturedAtMs")
    started = at.get("captureStartedAtMs")
    if (not integer(started) or not integer(captured)
            or started > captured or not integer(at.get("frame")) or not integer(at.get("pts"))):
        return None
    return obs, at


def capture_binding(event, at, config):
    geometry = event.get("geometry")
    stream = event.get("streamId")
    time_base = (source_point(at) or {}).get("timeBase")
    if not isinstance(geometry, dict) or not isinstance(stream, str) or not stream.strip() or not time_base:
        return None
    window, size, origin = (geometry.get(key) for key in ("window", "size", "origin"))
    if (not isinstance(window, dict)
            or any(not integer(window.get(key)) or not window[key] or window[key] != config.get(key)
                   for key in ("hwnd", "pid"))
            or not isinstance(window.get("title"), str) or window["title"] != config.get("title")
            or not isinstance(size, list) or len(size) != 2 or not all(map(integer, size))
            or size != config.get("clientSize")
            or not isinstance(origin, list) or len(origin) != 2
            or any(type(value) is not int or abs(value) > 2**31 - 1 for value in origin)):
        return None
    return stream, tuple(time_base), tuple(origin)


class Clock:
    def __init__(self):
        self.origin_ns = time.monotonic_ns()
        self.wall_ms = time.time_ns() / 1_000_000

    def wall_at(self, timestamp):
        return self.wall_ms + (timestamp - self.origin_ns) / 1_000_000

    def deadline(self, wall_ms):
        return self.origin_ns + int((wall_ms - self.wall_ms) * 1_000_000)


class Stream:
    def __init__(self, source):
        self.source = source

    def poll(self):
        events = []
        for _ in range(64):
            offset = self.source.tell()
            if os.fstat(self.source.fileno()).st_size < offset:
                raise StopCase("event_stream_truncated")
            line = self.source.readline(READ_LIMIT + 1)
            if len(line) > READ_LIMIT:
                raise StopCase("event_line_too_large")
            if not line.endswith(b"\n"):
                self.source.seek(offset)
                return events
            try:
                event = json.loads(line)
                if not isinstance(event, dict) or not isinstance(event.get("type"), str):
                    raise ValueError()
            except (ValueError, UnicodeError, RecursionError) as exc:
                raise StopCase("invalid_event_json") from exc
            events.append(event)
        raise StopCase("event_backlog")


class BuyCase:
    def __init__(self, config, clock, execute, log, directory):
        self.config = config
        self.clock = clock
        self.execute = execute
        self.log = log
        self.directory = directory
        self.hud = None
        self.latest_shop_version = 0
        self.withdrawn_frames = set()
        self.card = None
        self.binding = None
        self.sent_wall = None
        self.attempted = False
        self.feedback = False
        self.invalidated = False

    def read(self, batch):
        for event in batch:
            kind = event["type"]
            if kind == "hud":
                if self.card and self.sent_wall is None:
                    observation = hud_fields(event)
                    if (not observation or capture_binding(event, observation[1], self.config) != self.binding
                            or observation != hud_fields(self.hud)
                            or event.get("capturedShopVersion") != self.card["shopVersion"]):
                        raise StopCase("hud_changed_before_input")
                if self.sent_wall is not None:
                    self.observe_feedback(event)
                self.hud = event
            elif kind == "suggestion":
                if self.card is not None:
                    raise StopCase("duplicate_or_replacement_suggestion")
                self.accept(event)
            elif kind == "invalidate":
                frame = event.get("suggestionFrame")
                if not integer(frame):
                    raise StopCase("invalidate_identity_mismatch")
                self.withdrawn_frames.add(frame)
                if self.card is None:
                    self.hud = None
                    continue
                if (frame != self.card["frame"]
                        or event.get("stateRevision", self.card["stateRevision"]) != self.card["stateRevision"]):
                    raise StopCase("invalidate_identity_mismatch")
                reason = event.get("reason")
                reason = reason if isinstance(reason, str) and re.fullmatch(r"[a-z_]{1,60}", reason) else "unspecified"
                self.log("invalidate", reason=reason, suggestionId=self.card["suggestionId"],
                         coachAt=source_point(event.get("at")))
                if self.sent_wall is None:
                    raise StopCase("invalidated_before_input")
                if self.invalidated:
                    raise StopCase("duplicate_invalidate")
                if not integer(event.get("emittedAtMs")) or event["emittedAtMs"] <= self.sent_wall:
                    raise StopCase("invalidate_not_after_input")
                self.invalidated = True
            elif kind in ("suggestionRefresh", "abstain", "shopChange", "shopCovered",
                          "shopVisible", "contextTimeout", "contextObservation"):
                if self.card and self.sent_wall is None:
                    raise StopCase("card_or_context_changed_before_input")
                if self.card is None:
                    if kind == "suggestionRefresh":
                        raise StopCase("refresh_without_case_suggestion")
                    self.hud = None
                    version = event.get("shopVersion")
                    if integer(version):
                        self.latest_shop_version = max(self.latest_shop_version, version)

    def accept(self, event):
        slot = self.config["slot"]
        revision = self.config["stateRevision"]
        version = event.get("shopVersion")
        at = event.get("at")
        if not isinstance(at, dict):
            raise StopCase("suggestion_does_not_match_case")
        frame, pts = at.get("frame"), at.get("pts")
        if (event.get("action") != "buy" or type(event.get("slot")) is not int or event["slot"] != slot
                or not integer(event.get("stateRevision")) or event["stateRevision"] != revision
                or event.get("unitId") != self.config["unitId"] or not integer(event.get("goldCost"))
                or not integer(version) or not integer(frame) or not integer(pts)):
            raise StopCase("suggestion_does_not_match_case")
        if frame in self.withdrawn_frames or version < self.latest_shop_version:
            raise StopCase("withdrawn_or_old_shop_suggestion")
        emitted = event.get("emittedAtMs")
        start_media = event.get("emittedAtMediaMs")
        end_media = event.get("validUntilMediaMs")
        now = time.monotonic_ns()
        wall_now = self.clock.wall_at(now)
        if (not all(map(number, (emitted, start_media, end_media)))
                or not 0 < end_media - start_media <= FRESH_MS or not self.clock.wall_ms <= emitted <= wall_now):
            raise StopCase("suggestion_clock_or_ttl_invalid")
        hud = hud_fields(self.hud or {})
        if hud is None:
            raise StopCase("matching_screen_hud_required")
        if event.get("source") != "screen":
            raise StopCase("suggestion_screen_source_required")
        observation, captured = hud
        binding = capture_binding(self.hud, captured, self.config)
        if binding is None:
            raise StopCase("hud_capture_binding_mismatch")
        if capture_binding(event, at, self.config) != binding:
            raise StopCase("suggestion_capture_binding_mismatch")
        context = observation.get("context") or {}
        shop = observation.get("shop")
        selected = observed(shop[slot - 1]) if isinstance(shop, list) and len(shop) == 5 else None
        before_gold = observed(observation.get("gold"))
        price = event["goldCost"]
        if (captured["frame"] != frame or captured["pts"] != pts
                or not integer(self.hud.get("capturedShopVersion")) or self.hud["capturedShopVersion"] != version
                or captured["capturedAtMs"] > emitted
                or context.get("eligible") is not True or context.get("phase") != "planning"
                or context.get("view") != "self" or not integer(before_gold) or before_gold < price
                or not isinstance(selected, dict) or selected.get("kind") != "champion"
                or selected.get("id") != self.config["unitId"] or observed(selected.get("price")) != price):
            raise StopCase("hud_does_not_match_card")
        expires = min(emitted + end_media - start_media, captured["captureStartedAtMs"] + FRESH_MS)
        self.expires = self.clock.deadline(expires)
        self.check_deadline()
        self.before_gold = before_gold
        self.binding = binding
        coach_at = source_point({**captured, **at})
        producer_id = event.get("id") or event.get("suggestionId")
        suggestion_id = producer_id if isinstance(producer_id, str) and producer_id.strip() else f"{frame}:{revision}:{version}"
        self.card = {
            "suggestionId": suggestion_id, "coachAt": coach_at, "unitId": self.config["unitId"],
            "action": "buy", "slot": slot, "frame": frame, "pts": pts, "stateRevision": revision,
            "shopVersion": version, "goldCost": price, "expiresMonotonicNs": self.expires,
            "emittedAtMs": emitted, "capturedAtMs": captured["capturedAtMs"],
        }
        if isinstance(event.get("snapshotId"), str) and event["snapshotId"].strip():
            self.card["snapshotId"] = event["snapshotId"]
        self.directory.joinpath("card.json").write_text(json.dumps(self.card, indent=2) + "\n", encoding="utf-8")
        self.log("suggestion", **self.card)

    def check_deadline(self):
        now = time.monotonic_ns()
        if abs(self.clock.wall_at(now) - time.time_ns() / 1_000_000) > 30:
            raise StopCase("system_clock_adjusted")
        if now >= self.expires:
            raise StopCase("stale_suggestion")

    def dispatch(self, window, stream, recorder):
        if self.attempted:
            raise StopCase("input_already_attempted")
        if not recorder.has_preroll():
            raise StopCase("insufficient_preroll")
        # Drain again after logging and confirm expiry/foreground at the input boundary.
        self.read(stream.poll())
        self.check_deadline()
        bounds = window.check()
        if tuple(bounds[:2]) != self.binding[2]:
            raise StopCase("window_capture_origin_mismatch")
        identity = {"suggestionId": self.card["suggestionId"], "attemptId": "buy-1"}
        if not self.execute:
            self.log("input_skipped", **identity, reason="dry_run")
            return
        self.attempted = True
        self.log("input_attempt", **identity, action="buy", slot=self.card["slot"])
        window.buy(lambda: self.read(stream.poll()), self.check_deadline)
        self.sent_wall = self.clock.wall_at(time.monotonic_ns())
        self.log("input_sent", **identity, action="buy", slot=self.card["slot"])

    def observe_feedback(self, event):
        data = hud_fields(event)
        if self.feedback or data is None:
            return
        observation, at = data
        if capture_binding(event, at, self.config) != self.binding:
            return
        if (at["captureStartedAtMs"] <= self.sent_wall or at["frame"] <= self.card["frame"]
                or at["pts"] <= self.card["pts"] or at["capturedAtMs"] > self.clock.wall_at(time.monotonic_ns())):
            return
        gold = observed(observation.get("gold"))
        shop = observation.get("shop")
        entry = observed(shop[self.card["slot"] - 1]) if isinstance(shop, list) and len(shop) == 5 else None
        changed = isinstance(entry, dict) and (entry.get("kind") == "empty"
                  or entry.get("kind") == "champion" and isinstance(entry.get("id"), str)
                  and entry["id"] != self.config["unitId"])
        compatible = integer(gold) and gold == self.before_gold - self.card["goldCost"] and changed
        self.log("feedback_observed", suggestionId=self.card["suggestionId"], frame=at["frame"],
                 capturedAtMs=at["capturedAtMs"], slotChanged=changed, buyCompatible=compatible)
        self.feedback = compatible


def run_case(config, stream, window, recorder, clock, execute, log, ready):
    case = BuyCase(config, clock, execute, log, recorder.directory)
    stop_at = time.monotonic_ns() + 10_000_000_000
    armed = False
    while time.monotonic_ns() < stop_at:
        window.check()
        recorder.sample()
        if recorder.has_preroll() and not armed:
            armed = True
            log("armed")
            ready()
        case.read(stream.poll())
        if case.card and case.sent_wall is None:
            case.dispatch(window, stream, recorder)
            if not execute:
                outcome = "dry_run"
                break
            stop_at = time.monotonic_ns() + 2_000_000_000
        if case.feedback and case.invalidated:
            outcome = "input_feedback_and_invalidate_observed"
            break
        time.sleep(0.01)
    else:
        outcome = "feedback_or_invalidate_missing" if case.sent_wall is not None else "suggestion_timeout"
    until = time.monotonic_ns() + 600_000_000
    while time.monotonic_ns() < until:
        window.check()
        recorder.sample()
        time.sleep(0.01)
    return outcome


class SyntheticWindow:
    def check(self):
        return (0, 0, *SYNTHETIC_WINDOW["clientSize"])

    def capture(self):
        from PIL import Image, ImageDraw
        image = Image.new("RGB", (320, 180), "#132034")
        ImageDraw.Draw(image).text((20, 80), "SYNTHETIC DRY RUN", fill="white")
        return image

    def buy(self, *_):
        raise AssertionError("synthetic CLI must use dry-run")

    def close(self):
        pass


def synthetic_capture_fields():
    return {"source": "screen", "streamId": "isolated-synthetic",
            "geometry": {"window": {key: SYNTHETIC_WINDOW[key] for key in ("hwnd", "pid", "title")},
                         "size": SYNTHETIC_WINDOW["clientSize"], "origin": [0, 0]}}


def synthetic_event_stream(path, config, clock):
    emitted = int(clock.wall_at(time.monotonic_ns()))
    at = {"frame": 7, "pts": 2000, "timeBase": [1, 1000],
          "captureStartedAtMs": emitted - 10, "capturedAtMs": emitted - 5}
    observation = {"source": "screen", "at": at,
                   "context": {"eligible": True, "phase": "planning", "view": "self"},
                   "gold": {"status": "observed", "value": 10},
                   "shop": [None] * 5}
    observation["shop"][config["slot"] - 1] = {
        "status": "observed", "value": {"kind": "champion", "id": config["unitId"],
                                      "price": {"status": "observed", "value": 2}}}
    events = [
        {"type": "hud", **synthetic_capture_fields(), "observation": observation, "capturedShopVersion": 1},
        {"type": "suggestion", **synthetic_capture_fields(), "action": "buy", "slot": config["slot"], "unitId": config["unitId"],
         "stateRevision": config["stateRevision"], "snapshotId": "synthetic-hud-7", "shopVersion": 1,
         "at": at, "goldCost": 2,
         "emittedAtMs": emitted, "emittedAtMediaMs": 10, "validUntilMediaMs": 260},
    ]
    with path.open("ab") as handle:
        handle.write("".join(json.dumps(event) + "\n" for event in events).encode("utf-8"))


def load_config(file, synthetic):
    config = json.loads(file.read_text(encoding="utf-8"))
    if (not integer(config.get("slot")) or not 1 <= config["slot"] <= 5
            or not integer(config.get("stateRevision")) or not isinstance(config.get("unitId"), str)
            or not re.fullmatch(r"[A-Za-z0-9_]{1,80}", config["unitId"])):
        raise ValueError("config requires a BUY slot, stateRevision and unitId")
    if synthetic:
        config.update(SYNTHETIC_WINDOW)
    else:
        size, point = config.get("clientSize"), config.get("slotCenter")
        if (config.get("capture", "window") not in ("window", "screen")
                or not integer(config.get("hwnd")) or not config["hwnd"]
                or not integer(config.get("pid")) or not config["pid"]
                or not isinstance(config.get("title"), str) or "tft" not in config["title"].lower()
                or not isinstance(size, list) or len(size) != 2 or not all(map(integer, size))
                or not (0 < size[0] <= 3840 and 0 < size[1] <= 2160)
                or not isinstance(point, list) or len(point) != 2 or not all(map(integer, point))
                or any(p >= extent for p, extent in zip(point, size))):
            raise ValueError("config requires exact TFT HWND/PID/title, clientSize and slotCenter")
    return config


def renderer_evidence(path, card, log):
    if path is None or card is None:
        return
    try:
        with path.open("rb") as handle:
            raw = handle.read(4 * 1024 * 1024 + 1)
        if len(raw) > 4 * 1024 * 1024:
            raise ValueError()
        for line in raw.splitlines():
            event = json.loads(line)
            if (event.get("type") == "suggestionWritten" and event.get("action") == "buy"
                    and event.get("frame") == card["frame"] and event.get("pts") == card["pts"]
                    and event.get("stateRevision") == card["stateRevision"]):
                stamps = {key: event.get(key) for key in ("emittedAtMs", "receivedAtMs", "writtenAtMs")}
                if (all(map(integer, stamps.values())) and stamps["emittedAtMs"] == card["emittedAtMs"]
                        and stamps["emittedAtMs"] <= stamps["receivedAtMs"] <= stamps["writtenAtMs"]):
                    log("renderer_written", suggestionId=card["suggestionId"], **stamps)
                    return
    except (OSError, ValueError, AttributeError):
        pass
    log("renderer_evidence_unavailable", suggestionId=card["suggestionId"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True, help="new local directory outside this worktree")
    parser.add_argument("--renderer-timings", type=Path, help="optional local #62 renderer timings JSONL")
    parser.add_argument("--events", type=Path, help="empty, same-host Coach JSONL file for this run")
    parser.add_argument("--synthetic", action="store_true")
    parser.add_argument("--execute", action="store_true", help="enable one real BUY in an authorized practice window")
    parser.add_argument("--practice-confirmed", action="store_true", help="operator attests existing authorized practice session")
    parser.add_argument("--arm-delay", type=int, default=5, choices=range(0, 16))
    args = parser.parse_args()
    if args.execute and (args.synthetic or not args.practice_confirmed):
        parser.error("--execute requires --practice-confirmed and a Windows window")
    if args.synthetic == (args.events is not None):
        parser.error("select either --synthetic or --events")
    directory = args.out.resolve()
    if directory.is_relative_to(ROOT):
        parser.error("--out must be outside the repository")
    config = load_config(args.config, args.synthetic)
    sha = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip()
    dirty = bool(subprocess.check_output([
        "git", "-C", str(ROOT), "status", "--porcelain", "--", "test/harness/windows-buy-loop",
    ]).strip())
    directory.mkdir()
    path = directory / "synthetic-events.jsonl" if args.synthetic else args.events.resolve()
    if args.synthetic:
        path.touch(exist_ok=False)
    # A stale or parallel run cannot consume/reuse a previous producer stream.
    lock = path.with_name(path.name + ".buy-runner.lock")
    with (directory / "timeline.jsonl").open("x", encoding="utf-8") as log_file:
        live = "NOT_RUN"

        def log(kind, **fields):
            nonlocal live
            if kind == "input_sent":
                live = "INPUT_SENT"
            row = {"type": kind, "monotonicNs": time.monotonic_ns(), **fields}
            print(json.dumps(row), file=log_file, flush=True)

        log("run", runnerVersion=1, commitSha=sha, runnerDirty=dirty, coachReferenceSha=PROTOCOL_REFERENCE,
            mode="synthetic" if args.synthetic else "execute" if args.execute else "dry_run",
            live=live)
        recorder = None
        window = None
        lock_owned = False
        outcome = "runner_error"
        try:
            with lock.open("x"):
                lock_owned = True
            with path.open("rb") as feed:
                if os.fstat(feed.fileno()).st_size:
                    raise StopCase("event_stream_must_start_empty")
                delay = 0 if args.synthetic else args.arm_delay
                print(f"Keep the selected window in focus. Arming in {delay}s.", flush=True)
                time.sleep(delay)
                window = SyntheticWindow() if args.synthetic else WindowsWindow(config)
                clock = Clock()
                log("clock_anchor", wallMs=clock.wall_ms, anchorMonotonicNs=clock.origin_ns)
                recorder = Recorder(directory, window, log)

                def ready():
                    print("ARMED", flush=True)
                    if args.synthetic:
                        synthetic_event_stream(path, config, clock)

                outcome = run_case(config, Stream(feed), window, recorder, clock, args.execute, log, ready)
        except InputUncertain as exc:
            live = "INPUT_UNCERTAIN"
            outcome = str(exc)
        except WindowLost as exc:
            outcome = str(exc)
            log("capture_lost", reason=outcome)
        except StopCase as exc:
            outcome = str(exc)
        except (Exception, KeyboardInterrupt) as exc:
            outcome = "runner_error" if not isinstance(exc, KeyboardInterrupt) else "interrupted"
            log("error", category=type(exc).__name__)
        finally:
            if window is not None:
                try:
                    window.close()
                except Exception:
                    log("error", category="window_cleanup")
            if lock_owned:
                lock.unlink(missing_ok=True)
            if recorder is not None:
                try:
                    recorder.finish()
                except RuntimeError as exc:
                    log("clip_error", reason=str(exc))
                    outcome += "_clip_failed"
            card_path = directory / "card.json"
            card = json.loads(card_path.read_text(encoding="utf-8")) if card_path.is_file() else None
            renderer_evidence(args.renderer_timings, card, log)
            log("outcome", outcome=outcome, live=live, suggestionId=card["suggestionId"] if card else None)
    print(outcome)
    return 0 if outcome in ("dry_run", "input_feedback_and_invalidate_observed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
