// Default profile from src/data/rules.js at the pinned Node revision.
const SHOP_ODDS: [[f64; 5]; 12] = [
    [0.0; 5],
    [1.0, 0.0, 0.0, 0.0, 0.0],
    [1.0, 0.0, 0.0, 0.0, 0.0],
    [0.75, 0.25, 0.0, 0.0, 0.0],
    [0.55, 0.30, 0.15, 0.0, 0.0],
    [0.45, 0.33, 0.20, 0.02, 0.0],
    [0.30, 0.40, 0.25, 0.05, 0.0],
    [0.19, 0.30, 0.40, 0.10, 0.01],
    [0.17, 0.24, 0.32, 0.24, 0.03],
    [0.15, 0.18, 0.25, 0.30, 0.12],
    [0.05, 0.10, 0.20, 0.40, 0.25],
    [0.01, 0.02, 0.12, 0.50, 0.35],
];
pub(crate) const POOL_COPIES: [u64; 6] = [0, 30, 25, 18, 10, 9];
const CHAMPS_PER_COST: [u64; 6] = [0, 13, 13, 13, 12, 8];

pub(crate) fn hit_chance(
    level: i32,
    tier: usize,
    copies_left: f64,
    champs_at_cost: Option<u64>,
) -> f64 {
    let odds = SHOP_ODDS[level as usize][tier - 1];
    if odds <= 0.0 || copies_left <= 0.0 {
        return 0.0;
    }
    let champs = champs_at_cost.unwrap_or(CHAMPS_PER_COST[tier]);
    let others = (champs - 1) as f64 * POOL_COPIES[tier] as f64;
    let miss = 1.0 - odds * (copies_left / (copies_left + others));
    1.0 - miss * miss * miss * miss * miss
}

pub(crate) fn interest_gold(gold: i32) -> i32 {
    (gold / 10).min(5)
}
