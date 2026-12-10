"""Run a bounded series through the existing Windows dashboard and audit each match."""
import argparse
import json
import re
from pathlib import Path
import time
from urllib.request import Request, urlopen


ORIGIN = "http://127.0.0.1:8765"
ACTIVE = {"starting", "running", "stopping"}


def request(path, token=None):
    url = ORIGIN + path
    message = Request(url, data=b"", headers={"Origin": ORIGIN, "X-TFT-Control": token}) if token else url
    with urlopen(message, timeout=10) as response:
        return json.load(response)


def classify_match(job):
    result = job.get("result") or {}
    if job.get("state") != "completed" or result.get("reason") != "match_result_confirmed":
        return None
    directory = Path(job["output"])
    try:
        evidence = json.loads((directory / "audit-input.json").read_text(encoding="utf-8"))
        review = json.loads((directory / "gateway-audit.json").read_text(encoding="utf-8"))
        if (directory / "match.mp4").stat().st_size == 0:
            return None
    except (OSError, ValueError):
        return None
    if (review.get("status") != "verified" or review.get("thinkingMode") != "extra_high"
            or not (review.get("text") or "").strip()):
        return None
    if (evidence.get("stopReason") != result["reason"] or evidence.get("placement") != result.get("placement")
            or ((evidence.get("lobbyEvidence") or {}).get("verifiedGameEntryFrames") or 0) < 2
            or (evidence.get("videoEvidence") or {}).get("encoderExitCode") != 0):
        return None
    return {key: evidence.get(key) for key in (
        "placement", "confirmedActions", "totalActions", "fallbackActions", "requiresLocalReview", "controlCoverage")}


_VERDICT_LINE = re.compile(r"^##\s*Audit verdict:\s*([A-Za-z]+)", re.MULTILINE)


def audit_verdict(job):
    """Verdict (vi du HOLD, PASS) o dong '## Audit verdict:' cua gateway-audit.json; None neu khong doc duoc.

    classify_match chi kiem status 'verified'; verdict moi cho biet audit co chap nhan hieu nang hay khong.
    """
    try:
        review = json.loads((Path(job["output"]) / "gateway-audit.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, KeyError, TypeError):
        return None
    match = _VERDICT_LINE.search(review.get("text") or "")
    return match.group(1).upper() if match else None


def run_series(limit, output):
    output.mkdir(parents=True, exist_ok=False)
    stop = output / "stop"
    with (output / "series.jsonl").open("x", encoding="utf-8", buffering=1) as log:
        def report(event, **details):
            log.write(json.dumps(dict(event=event, **details)) + "\n")

        try:
            for _ in range(limit):
                if stop.exists():
                    break
                state = request("/api/status")
                previous = state["live"]
                if previous.get("state") not in {"idle", "completed", "failed", "stopped"}:
                    raise RuntimeError("dashboard already owns a live job")
                request("/api/live/start", state["token"])
                job = request("/api/status")["live"]
                identifier = job.get("id")
                if not identifier or identifier == previous.get("id"):
                    raise RuntimeError("dashboard did not return a new runner")
                report("started", run=identifier)
                while job.get("state") in ACTIVE:
                    if stop.exists() and job["state"] != "stopping":
                        current = request("/api/status")
                        if current["live"].get("id") == identifier and current["live"].get("state") in {"starting", "running"}:
                            request("/api/live/stop", current["token"])
                    time.sleep(10)
                    job = request("/api/status")["live"]
                    if job.get("id") != identifier:
                        raise RuntimeError("dashboard runner changed during series")
                evidence = classify_match(job)
                if stop.exists() or evidence is None:
                    report("stopped", run=identifier, state=job.get("state"), reviewVerified=evidence is not None)
                    return
                report("audited", run=identifier, **evidence)
            report("finished", stopped=stop.exists())
        except (OSError, ValueError, RuntimeError) as error:
            report("failed", reason=str(error))
            raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--matches", type=int, default=2)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.matches < 1:
        parser.error("--matches must be positive")
    run_series(args.matches, args.output)


if __name__ == "__main__":
    main()
