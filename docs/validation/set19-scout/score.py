"""Score frozen scout observations and a separate paced synthetic scenario."""
import argparse
from bisect import bisect_right
from collections import Counter
import json
from math import ceil
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def metrics(values):
    values = sorted(values)
    return {"samples": len(values),
            **{key: round(values[ceil(len(values) * quantile) - 1], 3) if values else None
               for key, quantile in [("p50Ms", .50), ("p95Ms", .95)]}}


def reading(value, evidence, *, status=None, reason=None):
    return {"status": status or ("observed" if value is not None else "untested"),
            "value": value, "evidence_ids": [evidence], "reason": reason or (None if value is not None else "Not labelled")}


def schema_fixture(labels):
    rows, evidence = [], []
    for i, row in enumerate(labels["labels"]):
        ev = f"frame-{row['frame']:04d}"
        at = {k: row[k] for k in ("frame", "pts")}
        evidence.append({"id": ev, "kind": "frame", "at": at, "sha256": row["image_sha256"],
                         "asset": f"scout-verified/extract-{i:04d}.png"})
        roster = None
        if unit := row["unit"]:
            position = {k: unit[k] for k in ("row", "col")}
            position.update(zone="board", calibration_id="un33d-blue-rot180")
            champion = {"track_id": f"{ev}-gragas", "kind": reading("champion", ev),
                        "identity": reading({"id": unit["id"], "display_name": None}, ev), "position": reading(position, ev),
                        "stars": reading(None, ev), "items": reading(None, ev)}
            roster = {"owner_id": reading(row["owner"], ev), "units": [champion], "enumeration": "partial"}
        view = {"transition": "loading", "scouting": "scout", "occluded": "self", "self": "self"}[row["view"]]
        unknown = reading(None, ev)
        rows.append({"id": ev, "at": at, "view": reading(view, ev), "stage": reading(4, ev), "round": reading(3, ev),
                     "phase": unknown, "timer_s": unknown,
                     "self": {**{k: unknown for k in ("gold", "hp", "level", "xp", "bench", "traits", "augments")},
                              "board": reading(None, ev, status="obscured", reason="Sell panel and drag in progress")
                              if row["view"] == "occluded" else unknown, "shop": [unknown] * 5},
                     "opponent_board": reading(roster, ev)})
    evidence.extend([
        {"id": "public-vod", "kind": "reference", "locator": labels["source"]["vod_url"], "sha256": None},
        {"id": "patch", "kind": "reference",
         "locator": "https://teamfighttactics.leagueoflegends.com/en-us/news/game-updates/teamfight-tactics-patch-19-1/",
         "sha256": None},
    ])
    source = {**labels["source"], "vod_id": "twitch/2946880569", "vod_anchor": None,
              "core": {"start_frame": 0, "end_frame_exclusive": labels["source"]["frame_count"]}}
    return {"schema_version": "tft.vod.input.v1", "data_kind": "vod", "source": source,
            "producer": {"name": "manual-scout-review", "version": "1", "method": "manual"},
            "match": {"id": "un33d-twitch-2946880569-game2", "pov_player_id": "self",
                      "set": reading("19", "public-vod", status="inferred", reason="Visible traits and release date"),
                      "patch": reading("19.1", "patch", status="inferred", reason="VOD date and patch notes")},
            "evidence": evidence, "snapshots": rows, "events": []}


def validate_schema(labels, boards):
    from jsonschema import Draft202012Validator
    schema = json.loads((ROOT / "schemas/tft.vod.input.v1.schema.json").read_text())
    scope = {**schema, "$id": "urn:tft:scout-validation", "$ref": "#/$defs/roster",
             "required": [], "additionalProperties": True}
    Draft202012Validator(schema).validate(schema_fixture(labels))
    validator = Draft202012Validator(scope)
    for row in boards:
        board = row.get("boardObservation") or {}
        for reading in (board.get("opponent_board"), board.get("self", {}).get("board")):
            if reading and reading["value"] is not None:
                validator.validate(reading["value"])


def score(log, mode, *, validate=False):
    records = [json.loads(line) for line in log.read_text().splitlines()]
    boards = [row for row in records if row["type"] == "boardObservation"]
    contexts = {row["frame"]: row for row in records if row["type"] == "contextObservation"}
    moves = [row for row in records if row["type"] == "scoutMove"]
    suggestions = [row for row in records if row["type"] == "suggestion"]
    positions = [row for row in suggestions if row["action"] == "position"]
    ocr = [row for row in records if row["type"] in {"hud", "staleOcrDropped"}]
    assert all(row["contextAt"]["phase"] == "planning" and row["contextAt"]["view"] == "self"
               and row["contextAt"]["eligible"] for row in suggestions)
    timeline = sorted(contexts.values(), key=lambda row: row["mediaTimeMs"])
    deadlines = [row["mediaTimeMs"] for row in timeline]
    for row in suggestions:
        index = bisect_right(deadlines, row["emittedAtMediaMs"] + .001) - 1
        assert index >= 0 and timeline[index]["eligible"]
    result = {"mode": mode, "boardSamples": len(boards), "scoutRevisions": len(moves),
              "suggestions": dict(Counter(row["action"] for row in suggestions)),
              "boardOutcomes": dict(Counter(row["reason"] for row in boards)),
              "ocrSamples": len(ocr), "ocrSkipped": ceil(len(contexts) / 6) - len(ocr),
              "ocrGuardDrops": dict(Counter(row["reason"] for row in records
                                            if row["type"] in {"staleOcrDropped", "ocrDecisionDropped"})),
              "positionChecks": dict(Counter(row["reason"] for row in records if row["type"] == "positioningCheck")),
              "wrongContextSuggestions": 0}
    labels = json.loads((HERE / "un33d-repeat.json").read_text())
    if validate:
        validate_schema(labels, boards)
    if mode == "real":
        by_frame = {row["frame"]: row for row in boards}
        assert len(by_frame) == labels["source"]["frame_count"]
        assert len(moves) == labels["expected_confirmed_moves"] and not positions
        hits, negative, delays = 0, 0, []
        for label in labels["labels"]:
            sample = by_frame[label["frame"]]
            assert sample["pts"] == label["pts"]
            prediction = sample.get("boardObservation") or {}
            context = contexts[label["frame"]]
            assert not context["eligible"]
            if label["view"] == "scouting":
                assert context["view"] == "scouting"
            if expected := label["unit"]:
                assert prediction["owner"] == label["owner"]
                roster = prediction["opponent_board"]["value"]
                assert any(unit["identity"]["value"]["id"] == expected["id"] and
                           all(unit["position"]["value"][k] == expected[k] for k in ("row", "col"))
                           for unit in roster["units"])
                hits += 1
                delays.append(sample["emittedAtMediaMs"] - sample["mediaTimeMs"])
            else:
                assert "opponent_board" not in prediction
                assert not (prediction.get("self", {}).get("board") or {}).get("value")
                negative += 1
        result.update(ownerHits=hits, championHits=hits, tileHits=hits, negativePoints=negative,
                      observedBoardLatency=metrics(delays), moveLatency=metrics([]), suggestionLatency=metrics([]))
    else:
        assert len(contexts) == 444 and len(boards) == 444
        assert len(moves) == len(positions) == 1
        assert sum(row["action"] == "roll" for row in suggestions) <= 1
        self_periods = [(0, 48), (96, 132), (192, 228), (270, 342), (378, 414)]
        for row in suggestions:
            emitted_frame = timeline[bisect_right(deadlines, row["emittedAtMediaMs"] + .001) - 1]["frame"]
            assert any(start <= emitted_frame < end for start, end in self_periods)
        assert moves[0]["frame"] == 228
        move, = moves[0]["moves"]
        assert move["owner"] == "opponent-fixture" and move["id"] == "varus"
        assert (move["from"]["row"], move["from"]["col"], move["to"]["row"], move["to"]["col"]) == (0, 1, 0, 5)
        assert move["beforeAt"]["frame"] == 191 and move["afterAt"]["frame"] == 228
        row = positions[0]
        assert 270 <= row["at"]["frame"] < 342
        assert row["unitId"] == "galio" and row["opponentId"] == "opponent-fixture"
        assert (row["from"]["row"], row["from"]["col"], row["to"]["row"], row["to"]["col"]) == (3, 4, 3, 3)
        assert row["condition"] == "if_facing_scouted_opponent" and row["scoutEvidence"] == move
        opened = next(ctx for frame, ctx in sorted(contexts.items()) if frame >= 270 and ctx["eligible"])
        result.update(moveLatency=metrics([moves[0]["emittedAtMediaMs"] - contexts[228]["mediaTimeMs"]]),
                      suggestionLatency=metrics([row["emittedAtMediaMs"] - opened["mediaTimeMs"]]),
                      returnFrame=270, guardOpenFrame=opened["frame"], suggestionAt=row["at"])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("real", "smoke"))
    parser.add_argument("trace", type=Path)
    parser.add_argument("--schema", action="store_true", help="also validate rosters with jsonschema")
    args = parser.parse_args()
    print(json.dumps(score(args.trace, args.mode, validate=args.schema), indent=2))


if __name__ == "__main__":
    main()
