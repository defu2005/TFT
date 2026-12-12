"""Timing coverage on invented window-student records only. No log reader, inference or dispatch."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from decimal import Decimal, localcontext
from math import isfinite

# Provenance is supplied by the fixture, never guessed from a time or from a HUD value.
# window-student.py at a1cfb0bab6 reads the same image on these three paths.
MAIN = "planning"       # 1284-1285, 1334
RECEIPT = "receipt"     # 1235-1238, 1524-1525
ADVISORY = "advisory"   # 1337-1341, 1524-1525
CATEGORIES = ("ocr_bound", "elapsed_bound", "unknown")


@dataclass(frozen=True, slots=True)
class Bound:
    kind: str
    latest_s: Decimal | None = None


def number(raw, *, rounded_ms=False):
    if type(raw) not in (float, int) or raw < 0:
        return None
    if isinstance(raw, float) and not isfinite(raw):
        return None
    n = Decimal(str(raw))
    if rounded_ms and n.as_tuple().exponent < -2:
        return None
    return n


def hud_bound(path, record):
    """One inclusive upper bound for the whole HUD, never a per-field receipt."""
    unknown = Bound("unknown")
    if type(record) is not dict or type(record.get("hud")) is not dict or not record["hud"]:
        return unknown
    captured = number(record.get("captureMonotonicSeconds"))
    if captured is None:
        return unknown
    with localcontext() as context:
        # Avoid rounding the upper bound down, even for a large monotonic origin.
        context.prec = max(40, len(str(int(captured))) + 340)
        if path == MAIN and "ocrMs" in record:
            duration = number(record["ocrMs"], rounded_ms=True)
            if duration is None:
                return unknown
            return Bound("ocr_bound", captured + (duration + Decimal("0.005")) / 1000)
        if path not in (MAIN, RECEIPT, ADVISORY) or "ocrMs" in record:
            return unknown
        start = number(record.get("captureMs"), rounded_ms=True)
        end = number(record.get("totalMs"), rounded_ms=True)
        if start is None or end is None or end < start:
            return unknown
        return Bound("elapsed_bound", captured + (end - start + Decimal("0.01")) / 1000)


def synthetic_coverage(fixtures):
    """Count every (read path, invented record) once, including missing and early returns."""
    counts = Counter(hud_bound(path, record).kind for path, record in fixtures)
    total = sum(counts.values())
    usable = counts["ocr_bound"] + counts["elapsed_bound"]
    return dict(scope="synthetic_only", total=total, counts={k: counts[k] for k in CATEGORIES},
                bounded_fraction=usable / total if total else None)
