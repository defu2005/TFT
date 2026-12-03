//! RNG 32-bit của `rngFor` trong `scripts/economy-pilot/simulation.js`.
//!
//! `Math.imul`, `^`, `|` và `>>>` đều đi qua ToInt32 / ToUint32. Phép `+` trong
//! `value ^= value + imul(...)` là cộng f64 của hai int32, rồi `^` đưa tổng về
//! int32. Tổng hai int32 luôn khớp `wrapping_add`.

/// Nhân int32 bọc modulo 2^32, giống `Math.imul`.
fn imul(left: i32, right: i32) -> i32 {
    left.wrapping_mul(right)
}

/// ToInt32 của một seed không âm trong `[0, 2^32)`.
fn to_int32_seed(seed: u32) -> i32 {
    seed as i32
}

#[derive(Clone, Debug)]
pub struct JsRng {
    state: i32,
}

impl JsRng {
    pub fn new(seed: u32, scenario: i32, trial: i32) -> Self {
        let state = to_int32_seed(seed)
            ^ imul(scenario.wrapping_add(1), 0x9e3779b1u32 as i32)
            ^ imul(trial.wrapping_add(2), 0x85ebca77u32 as i32);
        Self { state }
    }

    /// Một lần rút trong `[0, 1)`, bằng `k / 2^32` với `k` uint32.
    pub fn next_f64(&mut self) -> f64 {
        self.state = self.state.wrapping_add(0x6d2b79f5u32 as i32);
        let state = self.state;
        let mut value = imul(state ^ ((state as u32) >> 15) as i32, state | 1);
        let mixed = imul(value ^ ((value as u32) >> 7) as i32, value | 61);
        value ^= value.wrapping_add(mixed);
        let bits = (value ^ ((value as u32) >> 14) as i32) as u32;
        f64::from(bits) / 4294967296.0
    }
}

pub fn rng_for(seed: u32, scenario: i32, trial: i32) -> JsRng {
    JsRng::new(seed, scenario, trial)
}

pub fn rng_draws(seed: u32, scenario: i32, trial: i32, count: usize) -> Vec<f64> {
    let mut rng = rng_for(seed, scenario, trial);
    (0..count).map(|_| rng.next_f64()).collect()
}
