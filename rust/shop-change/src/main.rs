use std::io::{self, Read, Write};

const SIDE: usize = 16;
const PIXELS: usize = SIDE * SIDE;
const MAX_LIFT_ROWS: usize = 8;
const SINGLE_SLOT_FRAMES: u8 = 9;
const SHOP_BYTES: usize = PIXELS * 5;

#[derive(Default)]
struct Detector {
    previous: Option<[u8; SHOP_BYTES]>,
    pending_slot: Option<usize>,
    pending_count: u8,
    pending_multiple: bool,
    version: u64,
}

impl Detector {
    fn difference(previous: &[u8], current: &[u8]) -> (usize, usize) {
        previous.iter().zip(current).fold((0, 0), |(count, sum), (&a, &b)| {
            let delta = a.abs_diff(b) as usize;
            (count + usize::from(delta >= 28), sum + delta)
        })
    }

    fn is_vertical_motion(previous: &[u8], current: &[u8]) -> bool {
        for rows in 1..=MAX_LIFT_ROWS {
            let split = rows * SIDE;
            let overlap = PIXELS - split;
            for (a, b) in [
                (&previous[..overlap], &current[split..]),
                (&previous[split..], &current[..overlap]),
            ] {
                let mut aligned_a = [0; PIXELS];
                let mut aligned_b = [0; PIXELS];
                let aligned_a = &mut aligned_a[..overlap];
                let aligned_b = &mut aligned_b[..overlap];
                aligned_a.copy_from_slice(a);
                aligned_b.copy_from_slice(b);
                // Ranking the overlap excludes background exposed by the card's motion.
                Self::normalize_slot(aligned_a);
                Self::normalize_slot(aligned_b);
                let (count, sum) = Self::difference(aligned_a, aligned_b);
                // A shifted match must be substantially closer than the change threshold.
                if count * 100 <= overlap * 20 && sum <= overlap * 16 {
                    return true;
                }
            }
        }
        false
    }

    fn normalize_slot(pixels: &mut [u8]) {
        let mut histogram = [0u16; 256];
        for &value in pixels.iter() {
            histogram[value as usize] += 1;
        }
        let mut ranks = [0u8; 256];
        let mut cumulative = 0u16;
        for value in 0..256 {
            cumulative += histogram[value];
            ranks[value] = (cumulative as usize * 255 / pixels.len()) as u8;
        }
        for value in pixels {
            *value = ranks[*value as usize];
        }
    }

    fn observe(&mut self, pixels: [u8; SHOP_BYTES], pts: i64) -> Option<(u64, i64, usize)> {
        let Some(previous) = &self.previous else {
            self.previous = Some(pixels);
            return None;
        };
        let mut changed = None;
        let mut changed_slots = 0;
        for slot in 0..5 {
            let start = slot * PIXELS;
            let before = &previous[start..start + PIXELS];
            let after = &pixels[start..start + PIXELS];
            let mut ranked_before = [0; PIXELS];
            let mut ranked_after = [0; PIXELS];
            ranked_before.copy_from_slice(before);
            ranked_after.copy_from_slice(after);
            Self::normalize_slot(&mut ranked_before);
            Self::normalize_slot(&mut ranked_after);
            let (count, sum) = Self::difference(&ranked_before, &ranked_after);
            if count >= PIXELS * 38 / 100 && sum >= PIXELS * 20
                && !Self::is_vertical_motion(before, after)
            {
                changed.get_or_insert(slot);
                changed_slots += 1;
            }
        }
        let multiple = changed_slots > 1;
        if changed == self.pending_slot && changed.is_some() && multiple == self.pending_multiple {
            self.pending_count = self.pending_count.saturating_add(1);
        } else {
            self.pending_slot = changed;
            self.pending_multiple = multiple;
            self.pending_count = u8::from(changed.is_some());
        }
        // A whole refresh can be confirmed quickly. One displaced card can
        // briefly leave the crop, so require it to differ for longer.
        let required = if multiple { 2 } else { SINGLE_SLOT_FRAMES };
        if self.pending_count >= required {
            let slot = self.pending_slot.take().unwrap();
            self.pending_count = 0;
            self.previous = Some(pixels);
            self.version += 1;
            return Some((self.version, pts, slot));
        }
        if changed.is_none() {
            self.previous = Some(pixels);
        }
        None
    }
}

fn main() -> io::Result<()> {
    let mut input = io::stdin().lock();
    let mut output = io::BufWriter::new(io::stdout().lock());
    let mut detector = Detector::default();
    loop {
        let mut pts_bytes = [0u8; 8];
        match input.read_exact(&mut pts_bytes) {
            Ok(()) => {}
            Err(error) if error.kind() == io::ErrorKind::UnexpectedEof => break,
            Err(error) => return Err(error),
        }
        let mut pixels = [0u8; SHOP_BYTES];
        input.read_exact(&mut pixels)?;
        let event = detector.observe(pixels, i64::from_le_bytes(pts_bytes));
        match event {
            Some((version, pts, slot)) => writeln!(output, "{{\"type\":\"shopChange\",\"shopVersion\":{version},\"pts\":{pts},\"slot\":{}}}", slot + 1)?,
            None => writeln!(output, "{{\"type\":\"sample\"}}")?,
        }
        output.flush()?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn patterned() -> [u8; SHOP_BYTES] {
        let mut pixels = [0u8; SHOP_BYTES];
        for (index, pixel) in pixels.iter_mut().enumerate() {
            *pixel = 80 + ((index * 29 + index / PIXELS * 11) % 81) as u8;
        }
        pixels
    }

    #[test]
    fn ignores_small_pointer_or_glow_changes() {
        let mut d = Detector::default();
        d.observe(patterned(), 0);
        for pts in 1..8 {
            let mut cursor_and_glow = patterned();
            let slot = 2 * PIXELS;
            cursor_and_glow[slot..slot + 32].fill(if pts % 2 == 0 { 240 } else { 190 });
            assert_eq!(d.observe(cursor_and_glow, pts), None);
        }
    }

    #[test]
    fn ignores_a_broad_sheen_that_moves_between_slots() {
        let mut d = Detector::default();
        d.observe(patterned(), 0);
        for pts in 1..11 {
            let mut sheen = patterned();
            let slot = (pts as usize % 5) * PIXELS;
            sheen[slot..slot + 104].fill(210);
            assert_eq!(d.observe(sheen, pts), None);
        }
    }

    #[test]
    fn ignores_global_brightness_and_contrast_changes() {
        let mut d = Detector::default();
        let original = patterned();
        d.observe(original, 0);
        let brighter = original.map(|pixel| ((pixel as u16 * 7 / 5).min(255)) as u8);
        for pts in 1..8 {
            assert_eq!(d.observe(brighter, pts), None);
        }
    }

    #[test]
    fn detects_one_changed_shop_slot_after_persistence() {
        let mut d = Detector::default();
        let original = patterned();
        d.observe(original, 0);
        let mut one_slot = original;
        for (index, pixel) in one_slot[2 * PIXELS..3 * PIXELS].iter_mut().enumerate() {
            *pixel = if index % 2 == 0 { 220 } else { 20 };
        }
        for pts in 1..i64::from(SINGLE_SLOT_FRAMES) {
            assert_eq!(d.observe(one_slot, pts), None);
        }
        let confirmed = i64::from(SINGLE_SLOT_FRAMES);
        assert_eq!(d.observe(one_slot, confirmed), Some((1, confirmed, 2)));
    }

    #[test]
    fn ignores_a_card_lifting_holding_and_settling() {
        let mut d = Detector::default();
        let original = patterned();
        let slot = 2 * PIXELS;
        d.observe(original, 0);
        for (index, rows) in [3, 3, 5, 5, 5, 3, 3, 0, 0].into_iter().enumerate() {
            let mut frame = original;
            let shift = rows * SIDE;
            frame[slot..slot + PIXELS - shift]
                .copy_from_slice(&original[slot + shift..slot + PIXELS]);
            frame[slot + PIXELS - shift..slot + PIXELS].fill(50);
            assert_eq!(d.observe(frame, index as i64 + 1), None, "lift by {rows} rows");
        }
    }
    #[test]
    fn ignores_a_single_card_that_briefly_leaves_the_crop() {
        let mut d = Detector::default();
        let original = patterned();
        d.observe(original, 0);
        let mut hidden = original;
        hidden[2 * PIXELS..3 * PIXELS].fill(0);
        for pts in 1..i64::from(SINGLE_SLOT_FRAMES) {
            assert_eq!(d.observe(hidden, pts), None);
        }
        assert_eq!(d.observe(original, i64::from(SINGLE_SLOT_FRAMES)), None);
    }

    #[test]
    fn confirms_a_multi_slot_change_on_the_second_frame() {
        let mut d = Detector::default();
        let original = patterned();
        d.observe(original, 0);
        let mut refresh = original;
        refresh[..2 * PIXELS].fill(0);
        assert_eq!(d.observe(refresh, 1), None);
        assert_eq!(d.observe(refresh, 2), Some((1, 2, 0)));
    }

}
