//! Hồ sơ synthetic mặc định. Số lấy từ `src/data/rules.js` tại base
//! `013450a6` (trùng `profile.js` / `odds.js` của commit đối chiếu).

#[derive(Clone, Debug)]
pub struct Profile {
    pub label: String,
    /// Hàng 0 không dùng, level N nằm ở chỉ số N. `None` là `null` của JS.
    pub odds: Vec<Option<Vec<f64>>>,
    pub pool_copies: Vec<i32>,
    pub champions_per_tier: Vec<i32>,
    pub xp_per_buy: i32,
    pub xp_cost: i32,
    pub refresh_cost: i32,
    pub shop_size: i32,
    pub reserve: i32,
    pub scenario_reserve: i32,
}

pub fn default_profile() -> Profile {
    Profile {
        label: "synthetic-default-profile".to_string(),
        odds: vec![
            None,
            Some(vec![1.0, 0.0, 0.0, 0.0, 0.0]),
            Some(vec![1.0, 0.0, 0.0, 0.0, 0.0]),
            Some(vec![0.75, 0.25, 0.0, 0.0, 0.0]),
            Some(vec![0.55, 0.30, 0.15, 0.0, 0.0]),
            Some(vec![0.45, 0.33, 0.20, 0.02, 0.0]),
            Some(vec![0.30, 0.40, 0.25, 0.05, 0.0]),
            Some(vec![0.19, 0.30, 0.40, 0.10, 0.01]),
            Some(vec![0.17, 0.24, 0.32, 0.24, 0.03]),
            Some(vec![0.15, 0.18, 0.25, 0.30, 0.12]),
            Some(vec![0.05, 0.10, 0.20, 0.40, 0.25]),
            Some(vec![0.01, 0.02, 0.12, 0.50, 0.35]),
        ],
        pool_copies: vec![0, 30, 25, 18, 10, 9],
        champions_per_tier: vec![0, 13, 13, 13, 12, 8],
        xp_per_buy: 4,
        xp_cost: 4,
        refresh_cost: 2,
        shop_size: 5,
        reserve: 30,
        scenario_reserve: 30,
    }
}

/// Profile của test JS: mọi slot ra đúng một tier, shop vẫn 5 ô.
pub fn all_one_tier_profile() -> Profile {
    let mut profile = default_profile();
    profile.odds = vec![None, Some(vec![1.0]), Some(vec![1.0])];
    profile.shop_size = 5;
    profile
}

pub fn profile_with_reserve(reserve: i32, scenario_reserve: i32) -> Profile {
    let mut profile = default_profile();
    profile.reserve = reserve;
    profile.scenario_reserve = scenario_reserve;
    profile
}
