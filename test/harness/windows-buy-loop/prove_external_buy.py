"""Replay an acknowledged producer checkpoint through an isolated BUY model."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import shutil
import subprocess
import time
from types import SimpleNamespace

from PIL import Image, ImageDraw

from prove_scorer import export, load_rows, write_rows
from recorder import Recorder, clip_sha256
from run import BuyCase, ROOT, StopCase, integer, observed, source_point

HERE = Path(__file__).resolve().parent
GEOMETRY = json.loads((HERE / "external-buy-fixture.json").read_text(encoding="utf-8"))["geometry"]
PRODUCER_PIN = "f70c4f61995e94f7b97f17e605ddc12696d522c2"
SCORER_PIN = "add2b7e9f309be255c6e2ee3725e038f0c889aa4"


def head(root):
    return subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()


def require(condition, reason):
    if not condition:
        raise StopCase(reason)


def acknowledged_buy(rows, ack, replay_ms):
    require([row.get("type") for row in rows] == ["hud", "suggestion"], "not_one_open_card")
    hud, card = rows
    obs = hud["observation"]
    require(hud.get("source") == card.get("source") == obs.get("source") == "replay",
            "replay_provenance_required")
    require(hud.get("geometry") == card.get("geometry") == GEOMETRY, "wrong_fake_window")
    source_at = source_point(obs["at"])
    require(source_at is not None and source_at.get("timeBase") is not None
            and not ({"captureStartedAtMs", "capturedAtMs"} & obs["at"].keys())
            and source_at == source_point(card["at"]) and bool(hud.get("streamId"))
            and hud["streamId"] == card.get("streamId")
            and hud["capturedShopVersion"] == card["shopVersion"], "capture_identity_mismatch")
    require(card.get("action") == "buy" and integer(card.get("slot")) and 1 <= card["slot"] <= 5
            and integer(card.get("stateRevision")) and integer(card.get("goldCost")), "invalid_buy")
    context = obs["context"]
    offer = observed(obs["shop"][card["slot"] - 1])
    gold = observed(obs["gold"])
    require(context["phase"] == "planning" and context["view"] == "self" and context["eligible"] is True
            and source_point(context["at"]) == {key: source_at[key] for key in ("frame", "pts")}
            and isinstance(offer, dict) and offer["kind"] == "champion" and offer["id"] == card["unitId"]
            and observed(offer["price"]) == card["goldCost"] and integer(gold) and gold >= card["goldCost"],
            "hud_does_not_match_buy")
    emitted, received, written = (ack.get(key) for key in ("emittedAtMs", "receivedAtMs", "writtenAtMs"))
    require(ack.get("type") == "suggestionWritten" and ack.get("action") == card["action"]
            and ack.get("frame") == source_at["frame"] and ack.get("pts") == source_at["pts"]
            and ack.get("stateRevision") == card["stateRevision"] and emitted == card["emittedAtMs"]
            and all(map(integer, (emitted, received, written))) and emitted <= received <= written <= replay_ms,
            "renderer_ack_mismatch")
    ttl = card["validUntilMediaMs"] - card["emittedAtMediaMs"]
    require(0 < ttl <= 250 and replay_ms < emitted + ttl, "stale_suggestion")
    return card, gold, emitted + ttl - replay_ms


class FakePurchase:
    def __init__(self, card, gold):
        self.card = card
        self.gold = gold
        self.dispatches = 0
        self.frames = []

    def capture(self):
        image = Image.new("RGB", tuple(GEOMETRY["size"]), "#17283a")
        occupied = self.dispatches == 0
        state = (self.card["unitId"] if occupied else None, self.gold)
        self.frames.append(state)
        draw = ImageDraw.Draw(image)
        draw.text((20, 45), "SYNTHETIC BUY MODEL", fill="white")
        draw.text((20, 85), f"Slot {self.card['slot']}: {state[0] or 'EMPTY'} | {state[1]}g", fill="white")
        return image

    def buy(self):
        require(self.dispatches == 0, "duplicate_fake_dispatch")
        self.dispatches += 1
        self.gold -= self.card["goldCost"]


def bundle(directory, rows, ack, replay_ms, execute, manifest):
    directory.mkdir()
    timeline = []

    def log(kind, **fields):
        timeline.append({"type": kind, "monotonicNs": time.monotonic_ns(), **fields})

    log("run", commitSha=manifest["runnerSha"], runnerDirty=manifest["runnerDirty"],
        producerSha=manifest["producerSha"], live="NOT_RUN",
        inputSource="replay", mode="synthetic_controlled" if execute else "synthetic")
    log("armed", clock="ack_checkpoint")
    try:
        card, gold, remaining_ms = acknowledged_buy(rows, ack, replay_ms)
    except StopCase as exc:
        log("outcome", outcome=str(exc), live="NOT_RUN")
        write_rows(directory / "timeline.jsonl", timeline)
        assert not any(row["type"] in ("suggestion", "input_skipped", "input_attempt", "input_sent") for row in timeline)
        return str(exc)

    model = FakePurchase(card, gold)
    recorder = Recorder(directory, model, log)
    recorder.sample()
    # Replay time is rebased only for the synthetic scorer. The original
    # producer timestamps stay in the checkpoint and renderer event.
    deadline = time.monotonic_ns() + int(remaining_ms * 1_000_000)
    card_id = f'{card["streamId"]}:{card["at"]["frame"]}:{card["stateRevision"]}'
    action = {"kind": "buy", "unitId": card["unitId"], "slot": card["slot"]}
    log("renderer_written", suggestionId=card_id, upstream=ack)
    log("suggestion", suggestionId=card_id, stateRevision=card["stateRevision"], snapshotId=card["snapshotId"],
        coachAt=source_point(card["at"]), action="buy", unitId=action["unitId"], slot=action["slot"],
        expiresMonotonicNs=deadline)
    identity = {"suggestionId": card_id, "attemptId": "synthetic-buy-1"}
    require(time.monotonic_ns() < deadline, "stale_suggestion")
    if execute:
        log("input_attempt", **identity)
        model.buy()
        log("input_sent", **identity, inputSource="synthetic_model")
    else:
        log("input_skipped", **identity, reason="dry_run")
    while len(model.frames) < 2:
        time.sleep(0.01)
        recorder.sample()
    recorder.finish()
    outcome = "synthetic_buy" if execute else "dry_run"
    log("outcome", outcome=outcome, live="NOT_RUN")
    assert model.dispatches == int(execute)
    assert sum(row["type"] == "input_sent" for row in timeline) == int(execute)
    write_rows(directory / "timeline.jsonl", timeline)
    if execute:
        assert model.frames == [(card["unitId"], gold), (None, gold - card["goldCost"])]
        review = {**identity, "clipSha256": clip_sha256(directory / "game.mkv"),
                  "beforeFrame": 0, "afterFrame": 1, "evidence": "simulator_event", "action": action}
        (directory / "review.json").write_text(json.dumps(review, indent=2) + "\n", encoding="utf-8")
    return outcome


def prove_real_rejection(directory, rows, replay_ms):
    directory.mkdir()
    _, card = rows
    config = {**GEOMETRY["window"], "clientSize": GEOMETRY["size"],
              **{key: card[key] for key in ("slot", "stateRevision", "unitId")}}
    clock = SimpleNamespace(wall_ms=card["emittedAtMs"], wall_at=lambda _: replay_ms)
    logs = []
    case = BuyCase(config, clock, False, lambda kind, **_: logs.append(kind), directory)
    try:
        case.read(rows)
    except StopCase as exc:
        assert str(exc) == "matching_screen_hud_required", str(exc)
        assert case.card is None and not case.attempted and not logs and not (directory / "card.json").exists()
        (directory / "outcome.json").write_text(json.dumps({
            "source": "replay", "outcome": str(exc), "live": "NOT_RUN",
        }) + "\n", encoding="utf-8")
        print(f"real-gate: {exc}, 0 attempts")
    else:
        raise AssertionError("production gate accepted a replay checkpoint")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", type=Path, required=True, help="directory with producer JSONL, ack and manifest")
    parser.add_argument("--scorer-root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    out = args.out.resolve()
    require(not out.is_relative_to(ROOT), "proof_output_must_be_outside_repo")
    assert head(args.scorer_root) == SCORER_PIN
    assert not subprocess.check_output([
        "git", "-C", str(args.scorer_root), "status", "--porcelain", "--",
        "scripts/score-set19-simulator.js", "src/replay/simulatorReplay.js",
    ], text=True), "scorer source must be clean"
    checkpoint = args.checkpoint
    provenance = json.loads((checkpoint / "manifest.json").read_text(encoding="utf-8"))
    assert provenance == {"schemaVersion": "tft.buy.producer-checkpoint.v1", "source": "replay",
                          "captureSource": "synthetic", "live": "NOT_RUN", "producerSha": PRODUCER_PIN,
                          "checkpoint": "renderer_ack_open"}
    dirty = bool(subprocess.check_output(["git", "-C", str(ROOT), "status", "--porcelain"], text=True).strip())
    manifest = {**provenance, "runnerSha": head(ROOT), "runnerDirty": dirty, "scorerSha": SCORER_PIN}
    rows = load_rows(checkpoint / "events.jsonl")
    ack, = load_rows(checkpoint / "renderer.jsonl")
    replay_ms = ack["writtenAtMs"]
    acknowledged_buy(rows, ack, replay_ms)
    out.mkdir()
    for path in ("events.jsonl", "renderer.jsonl"):
        shutil.copyfile(checkpoint / path, out / path)
    manifest["inputsSha256"] = {name: clip_sha256(out / name) for name in ("events.jsonl", "renderer.jsonl")}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    prove_real_rejection(out / "real-gate", rows, replay_ms)
    assert bundle(out / "dry-run", rows, ack, replay_ms, False, manifest) == "dry_run"
    assert bundle(out / "controlled", rows, ack, replay_ms, True, manifest) == "synthetic_buy"
    wrong = deepcopy(rows)
    for event in wrong:
        event["geometry"]["window"]["hwnd"] += 1
    withdrawal = {"type": "invalidate", "source": "replay", "suggestionFrame": rows[1]["at"]["frame"]}
    card = rows[1]
    deadline_ms = card["emittedAtMs"] + card["validUntilMediaMs"] - card["emittedAtMediaMs"]
    for name, feed, timing, now, expected in (
        ("stale", rows, ack, deadline_ms, "stale_suggestion"),
        ("duplicate", [*rows, rows[1]], ack, replay_ms, "not_one_open_card"),
        ("wrong-window", wrong, ack, replay_ms, "wrong_fake_window"),
        ("withdrawn", [*rows, withdrawal], ack, replay_ms, "not_one_open_card"),
        ("wrong-ack", rows, {**ack, "stateRevision": ack["stateRevision"] + 1}, replay_ms, "renderer_ack_mismatch"),
    ):
        assert bundle(out / name, feed, timing, now, True, manifest) == expected
        print(f"{name}: {expected}, 0 dispatches")

    scorer = args.scorer_root / "scripts/score-set19-simulator.js"
    controlled = out / "controlled"
    missing = out / "missing-frame.review.json"
    complete = json.loads((controlled / "review.json").read_text(encoding="utf-8"))
    missing.write_text(json.dumps({**complete, "afterFrame": None}) + "\n", encoding="utf-8")
    for name, case, review, expected, reason, count in (
        ("dry-run", out / "dry-run", None, "not_dispatched", "dispatch_missing", 0),
        ("controlled", controlled, controlled / "review.json", "matched", "action_confirmed", 1),
        ("missing-frame", controlled, missing, "unknown", "observation_unknown", 1),
    ):
        score_input = out / f"{name}.scorer.jsonl"
        result = export(case, score_input, review)
        assert result.returncode == 0, result.stderr
        session, *events = load_rows(score_input)
        assert session["source"] == "synthetic" and session["live"] == "NOT_RUN"
        assert sum(row["type"] == "actionDispatched" for row in events) == count
        if name == "dry-run":
            assert not any(row["type"] == "actionObserved" for row in events)
        scored = subprocess.check_output(["node", str(scorer), "--log", str(score_input)], text=True, timeout=15)
        (out / f"{name}.verdict.jsonl").write_text(scored, encoding="utf-8")
        row, = map(json.loads, scored.splitlines())
        assert (row["verdict"], row["reason"]) == (expected, reason), row
        print(f"{name}: {expected} / {reason}, {count} dispatches")


if __name__ == "__main__":
    main()
