"""Export and replay the project-owned RAM fixture and its dedicated Android log tag."""

import argparse
from datetime import datetime
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from zipfile import BadZipFile, ZipFile

from mobile_pilot import Pilot, PilotError
from owned_archive import inspect_snapshot
from owned_reader import TELEMETRY_MAGIC, device_catalog, expected_telemetry

SNAPSHOT_ID = re.compile(r"[0-9a-f]{32}")
LOG_ROW = re.compile(r"TFTM1 ([0-9a-f]{32}) ([1-9][0-9]{0,2})" + r" ([0-9]{1,3})" * 7)
FIELDS = ("gold", "hp", "level", "stage", "round", "xp")
ARCHIVE_LIMIT = 4 * 1024 * 1024
LOG_LIMIT = 64 * 1024


def bounded_read(path, limit):
    with path.open("rb") as handle:
        data = handle.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Owned fixture evidence exceeds its size limit.")
    return data


def state(values):
    gold, hp, level, stage, round_number, current, needed = values
    if (not 0 <= gold <= 255 or not 0 <= hp <= 100 or not 1 <= level <= 20
            or not 1 <= stage <= 20 or not 1 <= round_number <= 20 or not 0 <= current <= needed <= 255
            or needed == 0):
        raise ValueError("Invalid fixture telemetry values.")
    return dict(gold=gold, hp=hp, level=level, stage=stage, round=round_number,
                xp={"current": current, "needed": needed})


def snapshot(path):
    raw = bounded_read(path, ARCHIVE_LIMIT)
    buffer = BytesIO(raw)
    with ZipFile(buffer) as archive:
        if sum(item.file_size for item in archive.infolist()) > ARCHIVE_LIMIT:
            raise ValueError("Expanded fixture archive exceeds its size limit.")
        if archive.getinfo("manifest.json").file_size > 256 * 1024:
            raise ValueError("Fixture manifest exceeds its size limit.")
        manifest = json.loads(archive.read("manifest.json"))
        process = manifest.get("process", {})
        identity, session, sequence = manifest.get("id"), manifest.get("session_id"), manifest.get("sequence")
        if (manifest.get("format_version") != 2 or manifest.get("kind") != "owned_fixture"
                or not isinstance(identity, str) or not SNAPSHOT_ID.fullmatch(identity)
                or not isinstance(session, str) or not SNAPSHOT_ID.fullmatch(session)
                or path.stem != identity or process.get("invocation") != identity
                or process.get("telemetry_version") != 1 or type(sequence) is not int or not 1 <= sequence <= 120):
            raise ValueError("Expected an owned telemetry V2 archive from a Lab session.")
        started = datetime.fromisoformat(manifest["started_at"])
        if started.utcoffset() is None:
            raise ValueError("Fixture capture timestamp must have a UTC offset.")
        inspected = inspect_snapshot(buffer, preview_limit=0)
        if not inspected["verified"]:
            raise ValueError("Fixture archive checksum mismatch.")
        region = next((row for row in inspected["regions"] if row["start"] == process["telemetry_region"]
                       and row["eligible"] and row["permissions"] == "rw-p"), None)
        values = None
        if region and region["captured_bytes"] >= len(TELEMETRY_MAGIC) + 7:
            offset = region["payload_offset"]
            memory = archive.read("memory.bin")
            if type(offset) is not int or not 0 <= offset <= len(memory) - len(TELEMETRY_MAGIC) - 7:
                raise ValueError("Fixture telemetry points outside captured memory.")
            payload = memory[offset:offset + len(TELEMETRY_MAGIC) + 7]
            if payload != expected_telemetry(sequence):
                raise ValueError("Fixture archive telemetry bytes do not match its sequence.")
            values = state(payload[len(TELEMETRY_MAGIC):])
    return dict(id=identity, session=session, sequence=sequence, time=round(started.timestamp() * 1000),
                fields=values, digest=sha256(raw).hexdigest())


def read_session(directory):
    paths = sorted(directory.glob("*.tftsnap"))
    if not 1 <= len(paths) <= 120:
        raise ValueError("Expected 1 to 120 V2 snapshots in one Lab session directory.")
    samples = sorted((snapshot(path) for path in paths), key=lambda row: row["sequence"])
    for i, sample in enumerate(samples):
        if (sample["session"] != samples[0]["session"] or i and
                (sample["sequence"] <= samples[i - 1]["sequence"] or sample["time"] < samples[i - 1]["time"])):
            raise ValueError("Mixed fixture sessions, duplicate sequence or non-monotonic capture timestamps.")
    return samples


def fixture_logs(text, samples):
    identities = {sample["id"]: sample["sequence"] for sample in samples}
    rows = {}
    for line in text.splitlines():
        match = LOG_ROW.fullmatch(line)
        if not match or match[1] not in identities:
            continue
        identity = match[1]
        sequence, *numbers = map(int, match.groups()[1:])
        if sequence != identities[identity] or identity in rows:
            raise ValueError("Duplicate or mismatched log sequence for a fixture capture.")
        rows[identity] = (line, state(numbers))
    return rows


def export_log(pilot, directory, output, device_id=None):
    samples = read_session(directory)
    devices = [device for device in device_catalog(pilot) if device_id is None or device["id"] == device_id]
    if len(devices) != 1:
        raise PilotError("Chọn đúng một thiết bị USB của Lab hoặc truyền --device-id.")
    scoped = Pilot(pilot.adb, pilot.model, ("-t", str(devices[0]["id"])))
    scoped.check_device()
    if scoped.command("shell", "id", "-u", timeout=5) != "2000":
        raise PilotError("Cần Android ADB shell UID 2000.")
    text = scoped.command("logcat", "-b", "main", "-t", "4096", "-v", "raw", "-s", "TFTCoachFixture:I",
                          timeout=10)
    rows = fixture_logs(text, samples)
    with output.open("x", encoding="utf-8", newline="\n") as handle:
        for sample in samples:
            if sample["id"] in rows:
                handle.write(rows[sample["id"]][0] + "\n")
    return len(rows)


def observation(sample, stream, fields, digest):
    return {
        "schema": "tft.observation.v1", "matchId": sample["session"], "label": "synthetic",
        "set": None, "patch": None, "timeBasis": "utc", "timeMs": sample["time"], "sequence": sample["sequence"],
        "source": {"kind": "fixture", "streamId": stream, "version": "owned-mobile-v1",
                   "evidenceId": f"sha256:{digest}:{sample['id']}"},
        "fields": {**{key: {"status": "observed", "value": fields[key]} if fields is not None
                      else {"status": "unknown", "value": None} for key in FIELDS},
                   "shop": {"status": "unsupported", "value": None}},
    }


def replay(directory, log_path):
    samples = read_session(directory)
    raw_logs = bounded_read(log_path, LOG_LIMIT)
    logs = fixture_logs(raw_logs.decode("utf-8"), samples)
    digest = sha256(raw_logs).hexdigest()
    report = {"samples": len(samples), "sequenceGaps": samples[-1]["sequence"] - len(samples),
              "ramObserved": 0, "logObserved": 0, "paired": 0, "disagreements": []}
    report["fieldCoverage"] = {
        key: {"ramObserved": 0, "logObserved": 0, "paired": 0, "disagreements": 0, "supported": key in FIELDS}
        for key in (*FIELDS, "shop")
    }
    observations = []
    for sample in samples:
        ram = sample["fields"]
        log = logs.get(sample["id"], (None, None))[1]
        observations.append(observation(sample, "ram", ram, sample["digest"]))
        observations.append(observation(sample, "logcat", log, digest))
        report["ramObserved"] += ram is not None
        report["logObserved"] += log is not None
        if ram is not None and log is not None:
            report["paired"] += 1
        different = []
        for key in FIELDS:
            counts = report["fieldCoverage"][key]
            ram_present = ram is not None and key in ram
            log_present = log is not None and key in log
            counts["ramObserved"] += ram_present
            counts["logObserved"] += log_present
            if ram_present and log_present:
                counts["paired"] += 1
                if ram[key] != log[key]:
                    counts["disagreements"] += 1
                    different.append(key)
        if different:
            report["disagreements"].append({"sequence": sample["sequence"], "fields": different})
    return observations, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    command = parser.add_subparsers(dest="mode", required=True)
    capture = command.add_parser("collect-log")
    capture.add_argument("session", type=Path)
    capture.add_argument("log", type=Path)
    capture.add_argument("--adb", default="adb")
    capture.add_argument("--model", default="ares")
    capture.add_argument("--device-id", type=int)
    offline = command.add_parser("replay")
    offline.add_argument("session", type=Path)
    offline.add_argument("log", type=Path)
    offline.add_argument("--report", type=Path)
    args = parser.parse_args()
    try:
        if args.mode == "collect-log":
            print(json.dumps({"logRows": export_log(Pilot(args.adb, args.model), args.session, args.log, args.device_id)}))
        else:
            rows, report = replay(args.session, args.log)
            if args.report:
                with args.report.open("x", encoding="utf-8") as handle:
                    json.dump(report, handle, indent=2)
            for row in rows:
                print(json.dumps(row))
    except (BadZipFile, PilotError, OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f"Owned mobile telemetry: {exc}\n")


if __name__ == "__main__":
    main()
