//! Kernel economy synthetic, port từ `scripts/economy-pilot/simulation.js`
//! tại `c80d2fd18f2c2e29b865b39162267b3a9d4bca6c` trên `codex/compute-queue`.
//!
//! Commit đó chưa merge. Bản JS trong `reference/simulation.js` chỉ đổi đường
//! import; phần thân phải trùng blob gốc.

mod profile;
mod rng;
mod sim;

pub use profile::{all_one_tier_profile, default_profile, profile_with_reserve, Profile};
pub use rng::{rng_draws, rng_for, JsRng};
pub use sim::{
    count_targets, interest_gold, make_scenario, run_range, run_scenario, simulate_arm, Arm,
    ArmOutcome, ArmTotals, Arms, PairedHit, PoolPressure, RunResult, Scenario, SimError, ARMS,
};

pub const SCHEMA: &str = "tft.economy-kernel.v1";
pub const REFERENCE_COMMIT: &str = "c80d2fd18f2c2e29b865b39162267b3a9d4bca6c";
/// SHA-256 phần thân `simulation.js` sau khi bỏ dòng `import`. Khóa trước khi đo.
pub const REFERENCE_BODY_SHA256: &str =
    "e1de65412de077bf499d80252d4b04ebb704f9e5bfa8eced0fa6868c619854c0";

/// Sai số float của kernel, khóa trước mọi lượt đo thời gian.
/// Mỗi lần rút là `k / 2^32` và phải trùng đúng giá trị đó. Tổng arm là số nguyên.
pub const RNG_ABS_TOLERANCE: f64 = 0.0;

/// Sai số khi một lần rút đi qua JSON thập phân. Không dùng cho hợp đồng batch,
/// vì hợp đồng chỉ có số nguyên. Trần này là 1 ulp ở độ lớn 1 (`2^-52`).
pub const RNG_JSON_ABS_TOLERANCE: f64 = 1.0 / ((1u64 << 52) as f64);

pub fn sha256_hex(bytes: &[u8]) -> String {
    use sha2::{Digest, Sha256};
    let digest = Sha256::digest(bytes);
    const HEX: &[u8; 16] = b"0123456789abcdef";
    let mut out = String::with_capacity(digest.len() * 2);
    for byte in digest {
        out.push(HEX[(byte >> 4) as usize] as char);
        out.push(HEX[(byte & 0x0f) as usize] as char);
    }
    out
}

pub fn rows_canonical_json(rows: &[RunResult]) -> Result<String, SimError> {
    serde_json::to_string(rows).map_err(|error| SimError(error.to_string()))
}

pub fn rows_sha256(rows: &[RunResult]) -> Result<String, SimError> {
    Ok(sha256_hex(rows_canonical_json(rows)?.as_bytes()))
}

pub fn reference_body_sha256() -> String {
    let text = include_str!("../reference/simulation.js");
    let body: String = text
        .lines()
        .filter(|line| !line.starts_with("import "))
        .collect::<Vec<_>>()
        .join("\n");
    sha256_hex(body.trim().as_bytes())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn vendored_simulation_body_matches_the_reference_commit() {
        assert_eq!(reference_body_sha256(), REFERENCE_BODY_SHA256);
        let text = include_str!("../reference/simulation.js");
        assert!(text.contains(
            "state = seed ^ Math.imul(scenario + 1, 0x9e3779b1) ^ Math.imul(trial + 2, 0x85ebca77)"
        ));
        assert!(text.contains("return ((value ^ (value >>> 14)) >>> 0) / 4294967296"));
        assert!(text.contains("export const ARMS = [\"hold\", \"roll\", \"level_then_roll\"]"));
    }
}
