//! Dependency-free image primitives for local HUD vision.
//!
//! Images are supplied as tightly packed, row-major RGB8 pixels. Unknown icon
//! matches are represented by `None`, never by a fabricated zero score.

use std::collections::BTreeMap;

pub mod digit;
pub use digit::DigitTemplateModel;

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Roi {
    pub x1: f64,
    pub y1: f64,
    pub x2: f64,
    pub y2: f64,
}

impl Roi {
    pub const fn new(x1: f64, y1: f64, x2: f64, y2: f64) -> Self {
        Self { x1, y1, x2, y2 }
    }
}

/// Detect changes in sampled HUD regions using normalized-coordinate ROIs.
pub struct DirtyRegionTracker {
    pub boxes: BTreeMap<String, Roi>,
    pub threshold: f64,
    pub max_age_ms: f64,
    sample_size: (usize, usize),
    previous: Option<BTreeMap<String, Vec<u8>>>,
    last_eval_ms: Option<f64>,
}

impl Default for DirtyRegionTracker {
    fn default() -> Self {
        let mut boxes = BTreeMap::new();
        boxes.insert("gold".into(), Roi::new(0.525, 0.815, 0.556, 0.848));
        boxes.insert("level".into(), Roi::new(0.120, 0.812, 0.222, 0.848));
        boxes.insert("shop".into(), Roi::new(0.230, 0.960, 0.810, 0.998));
        Self::new(boxes, 2.5, 250.0, (24, 12)).expect("valid defaults")
    }
}

impl DirtyRegionTracker {
    pub fn new(
        boxes: BTreeMap<String, Roi>,
        threshold: f64,
        max_age_ms: f64,
        sample_size: (usize, usize),
    ) -> Result<Self, &'static str> {
        if !threshold.is_finite() || threshold < 0.0 { return Err("threshold must be finite and non-negative"); }
        if !max_age_ms.is_finite() || max_age_ms <= 0.0 { return Err("max_age_ms must be finite and positive"); }
        if sample_size.0 == 0 || sample_size.1 == 0 { return Err("sample size must be positive"); }
        for roi in boxes.values() {
            if !(roi.x1.is_finite() && roi.y1.is_finite() && roi.x2.is_finite() && roi.y2.is_finite())
                || !(0.0 <= roi.x1 && roi.x1 < roi.x2 && roi.x2 <= 1.0 && 0.0 <= roi.y1 && roi.y1 < roi.y2 && roi.y2 <= 1.0)
            {
                return Err("ROI coordinates must satisfy 0 <= x1 < x2 <= 1 and 0 <= y1 < y2 <= 1");
            }
        }
        Ok(Self { boxes, threshold, max_age_ms, sample_size, previous: None, last_eval_ms: None })
    }

    pub fn reset(&mut self) { self.previous = None; self.last_eval_ms = None; }

    /// Returns (should_process, per-region mean absolute grayscale delta).
    pub fn inspect(&mut self, width: usize, height: usize, rgb: &[u8], now_ms: f64)
        -> Result<(bool, BTreeMap<String, f64>), &'static str>
    {
        validate_image(width, height, rgb)?;
        if !now_ms.is_finite() { return Err("timestamp must be finite"); }
        let mut samples = BTreeMap::new();
        for (name, roi) in &self.boxes {
            samples.insert(name.clone(), sample_gray(width, height, rgb, *roi, self.sample_size));
        }
        let Some(previous) = self.previous.as_ref() else {
            let deltas = samples.keys().map(|k| (k.clone(), 255.0)).collect();
            self.previous = Some(samples);
            self.last_eval_ms = Some(now_ms);
            return Ok((true, deltas));
        };
        let deltas: BTreeMap<String, f64> = samples.iter().map(|(name, current)| {
            let old = previous.get(name);
            let mean = match old {
                Some(old) if old.len() == current.len() && !old.is_empty() => current.iter().zip(old).map(|(a,b)| (*a as f64-*b as f64).abs()).sum::<f64>() / current.len() as f64,
                _ => 255.0,
            };
            (name.clone(), mean)
        }).collect();
        let dirty = deltas.values().any(|d| *d >= self.threshold);
        let expired = now_ms - self.last_eval_ms.unwrap_or(now_ms) >= self.max_age_ms;
        let process = dirty || expired;
        if process { self.previous = Some(samples); self.last_eval_ms = Some(now_ms); }
        Ok((process, deltas))
    }
}

fn validate_image(width: usize, height: usize, rgb: &[u8]) -> Result<(), &'static str> {
    if width == 0 || height == 0 || width.checked_mul(height).and_then(|n| n.checked_mul(3)) != Some(rgb.len()) { return Err("RGB buffer dimensions do not match"); }
    Ok(())
}

fn gray_at(width: usize, rgb: &[u8], x: usize, y: usize) -> u8 {
    let i = (y * width + x) * 3;
    ((rgb[i] as u32 * 299 + rgb[i+1] as u32 * 587 + rgb[i+2] as u32 * 114) / 1000) as u8
}

fn sample_gray(width: usize, height: usize, rgb: &[u8], roi: Roi, size: (usize, usize)) -> Vec<u8> {
    let bound_start = |v: f64, n: usize| (v * n as f64).round().clamp(0.0, (n - 1) as f64) as usize;
    let bound_end = |v: f64, start: usize, n: usize| ((v * n as f64).round().clamp((start + 1) as f64, n as f64)) as usize;
    let x1 = bound_start(roi.x1, width); let y1 = bound_start(roi.y1, height);
    let x2 = bound_end(roi.x2, x1, width);
    let y2 = bound_end(roi.y2, y1, height);
    let mut out = Vec::with_capacity(size.0 * size.1);
    for sy in 0..size.1 {
        let y = y1 + ((sy * (y2-y1)) / size.1).min(y2-y1-1);
        for sx in 0..size.0 {
            let x = x1 + ((sx * (x2-x1)) / size.0).min(x2-x1-1);
            out.push(gray_at(width, rgb, x, y));
        }
    }
    let _ = height;
    out
}

/// Build a 16x16 spatial RGB plus 24-bin channel histogram descriptor.
pub fn compute_icon_descriptor(width: usize, height: usize, rgb: &[u8]) -> Result<Vec<f64>, &'static str> {
    validate_image(width, height, rgb)?;
    // A completely black capture is treated as a missing/blank frame rather
    // than as a valid icon made from the histogram's zero-intensity bins.
    if rgb.iter().all(|v| *v == 0) { return Ok(vec![0.0; 16 * 16 * 3 + 24]); }
    let mut spatial = Vec::with_capacity(16 * 16 * 3);
    for y in 0..16 { for x in 0..16 {
        let sx = ((x * width) / 16).min(width-1); let sy = ((y * height) / 16).min(height-1);
        let i = (sy * width + sx) * 3;
        spatial.extend([rgb[i] as f64 / 255.0, rgb[i+1] as f64 / 255.0, rgb[i+2] as f64 / 255.0]);
    }}
    normalize(&mut spatial);
    let count = (width * height) as f64;
    let mut hist = vec![0.0; 24];
    for px in rgb.chunks_exact(3) {
        for c in 0..3 { hist[c*8 + (px[c] as usize >> 5)] += 1.0 / count; }
    }
    normalize(&mut hist);
    spatial.extend(hist);
    normalize(&mut spatial);
    Ok(spatial)
}

fn normalize(values: &mut [f64]) {
    let norm = values.iter().map(|v| v*v).sum::<f64>().sqrt();
    if norm > 1e-9 { for v in values { *v /= norm; } } else { values.fill(0.0); }
}

/// In-memory cosine matcher. Templates are normalized on insertion.
#[derive(Default, Clone)]
pub struct IconIndex { items: BTreeMap<String, Vec<f64>> }

impl IconIndex {
    pub fn new() -> Self { Self::default() }
    pub fn len(&self) -> usize { self.items.len() }
    pub fn is_empty(&self) -> bool { self.items.is_empty() }
    pub fn add(&mut self, label: impl Into<String>, width: usize, height: usize, rgb: &[u8]) -> Result<(), &'static str> {
        let label = label.into();
        if label.is_empty() { return Err("label must be non-empty"); }
        self.items.insert(label, compute_icon_descriptor(width, height, rgb)?);
        Ok(())
    }
    pub fn match_icon(&self, width: usize, height: usize, rgb: &[u8], min_score: f64, min_margin: f64) -> Result<Option<(String, f64)>, &'static str> {
        if min_margin < 0.0 || !min_score.is_finite() || !min_margin.is_finite() { return Err("thresholds must be finite and margin non-negative"); }
        let query = compute_icon_descriptor(width, height, rgb)?;
        if self.items.is_empty() || query.iter().all(|v| *v == 0.0) { return Ok(None); }
        let mut ranked: Vec<(&String, f64)> = self.items.iter().filter(|(_,v)| v.len() == query.len()).map(|(label,v)| (label, query.iter().zip(v).map(|(a,b)| a*b).sum())).collect();
        ranked.sort_by(|a,b| b.1.total_cmp(&a.1).then_with(|| a.0.cmp(b.0)));
        let Some((label, score)) = ranked.first() else { return Ok(None); };
        if *score < min_score || (ranked.len() >= 2 && score - ranked[1].1 < min_margin) { return Ok(None); }
        Ok(Some(((*label).clone(), (score.clamp(0.0, 1.0) * 100.0 * 10.0).round() / 10.0)))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn tracker(threshold: f64, age: f64) -> DirtyRegionTracker {
        let mut boxes = BTreeMap::new(); boxes.insert("all".into(), Roi::new(0.0,0.0,1.0,1.0));
        DirtyRegionTracker::new(boxes, threshold, age, (4,4)).unwrap()
    }
    fn solid(w: usize, h: usize, color: [u8;3]) -> Vec<u8> { (0..w*h).flat_map(|_| color).collect() }
    #[test] fn dirty_region_skip() { let mut t=tracker(2.0,100.0); let a=solid(8,8,[20;3]); assert!(t.inspect(8,8,&a,0.0).unwrap().0); assert!(!t.inspect(8,8,&a,10.0).unwrap().0); }
    #[test] fn dirty_region_delta_trigger() { let mut t=tracker(2.0,100.0); let a=solid(8,8,[20;3]); let b=solid(8,8,[40;3]); t.inspect(8,8,&a,0.0).unwrap(); let (dirty,d)=t.inspect(8,8,&b,10.0).unwrap(); assert!(dirty); assert!(d["all"] >= 2.0); }
    #[test] fn dirty_region_expiry() { let mut t=tracker(2.0,100.0); let a=solid(8,8,[20;3]); t.inspect(8,8,&a,0.0).unwrap(); assert!(t.inspect(8,8,&a,100.0).unwrap().0); }
    #[test] fn dirty_region_reset() { let mut t=tracker(2.0,100.0); let a=solid(8,8,[20;3]); t.inspect(8,8,&a,0.0).unwrap(); assert!(!t.inspect(8,8,&a,10.0).unwrap().0); t.reset(); assert!(t.inspect(8,8,&a,11.0).unwrap().0); }
    #[test] fn exact_icon_match() { let red=solid(16,16,[255,0,0]); let mut i=IconIndex::new(); i.add("red",16,16,&red).unwrap(); let got=i.match_icon(16,16,&red,0.78,0.04).unwrap().unwrap(); assert_eq!(got.0,"red"); assert!(got.1 > 99.0); }
    #[test] fn blank_frame_abstention() { let mut i=IconIndex::new(); let red=solid(16,16,[255,0,0]); i.add("red",16,16,&red).unwrap(); assert_eq!(i.match_icon(16,16,&solid(16,16,[0;3]),0.0,0.0).unwrap(),None); }
    #[test] fn low_score_abstention() { let mut i=IconIndex::new(); i.add("red",16,16,&solid(16,16,[255,0,0])).unwrap(); assert_eq!(i.match_icon(16,16,&solid(16,16,[0,255,0]),0.9,0.0).unwrap(),None); }
    #[test] fn near_duplicate_margin_abstention() { let a=solid(16,16,[255,0,0]); let mut b=a.clone(); for px in b.chunks_exact_mut(3).step_by(4) { px[1]=4; px[0]=251; } let mut i=IconIndex::new(); i.add("a",16,16,&a).unwrap(); i.add("b",16,16,&b).unwrap(); assert_eq!(i.match_icon(16,16,&a,0.5,0.04).unwrap(),None); }
}
