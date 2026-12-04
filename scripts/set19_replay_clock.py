"""Worker side of the Set 19 replay start barrier."""

import json
import math
import sys
import time


def wall_ms():
    return time.time_ns() / 1_000_000


def playback_start(sync, first_pts, time_base):
    if not sync:
        return wall_ms()
    print(json.dumps({"type": "ready", "firstPts": first_pts, "timeBase": list(time_base)}), flush=True)
    start = json.loads(sys.stdin.readline())["playbackStartMs"]
    if not isinstance(start, (int, float)) or not math.isfinite(start):
        raise ValueError("invalid shared playback start")
    return start


def wait_until(deadline_ms):
    while (remaining_ms := deadline_ms - wall_ms()) > 0:
        time.sleep(remaining_ms / 1000)
