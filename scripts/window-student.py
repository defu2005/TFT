"""Observe a pinned Windows planning window and evaluate the HUD student in memory."""
import argparse
from collections import Counter, deque
from concurrent.futures import Future
from contextlib import contextmanager, ExitStack, suppress
import hashlib
import io
import json
import math
from pathlib import Path
import runpy
import struct
import subprocess
import sys
from threading import Thread
import time

from PIL import Image, ImageChops

ROOT = Path(__file__).resolve().parents[1]
HUD_OCR = ROOT / "packages/hud-ocr"
PROFILE = HUD_OCR / "profiles/set19-1080p.json"
sys.path.insert(0, str(HUD_OCR))
sys.path.insert(0, str(ROOT / "packages/local-vision"))


def ocr_worker():
    from tft_hud_ocr.augment_choices import read_augment_choices, read_augment_stage
    from tft_hud_ocr.match_result import read_match_result

    module = runpy.run_path(str(ROOT/"scripts/hud-reader.py"))
    reader = module["build_reader"](PROFILE, "eng", "tesseract")
    try:
        recognize = module["full_frame_reader"](reader, False, True)
        pipe = sys.stdin.buffer
        while header := pipe.read(4):
            size, = struct.unpack("!I", header)
            if not 0 < size <= 128*1024*1024:
                raise ValueError("Invalid frame length")
            data = pipe.read(size)
            if len(data) != size:
                raise EOFError("Incomplete input frame")
            with Image.open(io.BytesIO(data)) as image:
                result = read_match_result(image, reader)
                if result is not None:
                    record = {"matchResult": result}
                elif (choices := read_augment_choices(image, reader)) is not None:
                    record = {"augmentChoices": choices, "augmentStage": read_augment_stage(image, reader)}
                else:
                    record = recognize(image)
                print(json.dumps(dict(record, set=19)), flush=True)
    finally:
        reader.close()


@contextmanager
def open_reader(distro):
    if distro:
        command = ["wsl", "-d", distro, "--", "python3", "scripts/window-student.py", "--ocr-worker"]
    else:
        command = [sys.executable, str(Path(__file__).resolve()), "--ocr-worker"]
    with ocr_process(command) as recognize:
        yield recognize


@contextmanager
def live_reader(distro, recover):
    with ExitStack() as reader:
        recognize = reader.enter_context(open_reader(distro))

        def read(image, *, deadline=None):
            nonlocal recognize
            try:
                return recognize(image) if deadline is None else recognize(image, deadline=deadline)
            except OcrTimeout:
                if not recover:
                    raise
                reader.close()
                recognize = reader.enter_context(open_reader(distro))
                return {"scanError": "ocr_timeout"}

        yield read


def hud_recovery_key(hud):
    gold, level, xp = hud.get("gold"), hud.get("level"), (hud.get("xp") or {}).get("current")
    cards = hud.get("shopSlots") or []
    if (hud.get("hudDetected") is not True or any(type(value) is not int for value in (gold, level, xp))
            or len(cards) != 5):
        return None
    slots = []
    for card in cards:
        if card and card.get("kind") == "empty":
            slots.append("")
        else:
            slots.append(card.get("id") if card else None)
    return gold, level, xp, tuple(slots), hud.get("rerollPrice")


class LiveRecovery:
    def __init__(self):
        self.reason = None
        self.last = None
        self.uncertain = None

    def begin(self, reason, uncertain):
        self.reason = reason
        self.uncertain = uncertain
        self.last = None

    def observe(self, key):
        changed = key is not None and key != self.uncertain
        if changed and self.uncertain is not None and type(key[0]) is type(self.uncertain[0]) is int:
            before_gold, before_level, before_xp, before_slots, before_roll = self.uncertain
            gold, level, xp, slots, roll = key
            # A slot going unreadable or coming back alone is not a game-state change.
            changed = ((gold, level, xp) != (before_gold, before_level, before_xp)
                       or any(a is not None and b is not None and a != b for a, b in zip(before_slots, slots))
                       or (before_roll in (0, 2) and roll in (0, 2) and roll != before_roll))
        ready = changed and key == self.last
        self.last = key
        return ready


class OcrTimeout(TimeoutError):
    """The worker did not complete a request before its deadline."""


@contextmanager
def ocr_process(command, timeout_s=10):
    process = subprocess.Popen(command, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    exchange_thread = None
    failed = False

    def read(image, *, deadline=None):
        nonlocal exchange_thread, failed
        if failed:
            raise OcrTimeout("OCR worker is unavailable after a timeout")
        expires = time.perf_counter() + timeout_s
        if deadline is not None:
            expires = min(expires, deadline)
        if expires <= time.perf_counter():
            failed = True
            raise OcrTimeout("OCR request deadline already elapsed")
        response = Future()

        def exchange():
            try:
                data = io.BytesIO()
                image.save(data, format="BMP")
                payload = data.getvalue()
                process.stdin.write(struct.pack("!I", len(payload)))
                process.stdin.write(payload)
                process.stdin.flush()
                line = process.stdout.readline()
                if not line:
                    raise RuntimeError("OCR worker exited without returning a reading")
                response.set_result(json.loads(line))
            except Exception as error:
                response.set_exception(error)

        exchange_thread = Thread(target=exchange, daemon=True)
        exchange_thread.start()
        try:
            result = response.result(timeout=max(0, expires - time.perf_counter()))
            if time.perf_counter() >= expires:
                raise TimeoutError
            return result
        except (TimeoutError, OSError, RuntimeError) as error:
            failed = True
            raise OcrTimeout("OCR worker did not return a reading") from error

    try:
        yield read
    finally:
        if failed and process.poll() is None:
            process.kill()
        if not failed:
            with suppress(OSError):
                process.stdin.close()
        try:
            process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=1)
        if exchange_thread is not None:
            exchange_thread.join(timeout=0.1)
        if exchange_thread is None or not exchange_thread.is_alive():
            with suppress(OSError):
                process.stdin.close()
            process.stdout.close()


class PlanningAnchors:
    """Compare two HUD indicators against operator-labeled crops at native resolution."""

    def __init__(self, reference, view_box, phase_box, min_correlation=None):
        self.size = reference.size
        self.min_correlation = min_correlation
        if min_correlation is not None and not 0 < min_correlation <= 1:
            raise ValueError("Anchor correlation must be in (0, 1]")
        self.anchors = []
        for reason, box in (("view_unverified", view_box), ("phase_unverified", phase_box)):
            x, y, right, bottom = box
            if not (0 <= x < right <= reference.width and 0 <= y < bottom <= reference.height):
                raise ValueError(f"{reason}: anchor outside reference frame")
            crop = reference.crop(box).convert("RGB")
            if all(low == high for low, high in crop.getextrema()):
                raise ValueError(f"{reason}: uniform anchor")
            if min_correlation is not None:
                crop = self.normalized(crop)
                if crop is None:
                    raise ValueError(f"{reason}: uniform grayscale anchor")
            self.anchors.append((reason, box, crop))
        if view_box == phase_box:
            raise ValueError("View and phase require distinct indicators")

    @staticmethod
    def normalized(image):
        import numpy as np
        values = np.asarray(image.convert("L"), dtype=np.float32).ravel()
        values -= values.mean()
        length = np.linalg.norm(values)
        return values / length if length else None

    @classmethod
    def compare(cls, before, after, threshold):
        expected, observed = cls.normalized(before), cls.normalized(after)
        return expected is not None and observed is not None and float(expected @ observed) >= threshold

    def matches_anchor(self, frame, anchor):
        if frame.size != self.size:
            return False
        _, box, expected = anchor
        current = frame.crop(box).convert("RGB")
        if self.min_correlation is None:
            return ImageChops.difference(expected, current).getbbox() is None
        observed = self.normalized(current)
        return observed is not None and float(expected @ observed) >= self.min_correlation

    def check(self, frame):
        if frame.size != self.size:
            return "context_resolution_changed"
        for anchor in self.anchors:
            if not self.matches_anchor(frame, anchor):
                return anchor[0]
        return None


class PlanningReferences:
    """Both cues must match the same labeled image."""

    def __init__(self, references, *, calibrations=()):
        self.references = references
        self.calibrations = tuple(calibrations)

    def check(self, frame):
        failure = "context_resolution_changed"
        for reference in self.references:
            reason = reference.check(frame)
            if reason is None:
                return None
            if reason == "phase_unverified" or failure == "context_resolution_changed":
                failure = reason
        return failure


class NormalRosterHistory:
    """A portal can hide the entire roster while exposing the empty bench texture."""

    def __init__(self, *, resumed=False):
        # A resumed session cannot establish that this is an empty starting board.
        self.seen_units = resumed

    def receipt(self, outcome):
        if outcome.get("status") == "matches_proposal" and outcome.get("proposedTarget", "").startswith("shop:"):
            self.seen_units = True

    def observe(self, decision):
        board, bench = decision.get("boardCandidates"), decision.get("benchCandidates")
        if type(board) is not int or type(bench) is not int:
            return None
        if board > 0 or bench > 0:
            self.seen_units = True
        elif self.seen_units and board == bench == 0 and decision.get("proposal", "").startswith("buy_"):
            return "roster_disappeared"
        return None


class UnionBenchVacancy:
    """Empty slots verified by any labelled bench reference; each arena needs its own floor template."""

    def __init__(self, parts):
        self.parts = tuple(parts)

    def empty_slots(self, image):
        return tuple(sorted({slot for part in self.parts for slot in part.empty_slots(image)}))


def field_position_tolerance(width):
    """Maximum per-axis movement considered the same observed landing."""
    return int(width * .006)


def occupied_or_uncertain(box, targets, width):
    """Veto a drop when even ordinary bar jitter could move a unit into the cell."""
    left, top, right, bottom = box
    margin = field_position_tolerance(width)
    return any(left-margin <= x < right+margin and top-margin <= y < bottom+margin
               for key, (x, y) in targets.items() if key.startswith("hex:"))


class FieldDestination:
    """One operator-labeled empty board cell in the planning reference."""

    def __init__(self, reference, box, capacity_box=None, *, allow_lighting_shift=False, anchors=None,
                 capacity_samples=()):
        x, y, right, bottom = box
        if not (0 <= x < right <= reference.width and 0 <= y < bottom <= reference.height):
            raise ValueError("Field destination outside reference")
        self.size = reference.size
        self.box = box
        self.point = [(x+right)//2, (y+bottom)//2]
        self.capacity_box = capacity_box
        self.capacity_samples = capacity_samples
        self.anchors = anchors
        self.allow_lighting_shift = allow_lighting_shift
        self.capacity_cue = None
        if capacity_box is not None:
            x1, y1, x2, y2 = capacity_box
            if not (0 <= x1 < x2 <= reference.width and 0 <= y1 < y2 <= reference.height):
                raise ValueError("Board capacity cue outside reference")
            self.capacity_cue = reference.crop(capacity_box).convert("RGB")
            if all(low == high for low, high in self.capacity_cue.getextrema()):
                raise ValueError("Uniform board capacity cue")
        self.empty = reference.crop(box).convert("RGB")
        if all(low == high for low, high in self.empty.getextrema()):
            raise ValueError("Uniform field reference")

    def plan(self, image, decision):
        from client_gesture import plan_gesture
        from tft_local_vision.inspection_layout import robin_capacity_highlight, robin_inspection_layout
        if self.anchors is not None and self.anchors.check(image):
            return {"status": "replan", "reason": "empty_hex_unverified"}
        if self.capacity_cue is not None:
            # Match colored pixels, including brightness, so a dark full-board
            # helmet cannot validate a reference with the same silhouette.
            has_capacity = (image.size == self.size and not ImageChops.difference(
                self.capacity_cue, image.crop(self.capacity_box).convert("RGB")).getbbox())
            if not has_capacity:
                return {"status": "replan", "reason": "board_capacity_unverified"}
            evidence = {"source": "exact_crop"}
        else:
            readings = {(s.used, s.limit) for s in self.capacity_samples if s.matches(image)}
            if len(readings) == 1:
                used, limit = readings.pop()
                evidence = {"source": "fraction", "used": used, "limit": limit}
            elif not readings and robin_capacity_highlight(image):
                evidence = {"source": "helmet"}
            else:
                return {"status": "replan", "reason": "board_capacity_unverified"}
        if image.size != self.size:
            return {"status": "replan", "reason": "empty_hex_unverified"}
        current = image.crop(self.box).convert("RGB")
        diff = ImageChops.difference(self.empty, current)
        if diff.getbbox():
            # Live lighting subtly shifts pixels on an otherwise identical empty cell.
            from PIL import ImageStat

            if (not self.allow_lighting_shift or max(ImageStat.Stat(diff).mean) > 4
                    or not PlanningAnchors.compare(self.empty, current, .985)):
                return {"status": "replan", "reason": "empty_hex_unverified"}
        layout = robin_inspection_layout(image)
        targets = layout["targets"]
        if occupied_or_uncertain(self.box, targets, image.width):
            return {"status": "replan", "reason": "empty_hex_unverified"}
        if sorted(targets) != decision.get("rosterTargets"):
            return {"status": "replan", "reason": "field_roster_changed"}
        if evidence["source"] == "fraction":
            count = sum(k.startswith("hex:") for k in targets)
            if count != evidence["used"] or decision.get("boardCandidates") != count:
                return {"status": "replan", "reason": "board_capacity_unverified"}
        bench = sorted((k for k in targets if k.startswith("bench:")), key=lambda k: int(k.split(":")[1]))
        index = int(decision["proposal"].removeprefix("field_")) - 1
        if not 0 <= index < len(bench):
            return {"status": "replan", "reason": "field_source_missing"}
        targets["hex:destination"] = self.point
        return {"status": "planned", "capacityEvidence": evidence,
                "gesture": plan_gesture(layout,"position",bench[index],"hex:destination")}



def local_hex_labels(reference_path, digest):
    """An optional local label file is valid for only one exact planning screenshot."""
    label_path = reference_path.with_suffix(".empty-hexes.json")
    if not label_path.is_file():
        return []
    spec = json.loads(label_path.read_text(encoding="utf-8-sig"))
    if (not isinstance(spec, dict) or type(spec.get("version")) is not int
            or spec["version"] != 1 or spec.get("referenceSha256") != digest):
        raise ValueError("Field calibration version or reference digest mismatch")
    boxes = spec.get("emptyHexes")
    if (not isinstance(boxes, list) or not 1 <= len(boxes) <= 28
            or any(not isinstance(box, list) or len(box) != 4
                   or any(type(n) is not int for n in box) for box in boxes)):
        raise ValueError("Invalid field calibration boxes")
    return boxes


def planning_targets(args):
    """Load only explicitly labelled cells. A planning frame is not a blank board."""
    from tft_local_vision.inspection_layout import RobinCapacitySample, robin_inspection_layout

    paths = [args.planning_reference, *args.additional_planning_reference]
    primary = ([args.empty_hex_box] if args.empty_hex_box else []) + args.additional_empty_hex_box
    labels = [[] for _ in paths]
    for index, *box in args.labeled_empty_hex:
        if not 0 <= index < len(paths):
            raise ValueError("Unknown planning reference for empty hex")
        labels[index].append(box)
    references, destinations, calibrations = [], [], []
    samples = []
    for index, path in enumerate(paths):
        data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if index and args.live_normal_recover:
            labels[index].extend(local_hex_labels(path, digest))
        with Image.open(io.BytesIO(data)) as image:
            anchors = PlanningAnchors(image, args.view_box, args.phase_box, args.anchor_correlation)
            references.append(anchors)
            prior = []
            calibration = dict(index=index, sha256=digest, emptyHexes=prior)
            label = path.with_suffix(".capacity.json")
            if args.live_normal_recover and args.field_capacity_box is None and label.is_file():
                spec = json.loads(label.read_text(encoding="utf-8-sig"))
                if (not isinstance(spec, dict) or type(spec.get("version")) is not int
                        or spec["version"] != 1 or spec.get("referenceSha256") != digest):
                    raise ValueError("Field capacity version or reference digest mismatch")
                sample = RobinCapacitySample(image, spec.get("used"), spec.get("limit"))
                samples.append(sample)
                calibration["openCapacity"] = [sample.used, sample.limit]
            occupied = {}
            if labels[index] or (index == 0 and primary and args.live_normal_recover):
                occupied = robin_inspection_layout(image)["targets"]
            for box, explicit in ([(b, False) for b in primary if index == 0] +
                                  [(b, True) for b in labels[index]]):
                x1, y1, x2, y2 = box
                if any(max(x1, a) < min(x2, c) and max(y1, b) < min(y2, d) for a, b, c, d in prior):
                    raise ValueError("Field reference boxes must not overlap")
                if explicit:
                    # Keep alternate drops inside the inspected own-board band, away from the bench.
                    if not (235 <= x1*1280/image.width < x2*1280/image.width <= 971
                            and 270 <= y1*720/image.height < y2*720/image.height <= 453):
                        raise ValueError("Label outside own board")
                if (explicit or args.live_normal_recover) and occupied_or_uncertain(box, occupied, image.width):
                    raise ValueError("Occupied hex or uncertain edge in planning reference")
                prior.append(box)
                destinations.append(FieldDestination(
                    image, box, args.field_capacity_box, allow_lighting_shift=args.live_normal_recover,
                    anchors=anchors if explicit or args.live_normal_recover else None))
            calibrations.append(calibration)
    # Same HUD coordinates across arenas. Seal the complete bank before queueing.
    bank = tuple(samples)
    for destination in destinations:
        destination.capacity_samples = bank
    return PlanningReferences(references, calibrations=calibrations), destinations


def select_field_destination(destinations, image, decision):
    if not destinations:
        return None, {"status": "replan", "reason": "empty_hex_reference_missing"}
    for destination in destinations:
        plan = destination.plan(image, decision)
        if plan["status"] == "planned":
            return destination, dict(plan, destinationBox=list(destination.box))
        if plan["reason"] != "empty_hex_unverified":
            return None, plan
    return None, {"status": "replan", "reason": "empty_hex_unverified"}

def field_outcome(frame, before_targets, source, destination):
    """Describe the first post-plan frame without attributing the move to an actor."""
    from tft_local_vision.inspection_layout import robin_inspection_layout
    if frame.size != destination.size:
        return {"status": "unknown", "reason": "resolution_changed"}
    targets = robin_inspection_layout(frame)["targets"]
    before = set(before_targets)
    added, removed = set(targets)-before, before-set(targets)
    if not added and not removed:
        return {"status": "unchanged_roster"}
    if removed == {source} and not added:
        return {"status": "source_disappeared"}
    if removed in (set(), {source}) and len(added) == 1:
        target = next(iter(added))
        x, y = targets[target]
        left, top, right, bottom = destination.box
        if target.startswith("hex:") and left <= x < right and top <= y < bottom:
            if not removed:
                return {"status": "destination_appeared"}
            return {"status": "matches_proposal", "source": source, "boardTarget": target,
                    "observedPoint": [x, y], "unitIdentityVerified": False}
    return {"status": "unknown", "reason": "ambiguous_roster_change"}


class PendingField:
    def __init__(self, index, targets, source, started, destination=None, *, signature=None):
        self.destination = destination
        self.signature = signature
        self.index = index
        self.targets = targets
        self.source = source
        self.started = started
        self.previous_landing = None
        self.unchanged_frames = 0

    def observe(self, image, destination, now, timeout_ms, *, allow_no_effect=False):
        elapsed = (now-self.started)*1000
        if elapsed >= timeout_ms:
            outcome = {"status": "unknown", "reason": "field_feedback_timeout"}
            if (allow_no_effect and self.unchanged_frames >= 2
                    and field_outcome(image, self.targets, self.source, destination)["status"] == "unchanged_roster"):
                outcome = {"status": "no_observed_effect"}
        else:
            outcome = field_outcome(image, self.targets, self.source, destination)
            self.unchanged_frames = self.unchanged_frames + 1 if outcome["status"] == "unchanged_roster" else 0
            if outcome["status"] == "matches_proposal":
                point = outcome["observedPoint"]
                previous, self.previous_landing = self.previous_landing, point
                if previous is None or any(abs(a - b) > field_position_tolerance(image.width)
                                           for a, b in zip(previous, point)):
                    outcome = {"status": "waiting", "observation": "landing_needs_corroboration"}
            else:
                self.previous_landing = None
                if outcome["status"] in ("unchanged_roster", "source_disappeared", "destination_appeared"):
                    outcome = {"status": "waiting", "observation": outcome["status"]}
        return dict(outcome, plannedAt=self.index, elapsedMs=round(elapsed, 2))


class AugmentBadge:
    def __init__(self, image, box):
        left, top, right, bottom = box
        if not (0 <= left < right <= image.width and 0 <= top < bottom <= image.height):
            raise ValueError("Augment badge crop is outside the screenshot")
        self.size = image.size
        self.box = box
        self.glyph = PlanningAnchors.normalized(image.crop(box))
        if self.glyph is None:
            raise ValueError("Augment badge crop is uniform")

    def matches(self, image):
        if image.size != self.size:
            return False
        observed = PlanningAnchors.normalized(image.crop(self.box))
        return observed is not None and float(self.glyph @ observed) >= .97


class VisibleChoiceBadge:
    """Compare a new first-badge icon with the three on-screen augment icons."""

    badge_box = (492, 228, 530, 265)

    def __init__(self, glyphs, chosen):
        self.glyphs = glyphs
        self.chosen = chosen

    @staticmethod
    def glyph(image, box, minimum_size):
        import numpy as np

        mask = image.crop(box).convert("L").point([0]*111 + [255]*145)
        bounds = mask.getbbox()
        if bounds is None or min(bounds[2]-bounds[0], bounds[3]-bounds[1]) < minimum_size:
            return None
        values = np.asarray(mask.crop(bounds).resize((28, 28)), dtype=np.float32).ravel()
        return values / np.linalg.norm(values)

    @classmethod
    def from_menu(cls, image, slot):
        if image.size != (1920, 1080) or cls.glyph(image, cls.badge_box, 8) is not None:
            return None
        glyphs = [cls.glyph(image, (x-76, 346, x+76, 501), 33) for x in (530, 960, 1390)]
        return cls(glyphs, slot-1) if all(glyph is not None for glyph in glyphs) else None

    def matches(self, image):
        if image.size != (1920, 1080) or (observed := self.glyph(image, self.badge_box, 8)) is None:
            return False
        scores = [float(glyph @ observed) for glyph in self.glyphs]
        return scores[self.chosen] >= .88 and all(
            scores[self.chosen]-score >= .16 for index, score in enumerate(scores) if index != self.chosen)


def visible_augment_menu(hud):
    choices = hud.get("augmentChoices") or []
    if len(choices) != 3 or [choice.get("slot") for choice in choices] != [1, 2, 3]:
        return None
    if sum(bool(choice.get("title")) for choice in choices) < 2:
        return None
    return tuple(choice.get("title") for choice in choices)


class PendingAugment:
    def __init__(self, index, badge, deadline):
        self.index = index
        self.badge = badge
        self.deadline = deadline
        self.matched = False
        self.planning_visible = False
        self.panel_receipt_allowed = badge is None or isinstance(badge, VisibleChoiceBadge)

    def observe(self, image, planning_visible):
        matched = planning_visible and (self.badge is None or self.badge.matches(image))
        confirmed = self.matched and matched
        panel_resolved = self.planning_visible and planning_visible and self.panel_receipt_allowed
        self.matched = matched
        self.planning_visible = planning_visible
        status = "waiting"
        if confirmed:
            status = "panel_resolved" if self.badge is None else "matches_proposal"
        elif panel_resolved:
            status = "panel_resolved"
        return dict(status=status, plannedAt=self.index, badgeMatched=matched and self.badge is not None)


def loot_round_crop(frame):
    scale = frame.width / 1920
    return frame.crop(tuple(round(value * scale) for value in (752, 4, 814, 32)))


def loot_walk_point(candidate, size, *, live_normal, attempt=0):
    x, y = candidate["point"]
    if not live_normal or size != (1920, 1080):
        return [x, y] if attempt == 0 else None
    # Keep nearby waypoints inside the calibrated board area.
    nearby = ([x, y+24], [x+26, y+12], [x-26, y+12])
    points = [[x, y], *(point for point in nearby if 460 <= point[0] <= 1320 and 220 <= point[1] <= 680)]
    return points[attempt] if attempt < len(points) else None


class PendingLoot:
    """Compare an observed walk with disappearance and a stable visible gold gain."""

    def __init__(self, index, hud, deadline, point=None, *, attempt=None, round_crop=None, coin=None, kind=None,
                 waypoint=0):
        self.index = index
        self.attempt = attempt
        self.round_crop = round_crop
        self.coin = coin
        self.kind = kind
        self.waypoint = waypoint
        self.gold = hud["gold"]
        self.economy = hud["level"], hud["xp"]
        self.deadline = deadline
        self.point = point
        self.previous_gain = None
        self.previously_absent = False

    def matches_target(self, frame, candidate):
        return (self.point is not None and self.round_crop is not None
                and self.kind == candidate.get("kind")
                and math.dist(self.point, candidate["point"]) <= frame.width * .008
                and PlanningAnchors.compare(self.round_crop, loot_round_crop(frame), .98))

    def observe(self, state, hud):
        gain = None
        if state == "absent" and hud.get("hudDetected") and type(hud.get("gold")) is int:
            if (hud.get("level"), hud.get("xp")) == self.economy and hud["gold"] > self.gold:
                gain = hud["gold"] - self.gold
        matches = gain is not None and gain == self.previous_gain
        visible_only = (self.point is not None and state == "absent" and self.previously_absent
                        and gain is None and hud.get("hudDetected") is True)
        self.previously_absent = state == "absent" and hud.get("hudDetected") is True
        self.previous_gain = gain
        status = "matches_proposal" if matches else "target_disappeared" if visible_only else "waiting"
        outcome = dict(status=status, plannedAt=self.index,
                       orbState=state, goldBefore=self.gold)
        if gain is not None:
            outcome.update(goldAfter=hud["gold"], goldDelta=gain)
        return outcome


class CaptureTimeout(RuntimeError):
    """Desktop capture did not return within the remaining observation budget."""


def bounded_capture(read, deadline):
    response = Future()
    if deadline <= time.perf_counter():
        raise CaptureTimeout("Desktop capture deadline already elapsed")

    def capture_frame():
        try:
            response.set_result(read())
        except Exception as error:
            response.set_exception(error)

    Thread(target=capture_frame, daemon=True).start()
    try:
        frame = response.result(timeout=max(0, deadline - time.perf_counter()))
        if time.perf_counter() >= deadline:
            raise TimeoutError
        return frame
    except TimeoutError as error:
        raise CaptureTimeout("Desktop capture exceeded its deadline") from error


def verify_planning_frame(capture, original, decision, *, recheck=None, context=None, read_frame=None,
                          bench_vacancy=None):
    fresh = (read_frame or capture.read)()
    return verify_captured_frame(fresh, original, decision, recheck=recheck, context=context,
                                 bench_vacancy=bench_vacancy)


def verify_captured_frame(fresh, original, decision, *, recheck=None, context=None, bench_vacancy=None):
    from tft_local_vision.inspection_layout import robin_inspection_layout
    if fresh is None or fresh.size != original.size:
        return "capture_changed_during_ocr"
    if context and (reason := context(fresh)):
        return reason
    # An occupied bench floor can appear before its health bar. It is above
    # the economy strip and may change without triggering the OCR retry.
    if (bench_vacancy is not None and decision.get("proposal", "").startswith("buy_")
            and not set(decision.get("verifiedEmptyBenchSlots", ())).intersection(bench_vacancy.empty_slots(fresh))):
        return "bench_vacancy_changed"
    width, height = fresh.size
    # Recheck shop cards, economy controls and the expanded player HP sidebar.
    for box in ((.17,.80,.81,1), (.92,.08,1,.78)):
        rect = tuple(round(v*n) for v,n in zip(box,(width,height,width,height)))
        if ImageChops.difference(original.crop(rect), fresh.crop(rect)).getbbox():
            if recheck is None:
                return "hud_changed_during_ocr"
            return recheck(fresh)
    targets = robin_inspection_layout(fresh)["targets"]
    if "rosterTargets" in decision and sorted(targets) != decision["rosterTargets"]:
        return "roster_changed_during_ocr"
    board = sum(k.startswith("hex:") for k in targets)
    if (board, len(targets)-board) != (decision["boardCandidates"], decision["benchCandidates"]):
        return "roster_changed_during_ocr"
    return None


def economy_boxes(profile):
    return [profile["gold"], profile["level"], (309/1280, 588/720, 344/1280, 606/720)]


def allows_loot_fallback(decision, *, live_normal, field=None):
    # A fallback opens a receipt window and can reset planning before frame two.
    return (not live_normal or decision.get("proposal") in (None, "hold")
            or (field or {}).get("reason") in {"empty_hex_unverified", "board_capacity_unverified",
                                               "unchanged_field_after_no_effect"})


def hud_text_unchanged(fresh, checked, boxes):
    sizes = (*fresh.size, *fresh.size)
    for box in boxes:
        rect = tuple(round(v*n) for v,n in zip(box, sizes))
        masks = [image.crop(rect).convert("L").point([0]*185 + [255]*71) for image in (fresh, checked)]
        if ImageChops.difference(*masks).getbbox():
            return False
    return True


def verify_shop_text_after_ocr(fresh, checked, decision, profile, context, *, bench_vacancy=None):
    """Check stable HUD text in one final frame so a slow OCR read can never authorize a stale click."""
    from tft_local_vision.inspection_layout import robin_inspection_layout

    if fresh is None or fresh.size != checked.size:
        return "capture_changed_during_ocr"
    if reason := context(fresh):
        return reason
    proposal = decision["proposal"]
    # The shared policy scores the whole shop, including alternatives to XP
    # and roll. Only compare text bands, not animated champion portraits.
    boxes = economy_boxes(profile) + profile["shop"] + profile["shop_price"]
    boxes.extend((249/1280, y/720, 270/1280, (y+20)/720) for y in (640, 691))
    if (proposal.startswith("buy_") and bench_vacancy is not None
            and not set(decision.get("verifiedEmptyBenchSlots", ())).intersection(bench_vacancy.empty_slots(fresh))):
        return "bench_vacancy_changed"
    if not hud_text_unchanged(fresh, checked, boxes):
        return "shop_text_changed_after_ocr"
    targets = robin_inspection_layout(fresh)["targets"]
    if sorted(targets) != decision.get("rosterTargets"):
        return "roster_changed_during_ocr"
    return None


def verify_field_refresh(fresh, checked, field, destination, decision, profile, context):
    """Revalidate a field intent from refreshed pixels without another full OCR pass."""
    if fresh is None or fresh.size != checked.size:
        return {"status": "replan", "reason": "capture_changed_during_ocr"}
    if reason := context(fresh):
        return {"status": "replan", "reason": reason}
    latest = destination.plan(fresh, decision)
    if latest.get("status") != "planned":
        return latest
    if latest.get("capacityEvidence") != field.get("capacityEvidence"):
        return {"status": "replan", "reason": "field_capacity_changed"}
    before, after = field["gesture"], latest["gesture"]
    same_endpoints = (before["target"] == after["target"]
                      and before["events"][-1]["at"] == after["events"][-1]["at"]
                      and math.dist(before["events"][0]["at"], after["events"][0]["at"]) <= fresh.width*.006)
    if not same_endpoints:
        return {"status": "replan", "reason": "field_endpoints_changed"}
    boxes = economy_boxes(profile) + profile["shop"] + profile["shop_price"]
    if not hud_text_unchanged(fresh, checked, boxes):
        return {"status": "replan", "reason": "field_hud_changed"}
    return dict(latest, destinationBox=list(destination.box))


def verify_changed_hud(fresh, original_hud, decision, read, model, *, bench_vacancy=None):
    from propose_hud_image import frame_proposal
    hud = read(fresh)
    if any(hud.get(key) != original_hud.get(key) for key in
           ("set", "hudDetected", "shopSlots", "gold", "level", "xp", "hp", "rerollPrice", "xpPrice")):
        return "hud_changed_during_ocr"
    latest = (frame_proposal(fresh, hud, model, bench_vacancy=bench_vacancy, plan_xp_batch="xpClicks" in decision)
              if bench_vacancy is not None or "xpClicks" in decision
              else frame_proposal(fresh, hud, model))
    if latest.get("proposal") != decision["proposal"]:
        return "proposal_changed_after_refresh"
    if latest.get("xpClicks", 1) != decision.get("xpClicks", 1):
        return "xp_count_changed_after_refresh"
    if latest.get("rosterTargets") != decision.get("rosterTargets"):
        return "roster_changed_during_ocr"
    if (bench_vacancy is not None and decision["proposal"].startswith("buy_")
            and not set(decision["verifiedEmptyBenchSlots"]).intersection(latest["verifiedEmptyBenchSlots"])):
        return "bench_vacancy_changed"
    if any(latest[key] != decision[key] for key in ("boardCandidates", "benchCandidates")):
        return "roster_changed_during_ocr"
    return None


class MatchResult:
    """Accept an unambiguous labeled rank on two consecutive result frames."""

    def __init__(self, references):
        self.references = references
        self.previous = None

    def observe(self, image, index, ocr_result=None):
        result_cues = [(rank, anchors) for rank, anchors in self.references
                       if image is not None and anchors.matches_anchor(image, anchors.anchors[0])]
        placements = {rank for rank, anchors in result_cues if anchors.matches_anchor(image, anchors.anchors[1])}
        if ocr_result is not None and ocr_result.get("placement") is not None:
            placements.add(ocr_result["placement"])
        if not placements:
            self.previous = None
            return {"placement": None, "confirmed": False} if result_cues or ocr_result is not None else None
        if len(placements) > 1:
            self.previous = None
            return {"placement": None, "confirmed": False, "ambiguous": True}
        rank = placements.pop()
        confirmed = self.previous == (index - 1, rank)
        self.previous = index, rank
        return {"placement": rank, "confirmed": confirmed}


class SessionEvidence:
    """Bounded visual evidence for a pinned window, including non-planning frames."""

    def __init__(self, directory, checkpoint, mode="dry_run"):
        self.mode = mode
        directory.mkdir(parents=True, exist_ok=False)
        self.directory = directory
        self.checkpoint = checkpoint
        self.frames = deque(maxlen=12)
        self.last_sample = None
        self.counts = Counter()
        self.match_result = None
        self.action_evidence = []
        self.log = (directory/"events.jsonl").open("x", encoding="utf-8")

    def save_action_frame(self, image, record, now):
        receipt = record.get("pbeReceipt") or record.get("liveReceipt")
        sent = record.get("executed")
        if not self.mode.startswith(("pbe_", "live_normal_")) or not (sent or receipt):
            return
        index = record["frame"]
        evidence = dict(frame=index, monotonicSeconds=now, kind="dispatch" if sent else "receipt",
                        actionFrame=index if sent else receipt["actionFrame"])
        if image is not None:
            directory = self.directory / "actions"
            directory.mkdir(exist_ok=True)
            filename = f"actions/frame-{index}.png"
            path = self.directory / filename
            image.save(path)
            evidence.update(file=filename, sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        self.action_evidence.append(evidence)

    def observe(self, image, record, now, *, dispatch_refresh=None):
        if dispatch_refresh is not None and record.get("executed"):
            verified_image, verified_at = dispatch_refresh
            self.save_action_frame(verified_image, record, verified_at)
        else:
            self.save_action_frame(image, record, now)
        self.log.write(json.dumps(record)+"\n")
        self.log.flush()
        self.counts["samples"] += 1
        if record.get("executed"):
            self.counts["executed"] += 1
            if record.get("decisionSource") in ("loot_fallback", "augment_teacher_cache", "augment_visible_fallback"):
                self.counts["fallback"] += 1
        if record.get("recovery", {}).get("status") == "resumed":
            self.counts["dispatchRecoveries"] += 1
        if record.get("dispatchSkipped"):
            self.counts["dispatchSkipped"] += 1
        if receipt := record.get("pbeReceipt"):
            self.counts["pbeConfirmed" if receipt["confirmed"] else "pbeUnconfirmed"] += 1
        if receipt := record.get("liveReceipt"):
            self.counts["liveConfirmed" if receipt["confirmed"] else "liveUnconfirmed"] += 1
        if (result := record.get("matchResult")) and result["confirmed"]:
            self.match_result = dict(result, frame=record["frame"], corroboratingFrame=record["frame"] - 1)
        for name in ("fieldPlan", "shopPlan"):
            if record.get(name, {}).get("status") == "planned":
                self.counts[name] += 1
        for result in (record.get("fieldOutcome"), record.get("shopPlan", {}).get("observedOutcome"),
                       record.get("unresolvedFieldPlan"), record.get("unresolvedPlan")):
            if result and result["status"] != "waiting":
                self.counts[result["status"]] += 1
        if image is None:
            return
        sample = (record["frame"], now, image)
        if record.get("matchResult") or self.last_sample is None or now-self.last_sample >= 0.5:
            self.frames.append(sample)
            self.last_sample = now
        self.latest = sample

    def finish(self, reason, *, dispatch_stopped_reason=None):
        self.log.close()
        if self.frames and self.frames[-1][0] != self.latest[0]:
            self.frames.append(self.latest)
        evidence = []
        for index, timestamp, image in self.frames:
            filename = f"frame-{index}.png"
            path = self.directory/filename
            image.save(path)
            evidence.append(dict(frame=index, monotonicSeconds=timestamp, file=filename,
                                 sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
        summary = dict(mode=self.mode, checkpointSha256=self.checkpoint, stopReason=reason,
                       counts=dict(self.counts), executedActions=self.counts["executed"],
                       placement=self.match_result["placement"] if self.match_result else None,
                       interventions=None,
                       fallbackActions=self.counts["fallback"] if self.mode.startswith(("pbe_", "live_normal_")) else None,
                       finalFrames=evidence)
        if dispatch_stopped_reason is not None:
            summary["dispatchStoppedReason"] = dispatch_stopped_reason
        if self.match_result:
            summary["matchResult"] = self.match_result
        if self.action_evidence:
            summary["actionEvidence"] = self.action_evidence
        (self.directory/"summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")


def dispatch_local(canvas, capture, plan):
    """Send Tk events to the same test widget that provided the captured image."""
    import os
    if (capture.pid != os.getpid() or canvas.winfo_id() != capture.hwnd
            or not capture.same_window()):
        raise RuntimeError("Local test widget no longer owns the captured window")
    gesture = plan["gesture"]
    events = {"down": "<ButtonPress-1>", "move": "<B1-Motion>", "up": "<ButtonRelease-1>"}
    if gesture["action"] not in ("position", "buy", "buy-xp", "reroll"):
        raise ValueError("Unsupported local gesture")
    for event in gesture["events"]:
        x, y = event["at"]
        canvas.event_generate(events[event["event"]], x=x, y=y)
    canvas.update_idletasks()
    gesture["executed"] = True


def student_parser():
    p = argparse.ArgumentParser(description=__doc__)
    pbe = p.add_mutually_exclusive_group()
    pbe.add_argument("--pbe-single-action", dest="pbe_max_actions", action="store_const", const=1,
                     help="send one gesture to the verified PBE game and wait for HUD feedback")
    pbe.add_argument("--live-normal-single-action", action="store_true",
                     help="send one gesture in the authorized TFT Live Normal match and await HUD feedback")
    pbe.add_argument("--live-normal-max-actions", type=int,
                     help="maximum verified gestures in the authorized TFT Live Normal match")
    p.add_argument("--live-normal-observe-after-stop", action="store_true",
                   help="keep observing after Live Normal permanently stops dispatching for this session")
    p.add_argument("--live-normal-recover", action="store_true",
                   help="resume with fresh planning evidence after a capture or receipt gap")
    p.add_argument("--live-normal-observe-only", action="store_true",
                   help="observe a known Live Normal match with mouse dispatch disabled from the first frame")
    pbe.add_argument("--pbe-max-actions", type=int,
                     help="maximum gestures in PBE, each gated by confirmation of the previous gesture")
    p.add_argument("--ocr-worker", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--window-handle", type=lambda v: int(v, 0))
    p.add_argument("--checkpoint", type=Path)
    p.add_argument("--wsl-distro", help="use this WSL distro's installed Tesseract and Python")
    p.add_argument("--max-refresh-age-ms", type=float, default=250,
                   help="maximum age of the final capture for a dry-run shop plan")
    p.add_argument("--samples", type=int, default=1)
    p.add_argument("--self-planning", action="store_true", help="operator has selected a self-planning window")
    p.add_argument("--planning-reference", type=Path, help="labeled own-board planning screenshot")
    p.add_argument("--empty-bench-reference", type=Path, help="labeled own-board screenshot with an empty bench")
    p.add_argument("--additional-empty-bench-reference", type=Path, action="append", default=[],
                   help="labeled empty-bench screenshot of another arena; empty slots are the union")
    p.add_argument("--view-box", type=int, nargs=4, help="own-board indicator L T R B in reference pixels")
    p.add_argument("--phase-box", type=int, nargs=4, help="planning indicator L T R B in reference pixels")
    p.add_argument("--empty-hex-box", type=int, nargs=4,
                   help="labeled empty own-board cell in planning reference, L T R B with drop point at center")
    p.add_argument("--field-capacity-box", type=int, nargs=4,
                   help="labeled highlighted capacity cue L T R B on the same planning reference")
    p.add_argument("--additional-empty-hex-box", action="append", type=int, nargs=4, default=[],
                   help="additional labeled empty cell in the same reference, tried in argument order")
    p.add_argument("--labeled-empty-hex", action="append", type=int, nargs=5, default=[],
                   help="planning reference index (0 is primary) and confirmed empty cell L T R B")
    p.add_argument("--field-feedback-ms", type=float, default=1500,
                   help="maximum time to associate observed movement with a dry-run drag plan")
    p.add_argument("--evidence-dir", type=Path, help="new directory for events and sampled final window frames")
    p.add_argument("--additional-planning-reference", action="append", type=Path, default=[],
                   help="additional labeled self-planning image for the same layout")
    p.add_argument("--pbe-augment-badges", type=Path, help="opt in with a JSON mapping of augment names to badge images and boxes")
    p.add_argument("--augment-teacher-cache", type=Path, help="offline stage and offer decisions from the teacher")
    p.add_argument("--pbe-pickup-loot", action="store_true", help="opt in to a calibrated PBE loot fallback")
    p.add_argument("--loot-manifest", type=Path, help="per-class local loot templates and dispatch eligibility")
    p.add_argument("--loot-reference", type=Path, help="screenshot containing one labeled blue loot orb")
    p.add_argument("--loot-reference-box", type=int, nargs=4, help="orb crop L T R B in the loot reference")
    p.add_argument("--loot-search-box", type=int, nargs=4, help="board-only search area L T R B")
    p.add_argument("--result-reference", action="append", nargs=2, default=[], metavar=("PLACEMENT", "IMAGE"),
                   help="reference labeled with its visible result placement (1 through 8)")
    p.add_argument("--result-title-box", type=int, nargs=4,
                   help="static result-screen cue L T R B in reference pixels")
    p.add_argument("--result-rank-box", type=int, nargs=4,
                   help="displayed placement cue L T R B in reference pixels")
    p.add_argument("--anchor-correlation", type=float, help="opt in to normalized grayscale matching (0,1]")
    p.add_argument("--shop-feedback-ms", type=float, default=3000,
                   help="maximum wait for captured feedback after a local fixture shop gesture")
    return p


def main(*, local_canvas=None, argv=None, frame_sink=None, stop_requested=None, recovery_seed=None,
         planning_calibration=None):
    p = student_parser()
    args = p.parse_args(argv)
    live_normal = args.live_normal_single_action or args.live_normal_max_actions is not None
    if (args.live_normal_observe_after_stop or args.live_normal_observe_only or args.live_normal_recover) and not live_normal:
        p.error("Live observation options require a Live Normal action mode")
    if live_normal:
        args.pbe_max_actions = 1 if args.live_normal_single_action else args.live_normal_max_actions
    if args.ocr_worker:
        return ocr_worker()
    if not math.isfinite(args.max_refresh_age_ms) or args.max_refresh_age_ms <= 0:
        p.error("--max-refresh-age-ms must be positive and finite")
    if not math.isfinite(args.shop_feedback_ms) or args.shop_feedback_ms <= 0:
        p.error("--shop-feedback-ms must be positive and finite")
    if not math.isfinite(args.field_feedback_ms) or args.field_feedback_ms <= 0:
        p.error("--field-feedback-ms must be positive and finite")
    if not args.window_handle or not args.checkpoint or not args.self_planning or args.samples < 1:
        p.error("Specify HWND, checkpoint, --self-planning and a positive sample count")
    if not args.planning_reference or not args.view_box or not args.phase_box:
        p.error("Supply a labeled --planning-reference, --view-box and --phase-box")
    if args.pbe_max_actions is not None and args.pbe_max_actions < 1:
        p.error("--pbe-max-actions must be positive")
    if args.pbe_max_actions and (local_canvas is not None or not args.evidence_dir or args.samples < 3):
        p.error("A PBE pilot requires a new evidence directory and at least three samples")
    try:
        anchors, destinations = planning_targets(args) if planning_calibration is None else planning_calibration
    except (OSError, ValueError) as error:
        p.error(str(error))
    result_references = []
    if args.result_reference:
        if not args.result_title_box or not args.result_rank_box or not args.evidence_dir:
            p.error("Result references require title and rank boxes and a new evidence directory")
        left, top, right, bottom = args.result_title_box
        x1, y1, x2, y2 = args.result_rank_box
        if max(left, x1) < min(right, x2) and max(top, y1) < min(bottom, y2):
            p.error("Result title and placement boxes must not overlap")
        for rank, filename in args.result_reference:
            if rank not in tuple(map(str, range(1, 9))):
                p.error("Result placement must be between 1 and 8")
            try:
                with Image.open(filename) as reference:
                    result_references.append((int(rank), PlanningAnchors(
                        reference, args.result_title_box, args.result_rank_box)))
            except (ValueError, OSError) as error:
                p.error(str(error))
    match_result = MatchResult(result_references)
    loot_orb = None
    if args.loot_manifest and args.loot_reference:
        p.error("Choose a loot manifest or one legacy blue loot reference")
    if args.loot_manifest:
        from tft_local_vision.loot_orb import LootRegistry
        try:
            loot_orb = LootRegistry.load(args.loot_manifest)
        except (ValueError, OSError, KeyError, TypeError) as error:
            p.error(str(error))
    if any((args.loot_reference, args.loot_reference_box, args.loot_search_box)):
        if not all((args.loot_reference, args.loot_reference_box, args.loot_search_box)):
            p.error("Loot observation requires a reference, a loot crop and a board search area")
        from tft_local_vision.loot_orb import BlueLootOrb

        try:
            with Image.open(args.loot_reference) as reference:
                loot_orb = BlueLootOrb(reference, args.loot_reference_box, args.loot_search_box)
        except (ValueError, OSError) as error:
            p.error(str(error))
    if args.pbe_pickup_loot and (not args.pbe_max_actions or not loot_orb):
        p.error("Loot actions require PBE action mode and calibrated loot observation")
    import numpy as np
    sys.path.insert(0, str(ROOT/"tft-sim/scripts"))
    from propose_hud_image import frame_proposal
    from replay_hud_purchase import ShopObserver
    from normal_shop_steps import NormalShopSteps, receipt_can_score, round_token
    from tft_local_vision.inspection_layout import robin_inspection_layout
    profile = json.loads(PROFILE.read_text())
    observer = ShopObserver(profile["shop"])
    from augment_teacher_cache import AugmentTeacherCache
    from pbe_mouse import DispatchRefused, PbeMouse
    from tft_hud_ocr.augment_choices import HEADER, TITLES, crop, shows_augment_layout
    from tft_hud_ocr.match_result import shows_match_result
    from tft_local_vision.loot_receipt import PickupReceipt, inventory_slots
    from tft_local_vision.inspection_layout import BenchVacancy

    bench_vacancy = None
    if args.empty_bench_reference:
        benches = []
        for path in [args.empty_bench_reference, *args.additional_empty_bench_reference]:
            try:
                with Image.open(path) as reference:
                    benches.append(BenchVacancy(reference))
            except (ValueError, OSError) as error:
                p.error(str(error))
        bench_vacancy = benches[0] if len(benches) == 1 else UnionBenchVacancy(benches)

    def propose(image, hud, model):
        if bench_vacancy is None and not live_normal:
            return frame_proposal(image, hud, model)
        return frame_proposal(image, hud, model, bench_vacancy=bench_vacancy, plan_xp_batch=live_normal)

    try:
        augment_teacher = AugmentTeacherCache(args.augment_teacher_cache) if args.augment_teacher_cache else None
    except (ValueError, OSError) as error:
        p.error(str(error))
    augment_badges = {}
    if args.pbe_augment_badges:
        if not args.pbe_max_actions or augment_teacher is None:
            p.error("Augment dispatch requires PBE action mode and a teacher cache")
        try:
            badge_path = args.pbe_augment_badges
            for title, badge in json.loads(badge_path.read_bytes()).items():
                with Image.open(badge_path.parent / badge["image"]) as image:
                    augment_badges[title] = AugmentBadge(image, badge["box"])
        except (ValueError, OSError, KeyError, TypeError, AttributeError) as error:
            p.error(str(error))
    backend = "screen" if args.pbe_max_actions else "window"
    capture_type = runpy.run_path(str(ROOT/"scripts/hud-reader.py"))["WindowCapture"]
    capture = capture_type(backend, args.window_handle)
    observation_capture = (capture_type("window", args.window_handle)
                           if args.live_normal_observe_only or args.live_normal_observe_after_stop else None)
    pbe_mouse = None
    if args.pbe_max_actions:
        try:
            pbe_mouse = PbeMouse(capture, live_normal=True) if live_normal else PbeMouse(capture)
        except DispatchRefused as error:
            p.error(str(error))
    model_bytes = args.checkpoint.read_bytes()
    checkpoint_hash = hashlib.sha256(model_bytes).hexdigest()
    with np.load(io.BytesIO(model_bytes), allow_pickle=False) as saved, live_reader(args.wsl_distro, args.live_normal_recover) as read:
        model = {k: saved[k] for k in ("w","v")}
        shop_steps = NormalShopSteps(model) if live_normal else None
        pending_field = None
        last_field_no_effect = None
        pending_loot = None
        loot_no_effect = []
        pending_augment = None
        shop_deadline = None
        last_shop_receipt_frame_at = None
        mode = ("pbe_single_action" if args.pbe_max_actions == 1 else "pbe_batch") if pbe_mouse else (
            "local_fixture" if local_canvas is not None else "dry_run")
        if live_normal:
            mode = "live_normal_single_action" if args.pbe_max_actions == 1 else "live_normal_batch"
        receipt_key = "liveReceipt" if live_normal else "pbeReceipt"
        active_pbe_action = None
        confirmed_pbe_actions = 0
        evidence = SessionEvidence(args.evidence_dir, checkpoint_hash, mode) if args.evidence_dir else None
        stop_reason = "interrupted"
        dispatch_stopped_reason = "observation_requested" if args.live_normal_observe_only else None
        capture_gap_started = None
        recovery = LiveRecovery() if args.live_normal_recover else None
        # Keep this history across observer resets, view gaps and receipt recovery.
        roster_history = NormalRosterHistory(resumed=recovery_seed is not None) if live_normal else None
        if recovery is not None and recovery_seed is not None:
            hud_key = hud_recovery_key(recovery_seed.get("hud") or {})
            if recovery_seed.get("augmentVisibleFallback"):
                choice_hud = {"augmentChoices": recovery_seed.get("augmentChoices")}
                if titles := visible_augment_menu(choice_hud):
                    hud_key = ("augment", *titles)
            recovery.begin("operator_handoff", hud_key)
        active_hud_key = None

        capture_source = backend

        def read_frame(*, allow_window_capture=False):
            nonlocal capture_source
            if not pbe_mouse:
                return capture.read()
            deadline = time.perf_counter() + (1.5 if live_normal else 1)
            if shop_deadline is not None:
                deadline = min(deadline, shop_deadline)
            if pending_field is not None and not args.live_normal_recover:
                deadline = min(deadline, pending_field.started + args.field_feedback_ms/1000)
            if pending_loot is not None and not args.live_normal_recover:
                deadline = min(deadline, pending_loot.deadline)
            if pending_augment is not None and pending_augment.badge is not None:
                deadline = min(deadline, pending_augment.deadline)
            def read_with_source():
                foreground = capture.read()
                if foreground is not None or not allow_window_capture or observation_capture is None:
                    return foreground, "screen"
                return observation_capture.read(), "window"

            image, capture_source = bounded_capture(read_with_source, deadline)
            return image

        dispatch_refresh = None

        def refresh_for_dispatch():
            nonlocal dispatch_refresh
            fresh = read_frame()
            if fresh is not None:
                dispatch_refresh = fresh, time.perf_counter()
            return fresh

        try:
            for index in range(args.samples):
                if stop_requested and stop_requested():
                    stop_reason = "operator_stop"
                    break
                dispatch_refresh = None
                start = time.perf_counter()
                capture_error = None
                capture_timed_out = False
                try:
                    image = read_frame(allow_window_capture=True)
                except CaptureTimeout as error:
                    image, capture_error = None, str(error)
                    capture_timed_out = True
                except OSError as error:
                    image, capture_error = None, str(error)
                captured = time.perf_counter()
                if frame_sink is not None:
                    frame_sink(image, captured)
                if image is None and capture_gap_started is None:
                    capture_gap_started = captured
                record = dict(frame=index, windowHandle=capture.hwnd, windowPid=capture.pid,
                              checkpointSha256=checkpoint_hash, executed=False, mode=mode,
                              captureSource=capture_source if image is not None else None)
                if image is not None and capture_gap_started is not None:
                    record["captureGapRecoveredMs"] = round((captured - capture_gap_started)*1000)
                    capture_gap_started = None
                ocr_result = None
                if image is not None and shows_match_result(image):
                    ocr_result = read(image, deadline=shop_deadline).get("matchResult")
                result = match_result.observe(image, index, ocr_result)
                if result:
                    record["matchResult"] = result
                    record["captureMonotonicSeconds"] = captured
                    if result["confirmed"] or index+1 == args.samples:
                        stop_reason = "match_result_confirmed" if result["confirmed"] else "sample_limit"
                        if final := observer.finish(stop_reason):
                            record["unresolvedPlan"] = final
                        if pending_field:
                            record["unresolvedFieldPlan"] = dict(plannedAt=pending_field.index,
                                                                  status="unknown", reason=stop_reason)
                        if active_pbe_action is not None:
                            record[receipt_key] = {"actionFrame": active_pbe_action, "confirmed": False}
                    if evidence:
                        evidence.observe(image, record, captured)
                    print(json.dumps(record), flush=True)
                    if result["confirmed"]:
                        break
                    continue
                if dispatch_stopped_reason is not None and image is not None:
                    record.update(missing="observation_only", captureMonotonicSeconds=captured,
                                  dispatchStoppedReason=dispatch_stopped_reason)
                    evidence.observe(image, record, captured)
                    print(json.dumps(record), flush=True)
                    time.sleep(.25)
                    continue
                if recovery is not None and recovery.reason is not None:
                    decision = {}
                    key = None
                    if image is not None and capture.same_window():
                        hud = read(image)
                        record["hud"] = hud
                        if titles := visible_augment_menu(hud):
                            decision = {"augmentChoices": titles}
                            if capture_source == "screen":
                                key = ("augment", *titles)
                        else:
                            decision = propose(image, hud, model)
                            if capture_source == "screen" and not anchors.check(image):
                                key = hud_recovery_key(hud)
                    record["advisoryDecision"] = decision
                    recovered = recovery.observe(key)
                    record["recovery"] = {"reason": recovery.reason, "status": "resumed" if recovered else "waiting"}
                    if not recovered:
                        record["missing"] = ("window_lost" if capture.lost else
                                             "capture_unavailable" if image is None else
                                             hud.get("scanError", "recovery_waiting"))
                    else:
                        recovery.reason = None
                        observer = ShopObserver(observer.boxes)
                    record["captureMonotonicSeconds"] = captured
                    evidence.observe(image, record, captured)
                    print(json.dumps(record), flush=True)
                    if capture.lost:
                        stop_reason = "window_lost"
                        break
                    if not recovered:
                        time.sleep(.25)
                    continue
                if image is not None and live_normal and capture_source == "window":
                    record["missing"] = "foreground_unavailable"
                    if observer.pending is not None:
                        record["unresolvedPlan"] = observer.finish(record["missing"])
                    observer = ShopObserver(observer.boxes)
                elif image is None:
                    record["missing"] = ("capture_timeout" if capture_timed_out else
                                         "window_lost" if capture.lost else "capture_unavailable")
                    if capture_error:
                        record["captureError"] = capture_error
                elif pending_augment is not None:
                    planning_visible = not shows_augment_layout(image) and not anchors.check(image)
                    if not planning_visible and pending_augment.panel_receipt_allowed and not shows_augment_layout(image):
                        feedback_hud = read(image, deadline=time.perf_counter()+.5)
                        planning_visible = feedback_hud.get("hudDetected") is True and not feedback_hud.get("augmentChoices")
                    record["augmentOutcome"] = pending_augment.observe(image, planning_visible)
                    if captured >= pending_augment.deadline and record["augmentOutcome"]["status"] == "waiting":
                        record["augmentOutcome"].update(status="unknown", reason="augment_feedback_timeout")
                    if record["augmentOutcome"]["status"] != "waiting":
                        pending_augment = None
                elif shows_augment_layout(image):
                    record["missing"] = "augment_choice_screen"
                    choice_hud = read(image, deadline=shop_deadline)
                    record["augmentStage"] = choice_hud.get("augmentStage")
                    record["augmentChoices"] = choice_hud.get("augmentChoices")
                    if augment_teacher is not None:
                        record["augmentDecision"] = augment_teacher.propose(
                            record["augmentStage"], record["augmentChoices"])
                    elif recovery is not None and visible_augment_menu(choice_hud):
                        record["augmentVisibleFallback"] = next(choice for choice in record["augmentChoices"]
                                                                 if choice.get("title"))
                    record["unresolvedPlan"] = observer.finish("augment_choice_screen")
                    observer = ShopObserver(observer.boxes)
                elif (reason := anchors.check(image)) and not (
                        live_normal and shop_deadline is not None and observer.pending is not None
                        and (reason == "phase_unverified" or (
                            reason == "view_unverified" and observer.pending[1].startswith("shop:")
                            and observer.unchanged_receipts < 2))):
                    record["missing"] = reason
                    preserve_evidence = (live_normal and reason == "view_unverified"
                                         and last_shop_receipt_frame_at is not None
                                         and captured-last_shop_receipt_frame_at <= 1)
                    record["unresolvedPlan"] = observer.finish(reason, allow_no_effect=preserve_evidence)
                    if live_normal:
                        observer.previous = None
                    else:
                        observer = ShopObserver(observer.boxes)
                # Two unchanged reads do not rule out a delayed visible purchase.
                # Keep the full deadline shared with the step dispatcher.
                elif shop_deadline is not None and captured >= shop_deadline:
                    record["unresolvedPlan"] = observer.finish("shop_feedback_timeout", allow_no_effect=(
                        live_normal and last_shop_receipt_frame_at is not None and captured-last_shop_receipt_frame_at <= 1))
                elif live_normal and shop_deadline is not None and observer.pending is not None:
                    if reason:
                        record["planningBlocked"] = reason
                    receipt_hud = read(image, deadline=shop_deadline)
                    last_shop_receipt_frame_at = captured
                    receipt_hud["resolution"] = list(image.size)
                    receipt_decision = {}
                    if not reason and capture.same_window():
                        if shop_steps.session is not None and receipt_can_score(receipt_hud):
                            receipt_decision = propose(image, receipt_hud, model)
                        elif observer.pending[1].startswith("shop:"):
                            receipt_decision = dict(rosterTargets=sorted(robin_inspection_layout(image)["targets"]))
                    record.update(hud=receipt_hud, shopPlan=observer.feed(
                        index, receipt_hud, receipt_decision, wait_for_incomplete=True, receipt_only=True))
                    if observed := record["shopPlan"].get("observedOutcome"):
                        shop_steps.observe(record, observer, observed, round_token(loot_round_crop(image)),
                                           captured, receipt_decision)
                elif pending_loot is not None:
                    state, _ = loot_orb.observe(image, near=pending_loot.point, allow_multiple=args.live_normal_recover,
                                                expected=pending_loot.kind)
                    hud = read(image, deadline=pending_loot.deadline) if state == "absent" else {}
                    if pending_loot.attempt is not None:
                        coin = None
                        if state == "absent":
                            coin = loot_orb.find(image, expected="loose_coin", allow_multiple=True)
                        spawned_coin = bool(coin and pending_loot.attempt.target != "loot:loose_coin"
                                            and pending_loot.coin is None
                                            and math.dist(coin["point"], pending_loot.point) <= image.width * .05)
                        record["lootOutcome"] = pending_loot.attempt.update(
                            index, state, hud, same_round=PlanningAnchors.compare(pending_loot.round_crop, loot_round_crop(image), .98),
                            spawned_coin=spawned_coin, expired=time.perf_counter() >= pending_loot.deadline,
                            inventory=inventory_slots(image) if live_normal and state == "absent" else None)
                    else:
                        record["lootOutcome"] = pending_loot.observe(state, hud)
                    if captured >= pending_loot.deadline and record["lootOutcome"]["status"] == "waiting":
                        record["lootOutcome"].update(status="unknown", reason="loot_feedback_timeout")
                    if live_normal and record["lootOutcome"]["status"] == "no_observed_effect":
                        loot_no_effect.append(pending_loot)
                        del loot_no_effect[:-32]
                    if record["lootOutcome"]["status"] != "waiting":
                        pending_loot = None
                elif pending_field is not None:
                    outcome = pending_field.observe(image, pending_field.destination, captured, args.field_feedback_ms,
                                                    allow_no_effect=args.live_normal_recover)
                    record["fieldOutcome"] = outcome
                    if outcome["status"] == "no_observed_effect":
                        last_field_no_effect = pending_field.signature
                    if outcome["status"] != "waiting":
                        pending_field = None
                else:
                    if loot_orb and args.loot_manifest:
                        exhausted = [(attempt.kind, attempt.point) for attempt in loot_no_effect
                                     if loot_walk_point({"point": attempt.point}, image.size, live_normal=live_normal,
                                                        attempt=attempt.waypoint+1) is None
                                     and PlanningAnchors.compare(attempt.round_crop, loot_round_crop(image), .98)]
                        record["lootCandidate"], record["lootShadowCandidate"] = loot_orb.planning_candidates(
                            image, allow_multiple=args.live_normal_recover, excluded=exhausted)
                        if exhausted:
                            record["exhaustedLootTargets"] = len(exhausted)
                    elif loot_orb:
                        record["lootCandidate"] = loot_orb.find(image, allow_multiple=args.live_normal_recover)
                    hud = read(image, deadline=shop_deadline) if shop_deadline is not None else read(image)
                    recognized = time.perf_counter()
                    decision = (propose(image, hud, model) if capture.same_window()
                                else {"missing": "window_lost"})
                    policy_end = time.perf_counter()
                    hud["resolution"] = list(image.size)
                    purchase_block = roster_history.observe(decision) if roster_history is not None else None
                    def verify():
                        if purchase_block:
                            return purchase_block
                        refreshed_at = time.perf_counter()
                        def recheck(fresh):
                            started = time.perf_counter()
                            reason = verify_changed_hud(fresh, hud, decision, read, model, bench_vacancy=bench_vacancy)
                            record["refreshMs"] = round((time.perf_counter()-started)*1000,2)
                            if not capture.same_window():
                                return "window_lost"
                            return reason
                        reason = verify_planning_frame(capture, image, decision, recheck=recheck,
                                                       context=anchors.check, read_frame=refresh_for_dispatch,
                                                       bench_vacancy=bench_vacancy)
                        age_ms = (time.perf_counter()-refreshed_at)*1000
                        if reason is None and age_ms > args.max_refresh_age_ms and dispatch_refresh is not None:
                            checked, _ = dispatch_refresh
                            latest = refresh_for_dispatch()
                            reason = verify_shop_text_after_ocr(latest, checked, decision, profile, anchors.check,
                                                               bench_vacancy=bench_vacancy)
                            if latest is not None:
                                age_ms = (time.perf_counter()-dispatch_refresh[1])*1000
                        record["refreshAgeMs"] = round(age_ms,2)
                        return reason or ("refresh_expired" if age_ms > args.max_refresh_age_ms else None)
                    plan = observer.feed(index, hud, decision, verify, wait_for_incomplete=shop_deadline is not None)
                    if observer.pending is None and decision.get("proposal", "").startswith("field_"):
                        destination, field = select_field_destination(destinations, image, decision)
                        if field["status"] == "planned":
                            latest = refresh_for_dispatch()
                            field = verify_field_refresh(latest, image, field, destination, decision, profile, anchors.check)
                            if not capture.same_window():
                                field = {"status": "replan", "reason": "window_lost"}
                            elif field["status"] == "planned" and dispatch_refresh is not None:
                                age = (time.perf_counter() - dispatch_refresh[1])*1000
                                record["fieldRefreshAgeMs"] = round(age, 2)
                                if age > args.max_refresh_age_ms:
                                    field = {"status": "replan", "reason": "refresh_expired"}
                        if field["status"] == "planned":
                            gesture = field["gesture"]
                            signature = (tuple(decision["rosterTargets"]), hud_recovery_key(hud),
                                         gesture["target"], tuple(destination.box), loot_round_crop(image).tobytes())
                            if signature == last_field_no_effect:
                                field = {"status": "replan", "reason": "unchanged_field_after_no_effect"}
                            else:
                                pending_field = PendingField(index, decision["rosterTargets"], gesture["target"],
                                                             time.perf_counter(), destination, signature=signature)
                        record["fieldPlan"] = field
                    record.update(hud=hud, decision=decision, shopPlan=plan, ocrMs=round((recognized-captured)*1000,2),
                                  policyMs=round((policy_end-recognized)*1000,2),
                                  planMs=round((time.perf_counter()-policy_end)*1000,2))
                    if shop_steps is not None and plan["status"] == "planned":
                        checked = dispatch_refresh[1] if dispatch_refresh else None
                        stage = round_token(loot_round_crop(image))
                        latest_stage = round_token(loot_round_crop(dispatch_refresh[0])) if dispatch_refresh else None
                        shop_steps.prepare(record, observer, captured, checked, stage, latest_stage)
                if recovery is not None and "missing" in record and image is not None and "hud" not in record:
                    if record["missing"] in {"view_unverified", "phase_unverified", "foreground_unavailable"}:
                        hud = read(image)
                        record["hud"] = hud
                        record["advisoryDecision"] = propose(image, hud, model)
                feedback = record.get("unresolvedPlan") or record.get("shopPlan", {}).get("observedOutcome")
                if roster_history is not None and feedback:
                    roster_history.receipt(feedback)
                if shop_steps is not None and ("unresolvedPlan" in record or "missing" in record):
                    shop_steps.reset()
                shop_failed = False
                if shop_deadline is not None and (feedback or "missing" in record):
                    shop_deadline = None
                    shop_failed = not feedback or feedback["status"] not in ("matches_proposal", "no_observed_effect")
                    if shop_failed:
                        stop_reason = (feedback or {}).get("reason") or record.get("missing") or feedback["status"]
                        for name in ("shopPlan", "fieldPlan"):
                            candidate = record.get(name, {})
                            if candidate.get("status") == "planned":
                                candidate.update(status="replan", reason="shop_feedback_unconfirmed")
                        if observer.pending and observer.pending[0] == index:
                            observer.pending = None
                        if pending_field and pending_field.index == index:
                            pending_field = None
                field_feedback = (record.get("augmentOutcome") or record.get("fieldOutcome")
                                  or record.get("lootOutcome"))
                pbe_receipt = active_pbe_action is not None and (
                    feedback or "missing" in record or (field_feedback and field_feedback["status"] != "waiting"))
                pilot_finished = False
                if pbe_receipt:
                    receipt = feedback or field_feedback or {}
                    confirmed = (receipt.get("plannedAt") == active_pbe_action
                                 and receipt.get("status") == "matches_proposal")
                    known_no_effect = (live_normal and receipt.get("plannedAt") == active_pbe_action
                                       and receipt.get("status") == "no_observed_effect")
                    if confirmed:
                        confirmed_pbe_actions += 1
                    record[receipt_key] = {"actionFrame": active_pbe_action, "confirmed": confirmed}
                    visible_transition = live_normal and receipt.get("status") in {
                        "panel_resolved", "target_disappeared", "coins_pending", "ambiguous_reward", "gold_source_unverified",
                    }
                    if known_no_effect or visible_transition:
                        record[receipt_key]["outcome"] = receipt["status"]
                    active_pbe_action = None
                    pilot_finished = (not (confirmed or known_no_effect or visible_transition)
                                      or confirmed_pbe_actions >= args.pbe_max_actions)
                    if pilot_finished:
                        if confirmed:
                            stop_reason = "live_action_confirmed" if live_normal else "pbe_action_confirmed"
                        elif not shop_failed:
                            stop_reason = (receipt.get("reason") or record.get("missing") or
                                           ("live_action_unconfirmed" if live_normal else "pbe_action_unconfirmed"))
                    # An action proposed in the receipt frame still needs a fresh planning frame.
                    if observer.pending and observer.pending[0] == index:
                        observer.pending = None
                        observer.last_plan = None
                    if pending_field and pending_field.index == index:
                        pending_field = None
                dispatch_failed = False
                pbe_ready = pbe_mouse and active_pbe_action is None and not pbe_receipt
                if (local_canvas is not None or pbe_ready) and not shop_failed:
                    action = record.get("fieldPlan") or record.get("shopPlan", {})
                    choice = record.get("augmentDecision")
                    badge = augment_badges.get(choice["title"]) if choice else None
                    if badge is not None and index+1 < args.samples and not badge.matches(image):
                        fresh = refresh_for_dispatch()
                        if fresh is not None and shows_augment_layout(fresh) and not badge.matches(fresh):
                            new_choices = read(fresh)
                            renewed = augment_teacher.propose(new_choices.get("augmentStage"),
                                                             new_choices.get("augmentChoices"))
                            if (renewed == choice and new_choices.get("augmentStage") == record["augmentStage"]
                                    and new_choices.get("augmentChoices") == record["augmentChoices"]
                                    and (time.perf_counter()-dispatch_refresh[1])*1000 <= args.max_refresh_age_ms):
                                from client_gesture import plan_gesture

                                target = f"augment:{choice['slot']}"
                                layout = {"size": list(fresh.size), "targets": {target: choice["point"]}}
                                action = {"status": "planned", "gesture": plan_gesture(layout, "choose", target)}
                                record["augmentPlan"] = action
                                record["decisionSource"] = "augment_teacher_cache"
                    if (option := record.get("augmentVisibleFallback")) and index+1 < args.samples:
                        fresh = refresh_for_dispatch()
                        bands = (HEADER, *TITLES)
                        if fresh is not None and shows_augment_layout(fresh) and all(
                                PlanningAnchors.compare(crop(image, box), crop(fresh, box), .94) for box in bands):
                            from client_gesture import plan_gesture

                            target = f"augment:{option['slot']}"
                            layout = {"size": list(fresh.size), "targets": {target: option["point"]}}
                            action = {"status": "planned", "gesture": plan_gesture(layout, "choose", target)}
                            record["augmentPlan"] = action
                            record["decisionSource"] = "augment_visible_fallback"
                            badge = VisibleChoiceBadge.from_menu(fresh, option["slot"])
                    candidate = record.get("lootCandidate")
                    previous = next((attempt for attempt in reversed(loot_no_effect)
                                     if candidate and attempt.matches_target(image, candidate)), None)
                    waypoint = previous.waypoint+1 if previous else 0
                    if candidate and loot_walk_point(candidate, image.size, live_normal=live_normal,
                                                      attempt=waypoint) is None:
                        record["lootSkip"] = "nearby_waypoints_exhausted"
                        candidate = None
                    if (args.pbe_pickup_loot and index+1 < args.samples and action.get("status") != "planned"
                            and allows_loot_fallback(record.get("decision", {}), live_normal=live_normal,
                                                     field=record.get("fieldPlan"))
                            and candidate and candidate.get("dispatchable", True)
                            and hud.get("hudDetected") and type(hud.get("gold")) is int
                            and (not args.loot_manifest or (type(hud.get("level")) is int and isinstance(hud.get("xp"), dict)))):
                        fresh = refresh_for_dispatch()
                        refreshed = (loot_orb.find(fresh, near=candidate["point"] if args.live_normal_recover else None,
                                                   allow_multiple=args.live_normal_recover, expected=candidate.get("kind"))
                                     if fresh is not None and not anchors.check(fresh) else None)
                        if refreshed and all(abs(a-b) <= image.width * .008
                                             for a,b in zip(candidate["point"], refreshed["point"])):
                            if args.loot_manifest:
                                stable = hud_text_unchanged(fresh, image, economy_boxes(profile))
                            else:
                                same_hud = read(fresh)
                                stable = same_hud.get("hudDetected") and all(
                                    same_hud.get(key) == hud.get(key) for key in ("gold", "level", "xp"))
                            age = (time.perf_counter()-dispatch_refresh[1])*1000
                            record["lootCheck"] = {"economyUnchanged": bool(stable), "ageMs": round(age, 2)}
                            walk = loot_walk_point(refreshed, fresh.size, live_normal=live_normal, attempt=waypoint)
                            if stable and age <= args.max_refresh_age_ms and walk is not None:
                                from client_gesture import plan_gesture

                                target = refreshed["target"]
                                layout = {"size": list(fresh.size), "targets": {target: walk}}
                                action = {"status": "planned", "gesture": plan_gesture(layout, "walk", target)}
                                if args.live_normal_recover:
                                    action["lootPoint"] = refreshed["point"]
                                    action["lootWaypoint"] = waypoint
                                if refreshed.get("kind"):
                                    action["lootClass"] = refreshed["kind"]
                                record["lootPlan"] = action
                                record["decisionSource"] = "loot_fallback"
                    if action.get("status") == "planned":
                        if index+1 == args.samples:
                            record["dispatchSkipped"] = "no_feedback_sample"
                            if action is record.get("fieldPlan"):
                                if pending_field is not None and pending_field.index == index:
                                    pending_field = None
                            elif observer.pending is not None and observer.pending[0] == index:
                                observer.pending = None
                        else:
                            if stop_requested and stop_requested():
                                stop_reason = "operator_stop"
                                break
                            if pbe_mouse:
                                try:
                                    pbe_mouse.dispatch(action, image.size)
                                except (DispatchRefused, capture.error) as error:
                                    dispatch_failed = True
                                    partial = action["gesture"].get("mouseDownSent", False)
                                    stop_reason = "pbe_dispatch_unconfirmed" if partial else "pbe_dispatch_refused"
                                    record["dispatchFailure"] = str(error)
                                    if result := observer.finish(stop_reason):
                                        record["unresolvedPlan"] = result
                                    if pending_field is not None:
                                        record["unresolvedFieldPlan"] = dict(
                                            plannedAt=pending_field.index, status="unknown", reason=stop_reason)
                                        pending_field = None
                                else:
                                    active_pbe_action = index
                                    if recovery is not None:
                                        active_hud_key = hud_recovery_key(record.get("hud") or {})
                                        if record.get("augmentVisibleFallback"):
                                            active_hud_key = ("augment", *(item.get("title") for item in record["augmentChoices"]))
                            else:
                                dispatch_local(local_canvas, capture, action)
                            if not dispatch_failed:
                                record["executed"] = True
                                if action is record.get("fieldPlan"):
                                    pending_field.started = time.perf_counter()
                                elif action is record.get("shopPlan"):
                                    dispatched_at = time.perf_counter()
                                    if shop_steps is not None:
                                        shop_steps.dispatched(record, dispatched_at)
                                    shop_deadline = dispatched_at + args.shop_feedback_ms/1000
                                    last_shop_receipt_frame_at = None
                                elif action is record.get("lootPlan"):
                                    attempt = round_crop = existing_coin = None
                                    if kind := action.get("lootClass"):
                                        attempt = PickupReceipt(index, hud, target=action["gesture"]["target"],
                                                                inventory=inventory_slots(dispatch_refresh[0]) if live_normal else None)
                                        round_crop = loot_round_crop(dispatch_refresh[0])
                                        existing_coin = loot_orb.find(dispatch_refresh[0], expected="loose_coin", allow_multiple=True)
                                    timeout = 4.5 if attempt else 3
                                    pending_loot = PendingLoot(index, hud, time.perf_counter()+timeout, action.get("lootPoint"),
                                                               attempt=attempt, round_crop=round_crop, coin=existing_coin,
                                                               kind=kind, waypoint=action.get("lootWaypoint", 0))
                                elif action is record.get("augmentPlan"):
                                    pending_augment = PendingAugment(index, badge, time.perf_counter()+8)
                                if pbe_mouse and "decisionSource" not in record:
                                    record["decisionSource"] = "checkpoint"
                record.update(captureMs=round((captured-start)*1000,2),
                              totalMs=round((time.perf_counter()-start)*1000,2))
                if image is None or index+1 == args.samples:
                    if final := observer.finish(record.get("missing", "sample_limit")):
                        record["unresolvedPlan"] = final
                if pending_field and ("missing" in record or index+1 == args.samples):
                    record["unresolvedFieldPlan"] = {"plannedAt": pending_field.index, "status": "unknown",
                                                     "reason": record.get("missing", "sample_limit")}
                    pending_field = None
                if active_pbe_action is not None and index+1 == args.samples:
                    record[receipt_key] = {"actionFrame": active_pbe_action, "confirmed": False}
                record["captureMonotonicSeconds"] = captured
                if evidence:
                    evidence.observe(image, record, captured, dispatch_refresh=dispatch_refresh)
                print(json.dumps(record), flush=True)
                if shop_failed or pilot_finished or dispatch_failed:
                    if shop_steps is not None:
                        shop_steps.reset()
                    can_recover = (recovery is not None and not capture.lost
                                   and confirmed_pbe_actions < args.pbe_max_actions
                                   and stop_reason != "pbe_dispatch_unconfirmed")
                    if can_recover:
                        recovery.begin(stop_reason, active_hud_key)
                        active_pbe_action = None
                        shop_deadline = None
                        pending_field = pending_loot = pending_augment = None
                        continue
                    if not args.live_normal_observe_after_stop:
                        break
                    dispatch_stopped_reason = stop_reason
                    shop_deadline = None
                    pending_field = pending_loot = pending_augment = None
                if image is None:
                    stop_reason = record["missing"]
                    if (args.live_normal_observe_after_stop and not capture.lost
                            and (recovery is not None or captured - capture_gap_started < 30)):
                        time.sleep(.25)
                        continue
                    break
            else:
                stop_reason = "sample_limit"
        except (OcrTimeout, CaptureTimeout) as error:
            if isinstance(error, CaptureTimeout):
                stop_reason = "capture_timeout"
            else:
                stop_reason = ("loot_feedback_timeout" if pending_loot is not None else
                               "shop_feedback_timeout" if shop_deadline is not None else "ocr_timeout")
            record.update(missing=stop_reason, captureMonotonicSeconds=captured,
                          totalMs=round((time.perf_counter()-start)*1000,2))
            if final := observer.finish(stop_reason):
                record["unresolvedPlan"] = final
            if active_pbe_action is not None:
                record[receipt_key] = {"actionFrame": active_pbe_action, "confirmed": False}
            if evidence:
                evidence.observe(image, record, captured)
            print(json.dumps(record), flush=True)
            if args.live_normal_observe_after_stop and isinstance(error, OcrTimeout):
                dispatch_stopped_reason = dispatch_stopped_reason or stop_reason
                shop_deadline = pending_field = pending_loot = pending_augment = None
                with open_reader(args.wsl_distro) as result_reader:
                    for passive_index in range(index + 1, args.samples):
                        try:
                            image = read_frame(allow_window_capture=True)
                            captured = time.perf_counter()
                            if frame_sink is not None:
                                frame_sink(image, captured)
                            if image is None:
                                stop_reason = "capture_unavailable"
                                break
                            ocr = result_reader(image).get("matchResult") if shows_match_result(image) else None
                        except (CaptureTimeout, OcrTimeout, OSError):
                            stop_reason = "result_observation_unavailable"
                            break
                        terminal = match_result.observe(image, passive_index, ocr)
                        passive = dict(frame=passive_index, windowHandle=capture.hwnd, windowPid=capture.pid,
                                       checkpointSha256=checkpoint_hash, executed=False, mode=mode,
                                       captureMonotonicSeconds=captured, dispatchStoppedReason=dispatch_stopped_reason)
                        if terminal is None:
                            passive["missing"] = "observation_only"
                        else:
                            passive["matchResult"] = terminal
                        evidence.observe(image, passive, captured)
                        print(json.dumps(passive), flush=True)
                        if terminal and terminal["confirmed"]:
                            stop_reason = "match_result_confirmed"
                            break
                        time.sleep(.25)
                    else:
                        stop_reason = "sample_limit"
        finally:
            if evidence:
                evidence.finish(stop_reason, dispatch_stopped_reason=dispatch_stopped_reason)


if __name__ == "__main__":
    main()
