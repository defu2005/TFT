//! Vòng lặp `makeScenario`, `countTargets`, `simulateArm`, `runScenario`.
//! Thứ tự rút và ba arm giữ nguyên bản JS.

use serde::{Deserialize, Serialize};

use crate::profile::Profile;
use crate::rng::rng_for;

pub const ARMS: [Arm; 3] = [Arm::Hold, Arm::Roll, Arm::LevelThenRoll];

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Arm {
    Hold,
    Roll,
    LevelThenRoll,
}

impl Arm {
    pub fn parse(name: &str) -> Option<Self> {
        match name {
            "hold" => Some(Self::Hold),
            "roll" => Some(Self::Roll),
            "level_then_roll" => Some(Self::LevelThenRoll),
            _ => None,
        }
    }
}

#[derive(Clone, Debug)]
pub struct SimError(pub String);

impl std::fmt::Display for SimError {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        formatter.write_str(&self.0)
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub enum PoolPressure {
    #[serde(rename = "open")]
    Open,
    #[serde(rename = "contested")]
    Contested,
    #[serde(rename = "depleted")]
    Depleted,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct Scenario {
    pub id: i32,
    pub level: i32,
    pub gold: i32,
    #[serde(rename = "targetTier")]
    pub target_tier: i32,
    pub need: i32,
    pub available: i32,
    pub others: i32,
    #[serde(rename = "currentTargets")]
    pub current_targets: i32,
    #[serde(rename = "xpRemaining")]
    pub xp_remaining: i32,
    #[serde(rename = "poolPressure")]
    pub pool_pressure: PoolPressure,
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
pub struct ArmTotals {
    pub hit: i64,
    pub copies: i64,
    pub gold: i64,
    pub interest: i64,
    pub level: i64,
    pub refreshes: i64,
}

impl ArmTotals {
    fn add_outcome(&mut self, outcome: &ArmOutcome) {
        self.hit += i64::from(outcome.hit);
        self.copies += i64::from(outcome.copies);
        self.gold += i64::from(outcome.gold);
        self.interest += i64::from(outcome.interest);
        self.level += i64::from(outcome.level);
        self.refreshes += i64::from(outcome.refreshes);
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct ArmOutcome {
    pub hit: i32,
    pub copies: i32,
    pub gold: i32,
    pub interest: i32,
    pub level: i32,
    pub refreshes: i32,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct Arms {
    pub hold: ArmTotals,
    pub roll: ArmTotals,
    #[serde(rename = "level_then_roll")]
    pub level_then_roll: ArmTotals,
}

impl Arms {
    fn zero() -> Self {
        Self {
            hold: ArmTotals::default(),
            roll: ArmTotals::default(),
            level_then_roll: ArmTotals::default(),
        }
    }

    fn add(&mut self, arm: Arm, outcome: &ArmOutcome) {
        self.slot_mut(arm).add_outcome(outcome);
    }

    fn slot_mut(&mut self, arm: Arm) -> &mut ArmTotals {
        match arm {
            Arm::Hold => &mut self.hold,
            Arm::Roll => &mut self.roll,
            Arm::LevelThenRoll => &mut self.level_then_roll,
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct PairCounts {
    pub gain: i64,
    pub loss: i64,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct PairedHit {
    #[serde(rename = "roll_vs_hold")]
    pub roll_vs_hold: PairCounts,
    #[serde(rename = "level_vs_roll")]
    pub level_vs_roll: PairCounts,
}

impl PairedHit {
    fn zero() -> Self {
        Self {
            roll_vs_hold: PairCounts { gain: 0, loss: 0 },
            level_vs_roll: PairCounts { gain: 0, loss: 0 },
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct RunResult {
    pub scenario: Scenario,
    pub arms: Arms,
    #[serde(rename = "pairedHit")]
    pub paired_hit: PairedHit,
}

/// Lãi của engine: `(gold / 10) | 0`, trần 5, không nâng phần âm lên 0.
pub fn interest_gold(gold: i32) -> i32 {
    let stacks = (f64::from(gold) / 10.0) as i32;
    if stacks > 5 {
        5
    } else {
        stacks
    }
}

fn odds_row(profile: &Profile, level: i32) -> Result<&[f64], SimError> {
    profile
        .odds
        .get(usize::try_from(level).unwrap_or(usize::MAX))
        .and_then(|row| row.as_deref())
        .ok_or_else(|| SimError(format!("no odds for level {level}")))
}

fn pick_tier(odds: &[f64], draw: f64) -> i32 {
    let mut cumulative = 0.0;
    let mut last_eligible = 0;
    for (index, probability) in odds.iter().enumerate() {
        let tier = (index + 1) as i32;
        if *probability > 0.0 {
            last_eligible = tier;
        }
        cumulative += *probability;
        if draw < cumulative {
            return tier;
        }
    }
    last_eligible
}

pub fn count_targets(
    level: i32,
    target_tier: i32,
    mut available: i32,
    mut others: i32,
    rng: &mut dyn FnMut() -> f64,
    profile: &Profile,
) -> Result<i32, SimError> {
    let odds = odds_row(profile, level)?;
    let mut targets = 0;
    for _ in 0..profile.shop_size {
        let tier = pick_tier(odds, rng());
        let copy_draw = rng();
        if tier != target_tier || available == 0 {
            continue;
        }
        let pool = f64::from(available) + f64::from(others);
        if copy_draw * pool < f64::from(available) {
            available -= 1;
            targets += 1;
        } else {
            others -= 1;
        }
    }
    Ok(targets)
}

fn floor_mul(draw: f64, scale: f64) -> i32 {
    (draw * scale).floor() as i32
}

fn ceil_div(numer: i32, denom: i32) -> i32 {
    (f64::from(numer) / f64::from(denom)).ceil() as i32
}

pub fn make_scenario(seed: u32, id: i32, profile: &Profile) -> Result<Scenario, SimError> {
    if id < 0 {
        return Err(SimError("scenario id must be >= 0".into()));
    }
    let mut rng = rng_for(seed, id, -1);
    let level = 5 + id % 4;
    let target_tier = 1 + (id / 4) % 4;
    let need = 1 + (id / 16) % 3;
    let pool_pressure = match (id / 48) % 3 {
        0 => PoolPressure::Open,
        1 => PoolPressure::Contested,
        _ => PoolPressure::Depleted,
    };
    let xp_remaining = 1 + floor_mul(rng.next_f64(), 12.0);
    let xp_spend = ceil_div(xp_remaining, profile.xp_per_buy) * profile.xp_cost;
    let gold_roll = 30 + floor_mul(rng.next_f64(), 31.0);
    let gold = gold_roll.max(profile.scenario_reserve + xp_spend + need * target_tier);
    let pool_copies = *profile
        .pool_copies
        .get(target_tier as usize)
        .ok_or_else(|| SimError(format!("no pool size for tier {target_tier}")))?;
    let champions = *profile
        .champions_per_tier
        .get(target_tier as usize)
        .ok_or_else(|| SimError(format!("no champion count for tier {target_tier}")))?;
    let available = match pool_pressure {
        PoolPressure::Depleted => floor_mul(rng.next_f64(), f64::from(need)),
        PoolPressure::Contested => need + floor_mul(rng.next_f64(), 4.0),
        PoolPressure::Open => pool_copies - need,
    };
    let others_draw = rng.next_f64();
    let others = ((f64::from(champions - 1) * f64::from(pool_copies)) * (0.7 + others_draw * 0.3))
        .floor() as i32;
    let current_targets = count_targets(
        level,
        target_tier,
        available,
        others,
        &mut || rng.next_f64(),
        profile,
    )?;
    Ok(Scenario {
        id,
        level,
        gold,
        target_tier,
        need,
        available,
        others,
        current_targets,
        xp_remaining,
        pool_pressure,
    })
}

pub fn simulate_arm(
    scenario: &Scenario,
    arm: Arm,
    rng: &mut dyn FnMut() -> f64,
    profile: &Profile,
) -> Result<ArmOutcome, SimError> {
    let price = scenario.target_tier;
    if price <= 0 {
        return Err(SimError("target tier must be positive".into()));
    }
    let max_affordable =
        (f64::from(scenario.gold - profile.reserve) / f64::from(price)).floor() as i32;
    let max_affordable = max_affordable.max(0);
    let mut bought = scenario
        .current_targets
        .min(scenario.need)
        .min(max_affordable);
    let mut gold = scenario.gold - bought * price;
    let mut level = scenario.level;
    if arm == Arm::LevelThenRoll {
        let spend = ceil_div(scenario.xp_remaining, profile.xp_per_buy) * profile.xp_cost;
        if gold - spend < profile.reserve {
            return Err(SimError(
                "level action is not affordable within reserve".into(),
            ));
        }
        gold -= spend;
        level += 1;
    }
    let mut refreshes = 0;
    if arm != Arm::Hold {
        while bought < scenario.need
            && scenario.available > bought
            && gold >= profile.reserve + profile.refresh_cost + price
        {
            gold -= profile.refresh_cost;
            refreshes += 1;
            let offers = count_targets(
                level,
                price,
                scenario.available - bought,
                scenario.others,
                rng,
                profile,
            )?;
            let room = (f64::from(gold - profile.reserve) / f64::from(price)).floor() as i32;
            let purchases = offers.min(scenario.need - bought).min(room.max(0));
            gold -= purchases * price;
            bought += purchases;
        }
    }
    Ok(ArmOutcome {
        hit: i32::from(bought == scenario.need),
        copies: bought,
        gold,
        interest: interest_gold(gold),
        level,
        refreshes,
    })
}

pub fn run_scenario(
    seed: u32,
    id: i32,
    trials: i32,
    profile: &Profile,
) -> Result<RunResult, SimError> {
    if trials < 1 {
        return Err(SimError("trials must be >= 1".into()));
    }
    let scenario = make_scenario(seed, id, profile)?;
    let mut arms = Arms::zero();
    let mut paired_hit = PairedHit::zero();
    for trial in 0..trials {
        let mut outcomes = [None; 3];
        for (index, arm) in ARMS.iter().enumerate() {
            let mut rng = rng_for(seed, id, trial);
            let outcome = simulate_arm(&scenario, *arm, &mut || rng.next_f64(), profile)?;
            arms.add(*arm, &outcome);
            outcomes[index] = Some(outcome);
        }
        let hit = |arm: Arm| outcomes[arm_index(arm)].unwrap().hit;
        for (pair, first, second) in [
            (&mut paired_hit.roll_vs_hold, Arm::Roll, Arm::Hold),
            (&mut paired_hit.level_vs_roll, Arm::LevelThenRoll, Arm::Roll),
        ] {
            let delta = hit(first) - hit(second);
            if delta > 0 {
                pair.gain += 1;
            }
            if delta < 0 {
                pair.loss += 1;
            }
        }
    }
    Ok(RunResult {
        scenario,
        arms,
        paired_hit,
    })
}

fn arm_index(arm: Arm) -> usize {
    match arm {
        Arm::Hold => 0,
        Arm::Roll => 1,
        Arm::LevelThenRoll => 2,
    }
}

pub fn run_range(
    seed: u32,
    from: i32,
    to: i32,
    trials: i32,
    profile: &Profile,
) -> Result<Vec<RunResult>, SimError> {
    if from < 0 || to <= from {
        return Err(SimError("id range must satisfy 0 <= from < to".into()));
    }
    let mut rows = Vec::with_capacity((to - from) as usize);
    for id in from..to {
        rows.push(run_scenario(seed, id, trials, profile)?);
    }
    Ok(rows)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::profile::{all_one_tier_profile, default_profile, profile_with_reserve};
    use crate::rng::rng_for;

    fn example() -> Scenario {
        Scenario {
            id: 0,
            level: 1,
            gold: 42,
            target_tier: 1,
            need: 3,
            available: 3,
            others: 0,
            current_targets: 1,
            xp_remaining: 5,
            pool_pressure: PoolPressure::Open,
        }
    }

    #[test]
    fn one_refresh_cannot_offer_more_copies_than_the_pool() {
        let profile = all_one_tier_profile();
        let mut zero = || 0.0;
        assert_eq!(count_targets(1, 1, 2, 0, &mut zero, &profile).unwrap(), 2);
        assert_eq!(count_targets(1, 1, 0, 0, &mut zero, &profile).unwrap(), 0);
    }

    #[test]
    fn arms_account_for_opening_purchase_refresh_xp_and_interest() {
        let profile = all_one_tier_profile();
        let scenario = example();
        let mut zero = || 0.0;
        assert_eq!(
            simulate_arm(&scenario, Arm::Hold, &mut zero, &profile).unwrap(),
            ArmOutcome {
                hit: 0,
                copies: 1,
                gold: 41,
                interest: 4,
                level: 1,
                refreshes: 0
            }
        );
        assert_eq!(
            simulate_arm(&scenario, Arm::Roll, &mut zero, &profile).unwrap(),
            ArmOutcome {
                hit: 1,
                copies: 3,
                gold: 37,
                interest: 3,
                level: 1,
                refreshes: 1
            }
        );
        assert_eq!(
            simulate_arm(&scenario, Arm::LevelThenRoll, &mut zero, &profile).unwrap(),
            ArmOutcome {
                hit: 0,
                copies: 2,
                gold: 30,
                interest: 3,
                level: 2,
                refreshes: 1
            }
        );
    }

    #[test]
    fn generated_arms_respect_reserve_and_rerun_is_stable() {
        let profile = default_profile();
        let first = run_scenario(17, 27, 16, &profile).unwrap();
        for id in 0..150 {
            let scenario = make_scenario(17, id, &profile).unwrap();
            let mut roll_rng = rng_for(17, id, 0);
            let mut level_rng = rng_for(17, id, 0);
            let roll =
                simulate_arm(&scenario, Arm::Roll, &mut || roll_rng.next_f64(), &profile).unwrap();
            let level = simulate_arm(
                &scenario,
                Arm::LevelThenRoll,
                &mut || level_rng.next_f64(),
                &profile,
            )
            .unwrap();
            assert!(
                roll.gold >= profile.reserve && level.gold >= profile.reserve,
                "id {id}"
            );
            assert!(roll.copies <= scenario.available && level.copies <= scenario.available);
            assert_eq!(level.level, scenario.level + 1);
        }
        assert_eq!(run_scenario(17, 27, 16, &profile).unwrap(), first);
    }

    #[test]
    fn reserve_sweep_keeps_the_same_state_and_changes_the_spend_limit() {
        let low = profile_with_reserve(20, 40);
        let high = profile_with_reserve(40, 40);
        for id in 0..150 {
            let scenario = make_scenario(17, id, &low).unwrap();
            assert_eq!(make_scenario(17, id, &high).unwrap(), scenario);
            let mut low_rng = rng_for(17, id, 0);
            let mut high_rng = rng_for(17, id, 0);
            let lower =
                simulate_arm(&scenario, Arm::Roll, &mut || low_rng.next_f64(), &low).unwrap();
            let higher =
                simulate_arm(&scenario, Arm::Roll, &mut || high_rng.next_f64(), &high).unwrap();
            assert!(lower.copies >= higher.copies, "id {id}");
            assert!(
                lower.gold <= higher.gold && higher.gold >= high.reserve,
                "id {id}"
            );
        }
    }

    #[test]
    fn level_action_rejects_spend_that_breaks_reserve() {
        let profile = default_profile();
        let scenario = Scenario {
            id: 0,
            level: 5,
            gold: 30,
            target_tier: 1,
            need: 1,
            available: 10,
            others: 10,
            current_targets: 0,
            xp_remaining: 5,
            pool_pressure: PoolPressure::Open,
        };
        let mut zero = || 0.0;
        let error = simulate_arm(&scenario, Arm::LevelThenRoll, &mut zero, &profile).unwrap_err();
        assert_eq!(error.0, "level action is not affordable within reserve");
    }
}
