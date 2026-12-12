"""Invented data only. No log paths, recorded frames or label files."""
from itertools import product
import hashlib
import json
import math

import pytest

from runner_recovery_alignment import align_synthetic
from runner_recovery_metrics import evaluate_recovery_rows, evaluate_recovery_stream


def encode(value):
    return json.dumps(value, separators=(",", ":")).encode() + b"\n"


def lines(records):
    return b"".join(x + b"\n" if isinstance(x, bytes) else encode(x) for x in records)


def sha(data):
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def ev(frame, t, **extra):
    return dict(frame=frame, captureMonotonicSeconds=t, **extra)


def pic(frame, t, **extra):
    return dict(frame=frame, capturedMonotonicSeconds=t, **extra)


def bundle(row=12, run="sim-a", events=None, video=None, labels=None, gaps=None):
    parts = {
        "runner/events.jsonl": lines([ev(22, 7.25)] if events is None else events),
        "video-frames.jsonl": lines([pic(44, 7.25)] if video is None else video),
        "labels.json": encode({f"{row}:0": "chuan_bi"} if labels is None else labels),
    }
    if gaps is not None:
        parts["gaps.json"] = encode(gaps)
    return row, run, parts


def pack(*bundles):
    rows, sources = [], {}
    for row, run, parts in bundles:
        rows.append(dict(row=row, run=run, sha256_lf={k: sha(v) for k, v in parts.items()}))
        sources.update({f"{run}/{k}": v for k, v in parts.items()})
    manifest = encode(dict(schema="tft.synthetic.alignment.v1", rows=rows))
    return manifest, sha(manifest), sources


def check(*bundles):
    return align_synthetic(*pack(*bundles))


def test_physical_index_not_encoded_frame_or_write_clock_and_scorer_compatibility():
    events = [ev(12, 3.0), ev(31, 4.0), ev(43, 5.0)]
    video = [pic(0, 3.0, monotonicSeconds=4.0),
             dict(event="held_video_frame", fromFrame=1, untilFrame=4),
             pic(4, 4.0, monotonicSeconds=5.0, videoSeconds=1),
             dict(event="video_capture_error", error="OSError"), pic(8, 5.0)]
    labels = {"12:2": "chuan_bi", "12:4": "khong_ro"}
    report = check(bundle(events=events, video=video, labels=labels))
    assert report["ok"]
    mapping = report["frame_to_label_key_by_row"][12]
    assert mapping == {31: "12:2", 43: "12:4"}
    counts = report["by_row"][12]
    assert counts["held_lines"] == counts["other_lines"] == 1
    assert counts["labels_with_unique_event"] == counts["verified_links"] == 2
    assert counts["events_without_label"] == counts["video_without_label"] == 1
    score = evaluate_recovery_stream(events, row=12, eye_labels=labels, frame_to_label_key=mapping)
    assert score["key_alignment"]["matched_unique_label_keys"] == 2


def test_gaps_need_explicit_cause_and_do_not_balance_queue_counter():
    reasons = ["throttled", "image_none", "wrong_size", "target_behind", "queue_full"]
    extras = ["lobby", "operator_stop", "passive_ocr_error"]
    notes = {"event_frames": {str(i): v for i, v in enumerate(reasons, 1)},
             "video_lines": {str(i): v for i, v in enumerate(extras, 1)}}
    events = [ev(0, 0.0)] + [ev(i, i * .25) for i in range(1, 7)]
    frames = [pic(0, 0.0)] + [pic(i, 10 + i) for i in range(1, 5)]
    frames.append(dict(event="video_finished", droppedFrames=17, encoderExitCode=0))
    report = check(bundle(events=events, video=frames, gaps=notes))
    assert report["ok"] and report["frame_to_label_key_by_row"] == {12: {0: "12:0"}}
    r = report["by_row"][12]
    assert r["events_without_video"] == r["events_without_label"] == 6
    assert r["video_without_event"] == r["video_without_label"] == 4
    assert r["event_gap_reasons"] == dict.fromkeys(reasons + ["unknown"], 1)
    assert r["video_gap_reasons"] == dict.fromkeys(extras + ["unknown"], 1)
    assert r["droppedFrames"] == 17


@pytest.mark.parametrize("t", [math.nextafter(7.25, math.inf), 7.2500001, 7.26])
def test_no_nearest_frame_or_other_clock_fallback(t):
    report = check(bundle(events=[ev(0, t)], video=[pic(0, 7.25, monotonicSeconds=t, videoSeconds=t)]))
    assert not report["ok"] and report["frame_to_label_key_by_row"] == {}
    assert report["by_row"][12]["labels_without_event"] == 1


def test_same_timestamp_in_distinct_runs_never_joins_across_rows_or_leaks_partial_maps():
    a, b = bundle(), bundle(13, "sim-b")
    assert check(a, b)["frame_to_label_key_by_row"] == {12: {22: "12:0"}, 13: {22: "13:0"}}
    bad = check(a, bundle(13, "sim-b", events=[ev(22, 8)]))
    assert not bad["ok"] and not bad["frame_to_label_key_by_row"]
    assert bad["by_row"][13]["labels_without_event"] == 1


def test_repeated_event_time_is_counted_and_never_resolved_arbitrarily():
    events = [ev(1, 1), ev(2, 1.0), ev(3, 2)]
    video = [pic(0, 1), pic(4, 2)]
    failed = check(bundle(events=events, video=video))
    r = failed["by_row"][12]
    assert not failed["ok"] and r["duplicate_event_times"] == r["ambiguous_labels"] == 1
    assert r["labels_with_unique_event"] == 0
    other = check(bundle(events=events, video=video, labels={"12:1": "khong_ro"}))
    assert other["ok"] and other["by_row"][12]["events_without_label"] == 2


@pytest.mark.parametrize("args", [
    {"events": []}, {"video": []}, {"labels": {}},
    {"events": [ev(1, 7.25), ev(1, 7.25)]},
    {"events": [ev(1, 7.25), ev(2, 1.0)]},
    {"video": [pic(1, 7.25), pic(4, 8.0), pic(5, 8.0)]},
    {"video": [{"event": "held_video_frame", "frame": 0, "capturedMonotonicSeconds": 7.25}]},
    {"video": [{"event": "video_capture_error"}]},
    {"video": [b"broken", pic(3, 7.25)]},
    {"labels": {"12:7": "chuan_bi"}}, {"labels": {"12:0": "fake"}},
    {"events": [ev(1, 7.25, frameKey="12:1")]},
    {"events": [ev(1, 7.25, row=13)]}, {"events": [ev(1, 7.25, run="sim-b")]},
    {"events": [ev(1, 7.25, row=12), ev(2, 8.0)]},
    {"video": [pic(0, 7.25, run="wrong")]}, {"video": [{"frame": 0, "videoSeconds": 7.25}]},
    {"events": [{"frame": 0, "monotonicSeconds": 7.25}]},
    {"gaps": {"video_lines": {"0": "lobby"}}},
    {"gaps": {"event_frames": {"22": "throttled"}}},
    {"gaps": {"video_lines": {"2": "operator_stop"}}},
])
def test_rejects_contradictory_or_incomplete_rows(args):
    report = check(bundle(**args))
    assert not report["ok"] and report["by_row"][12]["errors"]
    assert report["frame_to_label_key_by_row"] == {}


@pytest.mark.parametrize("k", ["12:00", "13:0", "12:0 ", "１２:0", "0", "12:-1", "12: 1"])
def test_strict_label_keys(k):
    assert not check(bundle(labels={k: "chuan_bi"}))["ok"]


@pytest.mark.parametrize("v", [None, False, "7.25", -1, float("inf"), float("nan"), 2**53+1])
def test_invalid_clocks(v):
    assert not check(bundle(events=[ev(1, v)]))["ok"]
    assert not check(bundle(video=[pic(1, v)]))["ok"]


@pytest.mark.parametrize("v", [None, True, -1, "2", 4.2])
def test_invalid_frame(v):
    assert not check(bundle(events=[ev(v, 7.25)]))["ok"]
    assert not check(bundle(video=[pic(v, 7.25)]))["ok"]


def test_duplicate_json_keys_and_corrupt_lines_never_shift_numbering():
    sample = bundle()
    sample[2]["labels.json"] = b'{"12:0":"khong_ro","12:0":"chuan_bi"}'
    assert not check(sample)["ok"]
    bad = check(bundle(video=[b"", b"broken", pic(5, 7.25)], labels={"12:2": "chuan_bi"}))
    assert not bad["ok"] and bad["by_row"][12]["labels_with_unique_event"] == 1


def test_verify_every_source_before_parsing_and_never_open_paths():
    m, h, s = pack(bundle(gaps={}), bundle(13, "sim-b"))
    assert align_synthetic(m.replace(b"\n", b"\r\n"), h,
                           {k: v.replace(b"\n", b"\r\n") for k, v in s.items()})["ok"]
    with pytest.raises(ValueError, match="manifest"):
        align_synthetic(m + b" ", h, s)
    for name in s:
        with pytest.raises(ValueError, match="source"):
            align_synthetic(m, h, s | {name: b"not json"})
        with pytest.raises(ValueError, match="source"):
            align_synthetic(m, h, {k: v for k, v in s.items() if k != name})
    with pytest.raises(ValueError, match="source"):
        align_synthetic(m, h, s | {"surplus": b""})
    real = m.replace(b"synthetic", b"dev_replay")
    with pytest.raises(ValueError):
        align_synthetic(real, sha(real), s)


@pytest.mark.parametrize("rows", [(), (bundle(0),), (bundle(True),), (bundle(run="../bad"),),
                                  (bundle(), bundle(13)), (bundle(), bundle(run="sim-b"))])
def test_scope_is_explicit_and_unique(rows):
    with pytest.raises(ValueError):
        check(*rows)


def test_two_rows_flow_into_frozen_scorer_with_distinct_phase_labels():
    events = [ev(8, 1, row=1), ev(8, 1, row=2)]
    labels = {"1:0": "chuan_bi", "2:0": "giao_tranh"}
    fixtures = [bundle(i, f"session-{i}", [event], [pic(7, 1.0)], {f"{i}:0": labels[f"{i}:0"]})
                for i, event in enumerate(events, 1)]
    checked = check(*fixtures)
    report = evaluate_recovery_rows(events, eye_labels=labels,
                                    frame_to_label_key_by_row=checked["frame_to_label_key_by_row"])
    assert checked["ok"] and report["unassigned_eye_label_keys"] == 0
    for row in ("1", "2"):
        assert report["by_row"][row]["key_alignment"]["matched_unique_label_keys"] == 1


def test_512_ordered_gap_patterns_against_constructed_links():
    # Build the expected map from presence bits before serialising any clocks.
    for pattern in product(range(8), repeat=3):
        events, video, labels, expected = [ev(101, 0)], [pic(0, 0)], {"12:0": "khong_ro"}, {101: "12:0"}
        valid = True
        for i, flags in enumerate(pattern, 1):
            event, frame, label = flags & 1, flags & 2, flags & 4
            key = f"12:{len(video)}"
            if event:
                events.append(ev(101+i, i*.5))
            if frame:
                video.append(pic(2*i, i*.5, monotonicSeconds=0))
            else:
                video.append(dict(event="held_video_frame"))
            if label:
                labels[key] = "chuan_bi"
                if event and frame:
                    expected[101+i] = key
                else:
                    valid = False
        result = check(bundle(events=events, video=video, labels=labels))
        assert result["ok"] == valid, pattern
        assert result["frame_to_label_key_by_row"] == ({12: expected} if valid else {}), pattern


def test_recorder_counter_must_be_unambiguous_and_comes_only_from_terminal():
    terminal = dict(event="video_finished", droppedFrames=0)
    assert check(bundle())["by_row"][12]["droppedFrames"] is None
    for trailer in ([terminal, terminal], [terminal | {"droppedFrames": -1}],
                    [terminal | {"droppedFrames": True}]):
        assert not check(bundle(video=[pic(4, 7.25), *trailer]))["ok"]
    assert not check(bundle(gaps={"droppedFrames": 22}))["ok"]



@pytest.mark.parametrize("sep", ["\r\r\n", "\u0085", "\u2028", "\u2029"])
def test_do_not_authorize_a_wrong_frame_when_indexers_disagree(sep):
    sample = bundle(events=[ev(i, i) for i in range(3)], video=[pic(i, i) for i in range(3)],
                    labels={"12:2": "chuan_bi"})
    src = sample[2]["video-frames.jsonl"]
    if sep.startswith("\r"):
        src = src.replace(b"\n", sep.encode(), 1)
    else:
        src = src.replace(b'{"frame"', ('{"note":"x' + sep + 'y","frame"').encode(), 1)
    assert json.loads(src.decode().splitlines()[2])["frame"] == 1
    assert json.loads(src.split(b"\n")[2])["frame"] == 2
    sample[2]["video-frames.jsonl"] = src
    result = check(sample)
    assert not result["ok"] and result["frame_to_label_key_by_row"] == {}
    assert result["by_row"][12]["errors"]["ambiguous_line_break"] == 1


def test_json_escaped_line_breaks_do_not_change_physical_index():
    sample = bundle(video=[pic(0, 1, note="\u2028\u0085\n\r"), pic(4, 7.25)],
                    labels={"12:1": "chuan_bi"})
    assert check(sample)["frame_to_label_key_by_row"] == {12: {22: "12:1"}}
