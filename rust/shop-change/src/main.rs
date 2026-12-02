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
    fn observe(&mut self, pixels: [u8; SHOP_BYTES], pts: i64) -> Option<(u64, i64, usize)> {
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

    fn flat(value: u8) -> [u8; SHOP_BYTES] { [value; SHOP_BYTES] }

    #[test]
    fn ignores_small_pointer_or_glow_changes() {
        let mut d = Detector::default();
        d.observe(flat(100), 0);
        for pts in 1..8 {
            let mut cursor_and_glow = flat(100);
            let slot = 2 * PIXELS;
            cursor_and_glow[slot..slot + 32].fill(if pts % 2 == 0 { 240 } else { 190 });
            assert_eq!(d.observe(cursor_and_glow, pts), None);
        }
    }

    #[test]
    fn detects_one_changed_shop_slot_after_persistence() {
        let mut d = Detector::default();
        d.observe(flat(100), 0);
        let mut one_slot = flat(100);
        one_slot[2 * PIXELS..3 * PIXELS].fill(220);
        assert_eq!(d.observe(one_slot, 1), None);
        assert_eq!(d.observe(one_slot, 2), Some((1, 2, 2)));
    }
}
