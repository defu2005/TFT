use std::io::{self, Read, Write};

const PIXELS: usize = 16 * 16;
const SHOP_BYTES: usize = PIXELS * 5;

#[derive(Default)]
struct Detector {
    previous: Option<[u8; SHOP_BYTES]>,
    pending_slot: Option<usize>,
    pending_count: u8,
    version: u64,
}

impl Detector {
    fn normalize(mut pixels: [u8; SHOP_BYTES]) -> [u8; SHOP_BYTES] {
        for slot in 0..5 {
            let start = slot * PIXELS;
            let mut histogram = [0u16; 256];
            for value in &pixels[start..start + PIXELS] {
                histogram[*value as usize] += 1;
            }
            let mut ranks = [0u8; 256];
            let mut cumulative = 0u16;
            for value in 0..256 {
                cumulative += histogram[value];
                ranks[value] = (cumulative as u32 * 255 / PIXELS as u32) as u8;
            }
            for value in &mut pixels[start..start + PIXELS] {
                *value = ranks[*value as usize];
            }
        }
        pixels
    }

    fn observe(&mut self, pixels: [u8; SHOP_BYTES], pts: i64) -> Option<(u64, i64, usize)> {
        let pixels = Self::normalize(pixels);
        let Some(previous) = &self.previous else {
            self.previous = Some(pixels);
            return None;
        };
        let mut changed = None;
        for slot in 0..5 {
            let start = slot * PIXELS;
            let count = (0..PIXELS).filter(|i| {
                previous[start + i].abs_diff(pixels[start + i]) >= 28
            }).count();
            let mean: u32 = (0..PIXELS).map(|i| previous[start + i].abs_diff(pixels[start + i]) as u32).sum::<u32>() / PIXELS as u32;
            if count >= PIXELS * 38 / 100 && mean >= 20 {
                changed = Some(slot);
                break;
            }
        }
        if changed == self.pending_slot && changed.is_some() {
            self.pending_count = self.pending_count.saturating_add(1);
        } else {
            self.pending_slot = changed;
            self.pending_count = u8::from(changed.is_some());
        }
        if self.pending_count >= 2 {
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
        assert_eq!(d.observe(one_slot, 1), None);
        assert_eq!(d.observe(one_slot, 2), Some((1, 2, 2)));
    }
}
