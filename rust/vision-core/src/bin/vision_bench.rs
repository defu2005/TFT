use std::collections::BTreeMap;
use std::time::Instant;

use vision_core::digit::PATCH_DIM;
use vision_core::{DigitTemplateModel, DirtyRegionTracker, IconIndex, Roi};

const WIDTH: usize = 64;
const HEIGHT: usize = 48;
const FRAME_COUNT: usize = 200;

fn patterned_rgb(seed: usize) -> Vec<u8> {
    (0..WIDTH * HEIGHT)
        .flat_map(|i| {
            let x = i % WIDTH;
            let y = i / WIDTH;
            [
                ((x * 17 + y * 29 + seed * 37) % 256) as u8,
                ((x * 43 + y * 11 + seed * 71) % 256) as u8,
                ((x * 7 + y * 53 + seed * 19) % 256) as u8,
            ]
        })
        .collect()
}

fn digit_patch(seed: usize) -> Vec<f64> {
    (0..PATCH_DIM)
        .map(|i| (((i * 37 + seed * 19) % 251) as f64) - 125.0)
        .collect()
}

fn main() {
    let mut rois = BTreeMap::new();
    rois.insert("frame".to_owned(), Roi::new(0.0, 0.0, 1.0, 1.0));
    let mut tracker = DirtyRegionTracker::new(rois, 1.0, 250.0, (24, 12))
        .expect("valid synthetic frame ROI");

    let mut icons = IconIndex::new();
    for seed in 0..60 {
        icons
            .add(format!("icon-{seed:02}"), WIDTH, HEIGHT, &patterned_rgb(seed + 1))
            .expect("valid synthetic icon");
    }

    let prototype = digit_patch(7);
    let mut templates = BTreeMap::new();
    templates.insert(7, vec![prototype]);
    let digits = DigitTemplateModel::new(templates);

    let blank = vec![0; WIDTH * HEIGHT * 3];
    let frames: Vec<Vec<u8>> = (0..FRAME_COUNT)
        .map(|frame| {
            if frame % 5 == 0 {
                blank.clone()
            } else {
                patterned_rgb(frame + 1)
            }
        })
        .collect();

    let mut latencies_ns = Vec::with_capacity(FRAME_COUNT);
    let mut blank_frames = 0usize;
    let mut blank_coercions = 0usize;

    for (frame_number, frame) in frames.iter().enumerate() {
        let is_blank = frame.iter().all(|channel| *channel == 0);
        let patch = if is_blank { vec![0.0; PATCH_DIM] } else { digit_patch(frame_number + 1) };

        let start = Instant::now();
        let _dirty = tracker
            .inspect(WIDTH, HEIGHT, frame, frame_number as f64 * 16.0)
            .expect("valid synthetic RGB frame");
        let icon_match = icons
            .match_icon(WIDTH, HEIGHT, frame, 0.0, 0.0)
            .expect("valid synthetic icon query");
        let digit_match = digits.classify_patch(&patch, 0.0, 0.0);
        latencies_ns.push(start.elapsed().as_nanos());

        if is_blank {
            blank_frames += 1;
            if icon_match.is_some() || digit_match.is_some() {
                blank_coercions += 1;
            }
        }
    }

    assert_eq!(latencies_ns.len(), FRAME_COUNT);
    assert_eq!(blank_coercions, 0, "blank frames must never coerce into icon or digit matches");
    latencies_ns.sort_unstable();
    let p50_ns = latencies_ns[(FRAME_COUNT - 1) * 50 / 100];
    let p95_ns = latencies_ns[(FRAME_COUNT - 1) * 95 / 100];

    println!("synthetic frames: {FRAME_COUNT}");
    println!("blank frames: {blank_frames}");
    println!("blank frame coercions: {blank_coercions}");
    println!("per-frame latency p50: {:.3} ms", p50_ns as f64 / 1_000_000.0);
    println!("per-frame latency p95: {:.3} ms", p95_ns as f64 / 1_000_000.0);
}
