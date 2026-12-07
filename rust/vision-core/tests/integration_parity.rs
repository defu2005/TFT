use std::collections::BTreeMap;

use vision_core::{
    compute_icon_descriptor, DigitTemplateModel, DirtyRegionTracker, IconIndex, Roi,
};
use vision_core::digit::{PATCH_DIM, PATCH_H, PATCH_W};

fn solid_rgb(width: usize, height: usize, color: [u8; 3]) -> Vec<u8> {
    (0..width * height).flat_map(|_| color).collect()
}

fn patterned_rgb(width: usize, height: usize, seed: usize) -> Vec<u8> {
    (0..width * height)
        .flat_map(|i| {
            let x = i % width;
            let y = i / width;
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

fn digit_patch_from_rgb(width: usize, height: usize, rgb: &[u8]) -> Vec<f64> {
    (0..PATCH_H)
        .flat_map(|y| {
            (0..PATCH_W).map(move |x| {
                let sx = x * width / PATCH_W;
                let sy = y * height / PATCH_H;
                let offset = (sy * width + sx) * 3;
                (rgb[offset] as u32 * 299
                    + rgb[offset + 1] as u32 * 587
                    + rgb[offset + 2] as u32 * 114) as f64
                    / 1000.0
            })
        })
        .collect()
}

#[test]
fn frame_flows_through_dirty_regions_icons_and_digit_templates() {
    let mut rois = BTreeMap::new();
    rois.insert("full".to_owned(), Roi::new(0.0, 0.0, 1.0, 1.0));
    let mut tracker = DirtyRegionTracker::new(rois, 1.0, 500.0, (8, 8)).unwrap();

    let (width, height) = (32, 24);
    let first_frame = patterned_rgb(width, height, 1);
    let changed_frame = patterned_rgb(width, height, 2);
    assert!(tracker.inspect(width, height, &first_frame, 0.0).unwrap().0);
    assert!(tracker.inspect(width, height, &changed_frame, 16.0).unwrap().0);

    let mut icons = IconIndex::new();
    icons.add("shop-item", width, height, &changed_frame).unwrap();
    assert_eq!(
        icons.match_icon(width, height, &changed_frame, 0.99, 0.0).unwrap().unwrap().0,
        "shop-item"
    );

    let patch = digit_patch_from_rgb(width, height, &changed_frame);
    let mut templates = BTreeMap::new();
    templates.insert(7, vec![patch.clone()]);
    let digits = DigitTemplateModel::new(templates);
    assert_eq!(digits.classify_patch(&patch, 0.99, 0.0), Some((7, 100.0)));
}

#[test]
fn python_round_ties_even_boundary_abstains_at_unit_score() {
    let mut boundary = vec![
        129.0, 127.0, 173.0, 83.0, 132.0, 124.0, 130.0, 126.0, 129.0, 127.0, 129.0, 127.0,
    ];
    boundary.extend(std::iter::repeat(128.0).take(PATCH_DIM - boundary.len()));
    assert_eq!(boundary.len(), PATCH_DIM);

    let mut templates = BTreeMap::new();
    templates.insert(3, vec![boundary.clone()]);
    let model = DigitTemplateModel::new(templates);
    assert_eq!(model.classify_patch(&boundary, 1.0, 0.0), None);
}

#[test]
fn sixty_icon_index_matches_the_exact_stress_template() {
    let (width, height) = (32, 24);
    let mut index = IconIndex::new();
    let mut target = Vec::new();
    for seed in 0..60 {
        let image = patterned_rgb(width, height, seed + 1);
        if seed == 37 {
            target = image.clone();
        }
        index.add(format!("icon-{seed:02}"), width, height, &image).unwrap();
    }
    assert_eq!(index.len(), 60);
    let result = index.match_icon(width, height, &target, 0.99, 0.0).unwrap();
    assert_eq!(result.unwrap().0, "icon-37");
}

#[test]
fn blank_and_zero_norm_inputs_abstain_without_fabricated_zero_matches() {
    let (width, height) = (16, 16);
    let template = patterned_rgb(width, height, 5);
    let mut icons = IconIndex::new();
    icons.add("known", width, height, &template).unwrap();
    assert_eq!(
        icons
            .match_icon(width, height, &solid_rgb(width, height, [0; 3]), 0.0, 0.0)
            .unwrap(),
        None
    );

    let patch = digit_patch(2);
    let mut templates = BTreeMap::new();
    templates.insert(2, vec![patch]);
    let digits = DigitTemplateModel::new(templates);
    assert_eq!(digits.classify_patch(&vec![0.0; PATCH_DIM], 0.0, 0.0), None);
    assert_eq!(digits.classify_patch(&vec![128.0; PATCH_DIM], 0.0, 0.0), None);

    assert!(compute_icon_descriptor(width, height, &solid_rgb(width, height, [0; 3]))
        .unwrap()
        .iter()
        .all(|v| *v == 0.0));
}

#[test]
fn roi_and_image_dimensions_are_validated() {
    let mut invalid_boxes = BTreeMap::new();
    invalid_boxes.insert("outside".to_owned(), Roi::new(-0.1, 0.0, 0.5, 0.5));
    assert!(DirtyRegionTracker::new(invalid_boxes, 1.0, 100.0, (4, 4)).is_err());

    let mut valid_boxes = BTreeMap::new();
    valid_boxes.insert("full".to_owned(), Roi::new(0.0, 0.0, 1.0, 1.0));
    let mut tracker = DirtyRegionTracker::new(valid_boxes, 1.0, 100.0, (4, 4)).unwrap();
    assert!(tracker.inspect(4, 4, &[0; 3], 0.0).is_err());
}

#[test]
fn digit_patch_dimensions_match_the_public_constants() {
    assert_eq!(PATCH_W * PATCH_H, PATCH_DIM);
}
