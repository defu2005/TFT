from decimal import Decimal

import pytest

from synthetic_hud_log_timing import ADVISORY, MAIN, RECEIPT, hud_bound, synthetic_coverage

FRAME = dict(captureMonotonicSeconds=1000.02, hud={"gold": 3})
FULL = dict(FRAME, captureMs=12.25, totalMs=23.38)


def test_rounding_bounds_and_priority():
    tight = hud_bound(MAIN, dict(FULL, ocrMs=10.91))
    assert tight.kind == "ocr_bound" and tight.latest_s == Decimal("1000.030915")
    assert hud_bound(MAIN, dict(FRAME, ocrMs=0)).latest_s == Decimal("1000.020005")
    assert hud_bound(MAIN, dict(FULL, ocrMs=0.01)).latest_s == Decimal("1000.020015")
    # For these observations the original rounded stamp is too early for a cut.
    assert Decimal("1000.03091") < tight.latest_s


@pytest.mark.parametrize("path", [MAIN, ADVISORY, RECEIPT])
def test_two_rounded_durations_have_double_uncertainty(path):
    result = hud_bound(path, FULL)
    assert result.kind == "elapsed_bound" and result.latest_s == Decimal("1000.03114")
    assert hud_bound(path, dict(FULL, totalMs=12.25)).latest_s == Decimal("1000.02001")


@pytest.mark.parametrize("value", [None, "1", True, -1, float("nan"), float("inf"), 0.001])
def test_malformed_duration_not_rescued_by_other_clock(value):
    for key, path in (("ocrMs", MAIN), ("captureMs", ADVISORY), ("totalMs", RECEIPT)):
        result = hud_bound(path, dict(FULL, **{key: value}))
        assert result.kind == "unknown" and result.latest_s is None


@pytest.mark.parametrize("path,record", [
    ("unverified", dict(FULL, ocrMs=1)), ("cached", FULL), ("recovery_early", FRAME),
    ("observation_only", {}), ("result_early", {"captureMonotonicSeconds": 0}),
    (MAIN, dict(FULL, hud={})), (MAIN, dict(FULL, hud=None)), (MAIN, FRAME),
    (MAIN, dict(FULL, captureMonotonicSeconds=False)), (MAIN, dict(FULL, totalMs=9)),
    (RECEIPT, dict(FULL, ocrMs=0)), (ADVISORY, dict(FRAME, totalMs=1)),
])
def test_missing_or_unproved_data_never_defaults_to_capture(path, record):
    result = hud_bound(path, record)
    assert result.kind == "unknown" and result.latest_s is None


def test_closed_partition_includes_every_early_return():
    fixtures = [(MAIN, dict(FULL, ocrMs=1)), (ADVISORY, FULL), (RECEIPT, FULL),
                ("recovery_early", FRAME), ("observation_only", {}), ("result_early", {})]
    report = synthetic_coverage(iter(fixtures))
    assert report["counts"] == {"ocr_bound": 1, "elapsed_bound": 2, "unknown": 3}
    assert sum(report["counts"].values()) == report["total"] == 6
    assert report["bounded_fraction"] == 0.5
    assert synthetic_coverage([])["bounded_fraction"] is None
