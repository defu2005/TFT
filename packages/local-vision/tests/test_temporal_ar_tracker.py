import math
import unittest

from tft_local_vision.temporal_ar_tracker import (
    OneEuroFilter,
    SCHEMA_AR_TRACKER,
    TemporalAnchorTracker,
    TemporalQuadTracker,
    UNKNOWN_POLICY,
)


class OneEuroFilterTests(unittest.TestCase):
    def test_smooths_jitter(self):
        filt = OneEuroFilter(min_cutoff=0.4, beta=0.0)
        samples = [0.50, 0.54, 0.46, 0.53, 0.47, 0.52, 0.48]
        output = [filt.filter(value, i * 0.1) for i, value in enumerate(samples)]
        raw_mean = sum(samples) / len(samples)
        raw_var = sum((v - raw_mean) ** 2 for v in samples) / len(samples)
        mean = sum(output) / len(output)
        filtered_var = sum((v - mean) ** 2 for v in output) / len(output)
        self.assertLess(filtered_var, raw_var)
        self.assertEqual(filt.filter(0.9, 6 * 0.1), output[-1])

    def test_monotonic_timestamps_and_finite_inputs(self):
        filt = OneEuroFilter()
        self.assertEqual(filt.filter(0.2, 1.0), 0.2)
        self.assertEqual(filt.filter(0.9, 1.0), 0.2)
        with self.assertRaises(ValueError):
            filt.filter(0.3, 0.9)
        for value, timestamp in ((True, 2.0), (math.inf, 2.0), (0.0, math.nan)):
            with self.assertRaises(ValueError):
                filt.filter(value, timestamp)


class TemporalAnchorTrackerTests(unittest.TestCase):
    def test_jitter_variance_is_reduced(self):
        tracker = TemporalAnchorTracker(min_cutoff=0.25, beta=0.0)
        offsets = [0.0, 0.035, -0.03, 0.03, -0.035, 0.025, -0.02, 0.02]
        raw_centers, smooth_centers = [], []
        for i, offset in enumerate(offsets):
            box = (0.2 + offset, 0.4, 0.8 + offset, 0.6)
            result = tracker.update(box, timestamp_s=i * 0.1)
            raw_centers.append((box[0] + box[2]) / 2)
            smooth = result["smoothed_box_norm"]
            smooth_centers.append((smooth[0] + smooth[2]) / 2)
            self.assertEqual(result["state"], "locked")
        raw_mean = sum(raw_centers) / len(raw_centers)
        smooth_mean = sum(smooth_centers) / len(smooth_centers)
        raw_var = sum((x - raw_mean) ** 2 for x in raw_centers) / len(raw_centers)
        smooth_var = sum((x - smooth_mean) ** 2 for x in smooth_centers) / len(smooth_centers)
        self.assertLess(smooth_var, raw_var)

    def test_jump_reacquires_immediately_and_seeds_new_box(self):
        tracker = TemporalAnchorTracker(max_jump_norm=0.15)
        tracker.update((0.1, 0.1, 0.3, 0.3), timestamp_s=0.0)
        result = tracker.update((0.6, 0.6, 0.8, 0.8), timestamp_s=0.1)
        self.assertTrue(result["reacquired"])
        self.assertEqual(result["state"], "locked")
        self.assertEqual(result["smoothed_box_norm"], (0.6, 0.6, 0.8, 0.8))

    def test_occlusion_drops_coordinates_and_recovery_is_fresh(self):
        tracker = TemporalAnchorTracker()
        tracker.update((0.2, 0.2, 0.5, 0.5), timestamp_s=0.0)
        result = tracker.update(None, timestamp_s=0.2, occluded=True)
        self.assertEqual(result["state"], "occluded")
        self.assertIsNone(result["smoothed_box_norm"])
        self.assertTrue(result["unknown"])
        recovered = tracker.update((0.7, 0.6, 0.9, 0.9), timestamp_s=0.3)
        self.assertEqual(recovered["smoothed_box_norm"], (0.7, 0.6, 0.9, 0.9))
        self.assertTrue(recovered["reacquired"])

    def test_coast_then_lost(self):
        tracker = TemporalAnchorTracker(max_coast_s=0.5)
        box = (0.2, 0.2, 0.5, 0.5)
        tracker.update(box, timestamp_s=1.0)
        coasting = tracker.update(None, timestamp_s=1.4)
        self.assertEqual(coasting["state"], "coasting")
        self.assertEqual(coasting["smoothed_box_norm"], box)
        self.assertFalse(coasting["unknown"])
        lost = tracker.update(None, timestamp_s=1.51)
        self.assertEqual(lost["state"], "lost")
        self.assertIsNone(lost["smoothed_box_norm"])
        self.assertTrue(lost["unknown"])
        self.assertAlmostEqual(lost["stale_s"], 0.51)
        # Returning after lost resets filter history so stale box does not blend in.
        reappeared = tracker.update((0.7, 0.7, 0.9, 0.9), timestamp_s=1.6)
        self.assertTrue(reappeared["reacquired"])
        self.assertEqual(reappeared["smoothed_box_norm"], (0.7, 0.7, 0.9, 0.9))

    def test_invalid_box_does_not_corrupt_monotonic_timestamp(self):
        tracker = TemporalAnchorTracker()
        tracker.update((0.1, 0.1, 0.3, 0.3), timestamp_s=1.0)
        with self.assertRaises(ValueError):
            tracker.update((0.4, 0.1, 0.2, 0.3), timestamp_s=2.0)
        res = tracker.update((0.12, 0.1, 0.32, 0.3), timestamp_s=1.5)
        self.assertEqual(res["state"], "locked")

    def test_schema_confidence_and_input_validation(self):
        tracker = TemporalAnchorTracker(evidence_kind="synthetic")
        result = tracker.update((0.1, 0.2, 0.4, 0.5), timestamp_s=0.0)
        self.assertEqual(result["schema"], SCHEMA_AR_TRACKER)
        self.assertEqual(result["unknown_policy"], UNKNOWN_POLICY)
        self.assertEqual(result["evidence_kind"], "synthetic")
        self.assertFalse(result["unknown"])
        with self.assertRaises(ValueError):
            tracker.update((0.1, 0.2, 0.4, 0.5), timestamp_s=0.1, confidence=True)
        with self.assertRaises(ValueError):
            tracker.update((0.4, 0.2, 0.1, 0.5), timestamp_s=0.1)
        with self.assertRaises(ValueError):
            tracker.update(None, timestamp_s=-1.0)


class TemporalQuadTrackerTests(unittest.TestCase):
    def test_lock_smooth_occlude_recover(self):
        tracker = TemporalQuadTracker()
        first = ((0.1, 0.1), (0.9, 0.1), (0.9, 0.9), (0.1, 0.9))
        second = ((0.12, 0.1), (0.9, 0.12), (0.88, 0.9), (0.1, 0.88))
        result1 = tracker.update(first, timestamp_s=0.0)
        result2 = tracker.update(second, timestamp_s=0.1)
        self.assertEqual(result1["state"], "locked")
        self.assertEqual(result1["smoothed_quad"], first)
        self.assertEqual(result2["state"], "locked")
        self.assertNotEqual(result2["smoothed_quad"], second)
        hidden = tracker.update(None, timestamp_s=0.2, occluded=True)
        self.assertEqual(hidden["state"], "occluded")
        self.assertTrue(hidden["unknown"])
        self.assertIsNone(hidden["smoothed_quad"])
        recovered = tracker.update(first, timestamp_s=0.3)
        self.assertEqual(recovered["smoothed_quad"], first)
        self.assertTrue(recovered["reacquired"])

    def test_rejects_non_convex_or_out_of_range_quad(self):
        tracker = TemporalQuadTracker()
        with self.assertRaises(ValueError):
            tracker.update(((0.1, 0.1), (0.8, 0.8), (0.8, 0.2), (0.1, 0.9)), timestamp_s=0.0)
        with self.assertRaises(ValueError):
            tracker.update(((0.1, 0.1), (1.1, 0.1), (0.9, 0.9), (0.1, 0.9)), timestamp_s=0.0)


if __name__ == "__main__":
    unittest.main()
