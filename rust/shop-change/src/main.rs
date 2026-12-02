use std::io::{self, Read, Write};

const SIDE: usize = 16;
const PIXELS: usize = SIDE * SIDE;
const MAX_LIFT_ROWS: usize = 8;
const SINGLE_SLOT_FRAMES: u8 = 9;
const SHOP_BYTES: usize = PIXELS * 5;

#[derive(Debug, PartialEq, Eq)]
enum Event {
    Covered,
    Visible,
    Changed { version: u64, slot: usize, reopened: bool },
}

#[derive(Default)]
struct Detector {
    previous: Option<[u8; SHOP_BYTES]>,
    pending_slot: Option<usize>,
    pending_count: u8,
    pending_multiple: bool,
    version: u64,
    covered: bool,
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

    fn is_covered(pixels: &[u8; SHOP_BYTES]) -> bool {
        // The sell panel replaces all five slots with the same dark matte.
        // Allow a little text, cursor, and compression noise on that matte.
        let mut histogram = [0usize; 64];
        for &pixel in pixels {
            if let Some(bin) = histogram.get_mut(pixel as usize) {
                *bin += 1;
            }
        }
        let (support, shade) = (0usize..=55)
            .map(|shade| (histogram[shade.saturating_sub(4)..=shade + 4].iter().sum::<usize>(), shade as u8))
            .max()
            .unwrap();
        if support * 100 < SHOP_BYTES * 90 {
            return false;
        }
        pixels.chunks_exact(PIXELS).all(|slot| {
            slot.iter().filter(|&&value| value.abs_diff(shade) <= 4).count() * 100 >= PIXELS * 90
        })
    }

    fn mark_visible(&mut self) -> bool {
        std::mem::take(&mut self.covered)
    }

    fn observe(&mut self, pixels: [u8; SHOP_BYTES]) -> Option<Event> {
        if Self::is_covered(&pixels) {
            self.pending_slot = None;
            self.pending_count = 0;
            return (!std::mem::replace(&mut self.covered, true)).then_some(Event::Covered);
        }
        let Some(previous) = &self.previous else {
            self.previous = Some(pixels);
            return self.mark_visible().then_some(Event::Visible);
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
            return Some(Event::Changed { version: self.version, slot, reopened: self.mark_visible() });
        }
        if changed.is_none() {
            self.previous = Some(pixels);
            return self.mark_visible().then_some(Event::Visible);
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
        let pts = i64::from_le_bytes(pts_bytes);
        let event = detector.observe(pixels);
        match event {
            Some(Event::Covered) => writeln!(output, "{{\"type\":\"shopCovered\",\"pts\":{pts},\"reason\":\"shop_panel_occluded\"}}")?,
            Some(Event::Visible) => writeln!(output, "{{\"type\":\"shopVisible\",\"pts\":{pts}}}")?,
            Some(Event::Changed { version, slot, reopened }) => writeln!(output,
                "{{\"type\":\"shopChange\",\"shopVersion\":{version},\"pts\":{pts},\"slot\":{},\"reopened\":{reopened}}}", slot + 1)?,
            None => writeln!(output, "{{\"type\":\"sample\",\"pendingChange\":{}}}", detector.pending_slot.is_some())?,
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
        d.observe(patterned());
        for pts in 1..8 {
            let mut cursor_and_glow = patterned();
            let slot = 2 * PIXELS;
            cursor_and_glow[slot..slot + 32].fill(if pts % 2 == 0 { 240 } else { 190 });
            assert_eq!(d.observe(cursor_and_glow), None);
        }
    }

    #[test]
    fn ignores_a_broad_sheen_that_moves_between_slots() {
        let mut d = Detector::default();
        d.observe(patterned());
        for pts in 1..11 {
            let mut sheen = patterned();
            let slot = (pts as usize % 5) * PIXELS;
            sheen[slot..slot + 104].fill(210);
            assert_eq!(d.observe(sheen), None);
        }
    }

    #[test]
    fn ignores_global_brightness_and_contrast_changes() {
        let mut d = Detector::default();
        let original = patterned();
        d.observe(original);
        let brighter = original.map(|pixel| ((pixel as u16 * 7 / 5).min(255)) as u8);
        for _ in 1..8 {
            assert_eq!(d.observe(brighter), None);
        }
    }

    #[test]
    fn detects_one_changed_shop_slot_after_persistence() {
        let mut d = Detector::default();
        let original = patterned();
        d.observe(original);
        let mut one_slot = original;
        for (index, pixel) in one_slot[2 * PIXELS..3 * PIXELS].iter_mut().enumerate() {
            *pixel = if index % 2 == 0 { 220 } else { 20 };
        }
        for _ in 1..SINGLE_SLOT_FRAMES {
            assert_eq!(d.observe(one_slot), None);
        }
        assert_eq!(d.observe(one_slot), Some(Event::Changed { version: 1, slot: 2, reopened: false }));
    }

    #[test]
    fn ignores_a_card_lifting_holding_and_settling() {
        let mut d = Detector::default();
        let original = patterned();
        let slot = 2 * PIXELS;
        d.observe(original);
        for rows in [3, 3, 5, 5, 5, 3, 3, 0, 0] {
            let mut frame = original;
            let shift = rows * SIDE;
            frame[slot..slot + PIXELS - shift]
                .copy_from_slice(&original[slot + shift..slot + PIXELS]);
            frame[slot + PIXELS - shift..slot + PIXELS].fill(50);
            assert_eq!(d.observe(frame), None, "lift by {rows} rows");
        }
    }
    #[test]
    fn ignores_a_single_card_that_briefly_leaves_the_crop() {
        let mut d = Detector::default();
        let original = patterned();
        d.observe(original);
        let mut hidden = original;
        hidden[2 * PIXELS..3 * PIXELS].fill(0);
        for _ in 1..SINGLE_SLOT_FRAMES {
            assert_eq!(d.observe(hidden), None);
        }
        assert_eq!(d.observe(original), None);
    }

    #[test]
    fn confirms_a_multi_slot_change_on_the_second_frame() {
        let mut d = Detector::default();
        let original = patterned();
        d.observe(original);
        let mut refresh = original;
        refresh[..2 * PIXELS].fill(0);
        assert_eq!(d.observe(refresh), None);
        assert_eq!(d.observe(refresh), Some(Event::Changed { version: 1, slot: 0, reopened: false }));
    }

    fn sell_panel() -> [u8; SHOP_BYTES] {
        let mut panel = [19; SHOP_BYTES];
        panel[2 * PIXELS..2 * PIXELS + 15].fill(126);
        panel
    }

    #[test]
    fn covering_and_revealing_the_same_shop_preserves_its_version() {
        let mut d = Detector::default();
        let original = patterned();
        assert_eq!(d.observe(original), None);
        assert_eq!(d.observe(sell_panel()), Some(Event::Covered));
        assert_eq!(d.observe(sell_panel()), None);
        assert_eq!(d.observe(original), Some(Event::Visible));
        assert_eq!(d.observe(original), None);
        assert_eq!(d.version, 0);
    }

    #[test]
    fn a_different_shop_is_confirmed_against_the_last_visible_shop() {
        let mut d = Detector::default();
        let original = patterned();
        let mut different = original;
        different[..2 * PIXELS].fill(2);
        d.observe(original);
        // Pending evidence from before the cover must not count toward reopening.
        assert_eq!(d.observe(different), None);
        assert_eq!(d.observe(sell_panel()), Some(Event::Covered));
        assert_eq!(d.observe(different), None);
        assert_eq!(d.observe(different), Some(Event::Changed { version: 1, slot: 0, reopened: true }));
        assert_eq!(d.observe(different), None);
    }

    #[test]
    fn dark_empty_slot_patterns_are_not_a_flat_panel() {
        let mut empty = [19; SHOP_BYTES];
        for slot in empty.chunks_exact_mut(PIXELS) {
            slot[..64].fill(6);
        }
        assert!(!Detector::is_covered(&empty));
    }
}
