//! Dependency-free digit template matching using normalized cross-correlation.

use std::collections::BTreeMap;

/// Width of a digit patch used by the Python local vision model.
pub const PATCH_W: usize = 16;
/// Height of a digit patch used by the Python local vision model.
pub const PATCH_H: usize = 24;
/// Number of grayscale samples in a digit patch.
pub const PATCH_DIM: usize = PATCH_W * PATCH_H;

/// Center values and scale them to unit L2 length.
///
/// As in the Python implementation, vectors whose centered norm is at most
/// `1e-6` become all zeroes, and normalized values are rounded to five places.
pub fn zero_mean_unit_l2(values: &[f64]) -> Vec<f64> {
    if values.is_empty() || values.iter().any(|v| !v.is_finite()) {
        return Vec::new();
    }
    let mean = values.iter().sum::<f64>() / values.len() as f64;
    let centered: Vec<f64> = values.iter().map(|v| v - mean).collect();
    let norm = centered.iter().map(|v| v * v).sum::<f64>().sqrt();
    if !norm.is_finite() || norm <= 1e-6 {
        return vec![0.0; values.len()];
    }
    centered
        .into_iter()
        .map(|v| ((v / norm) * 100_000.0).round_ties_even() / 100_000.0)
        .collect()
}

/// Multi-prototype normalized cross-correlation classifier for digits 0..9.
#[derive(Clone, Debug, Default)]
pub struct DigitTemplateModel {
    templates: BTreeMap<u8, Vec<Vec<f64>>>,
}

impl DigitTemplateModel {
    /// Build a model from digit labels and their prototype patches.
    ///
    /// Prototypes with a non-digit label, wrong length, non-finite values, or
    /// zero centered norm are ignored, matching the Python model's cleanup.
    pub fn new(templates: BTreeMap<u8, Vec<Vec<f64>>>) -> Self {
        let mut cleaned = BTreeMap::new();
        for (digit, prototypes) in templates {
            if digit > 9 {
                continue;
            }
            let normalized: Vec<Vec<f64>> = prototypes
                .into_iter()
                .filter(|patch| patch.len() == PATCH_DIM)
                .filter(|patch| patch.iter().all(|v| v.is_finite()))
                .map(|patch| zero_mean_unit_l2(&patch))
                .filter(|patch| patch.iter().any(|v| *v != 0.0))
                .collect();
            if !normalized.is_empty() {
                cleaned.insert(digit, normalized);
            }
        }
        Self { templates: cleaned }
    }

    /// Returns the best digit and confidence percentage, or `None` to abstain.
    ///
    /// Thresholds are compared against normalized cross-correlation scores in
    /// `[-1, 1]`. Confidence is the winning score clamped to `[0, 1]`, scaled
    /// to `[0, 100]`, and rounded to one decimal place, like Python's model.
    pub fn classify_patch(
        &self,
        patch: &[f64],
        min_score: f64,
        min_margin: f64,
    ) -> Option<(u8, f64)> {
        if patch.len() != PATCH_DIM
            || self.templates.is_empty()
            || !min_score.is_finite()
            || !min_margin.is_finite()
            || min_margin < 0.0
            || patch.iter().any(|v| !v.is_finite())
        {
            return None;
        }
        let query = zero_mean_unit_l2(patch);
        if query.len() != PATCH_DIM || query.iter().all(|v| *v == 0.0) {
            return None;
        }

        let mut ranked: Vec<(u8, f64)> = self
            .templates
            .iter()
            .filter_map(|(&digit, prototypes)| {
                let best = prototypes
                    .iter()
                    .map(|prototype| query.iter().zip(prototype).map(|(a, b)| a * b).sum::<f64>())
                    .max_by(f64::total_cmp)?;
                Some((digit, best))
            })
            .collect();
        ranked.sort_by(|a, b| b.1.total_cmp(&a.1).then_with(|| a.0.cmp(&b.0)));

        let &(digit, score) = ranked.first()?;
        if score < min_score {
            return None;
        }
        if ranked.len() >= 2 && score - ranked[1].1 < min_margin {
            return None;
        }
        let confidence = ((score.clamp(0.0, 1.0) * 100.0) * 10.0).round() / 10.0;
        Some((digit, confidence))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn patch(seed: usize) -> Vec<f64> {
        (0..PATCH_DIM)
            .map(|i| (((i * 37 + seed * 19) % 251) as f64) - 125.0)
            .collect()
    }

    fn model_with(templates: &[(u8, Vec<f64>)]) -> DigitTemplateModel {
        DigitTemplateModel::new(
            templates
                .iter()
                .map(|(digit, patch)| (*digit, vec![patch.clone()]))
                .collect(),
        )
    }

    #[test]
    fn exact_match_returns_digit_and_scaled_confidence() {
        let sample = patch(1);
        let model = model_with(&[(7, sample.clone()), (2, patch(2))]);
        let result = model.classify_patch(&sample, 0.56, 0.03);
        assert_eq!(result, Some((7, 100.0)));
    }

    #[test]
    fn classification_is_invariant_to_constant_offset() {
        let sample = patch(3);
        let shifted: Vec<f64> = sample.iter().map(|v| v + 42.0).collect();
        let model = model_with(&[(4, sample), (8, patch(4))]);
        assert_eq!(
            model.classify_patch(&shifted, 0.56, 0.03),
            Some((4, 100.0))
        );
    }

    #[test]
    fn empty_model_and_blank_or_zero_norm_inputs_abstain() {
        let model = model_with(&[(1, patch(1))]);
        assert_eq!(model.classify_patch(&[], 0.0, 0.0), None);
        assert_eq!(model.classify_patch(&vec![0.0; PATCH_DIM], 0.0, 0.0), None);
        assert_eq!(model.classify_patch(&vec![17.0; PATCH_DIM], 0.0, 0.0), None);
        assert_eq!(DigitTemplateModel::new(BTreeMap::new()).classify_patch(&patch(2), 0.0, 0.0), None);
    }

    #[test]
    fn mismatched_patch_length_abstains() {
        let model = model_with(&[(1, patch(1))]);
        assert_eq!(model.classify_patch(&patch(2)[..PATCH_DIM - 1], 0.0, 0.0), None);
    }

    #[test]
    fn low_score_abstains() {
        let model = model_with(&[(1, patch(1))]);
        assert_eq!(model.classify_patch(&patch(2), 1.01, 0.0), None);
    }

    #[test]
    fn insufficient_margin_abstains() {
        let sample = patch(1);
        let mut close = sample.clone();
        close[0] += 0.01;
        let model = model_with(&[(1, sample.clone()), (2, close)]);
        assert_eq!(model.classify_patch(&sample, 0.5, 0.04), None);
    }
}
