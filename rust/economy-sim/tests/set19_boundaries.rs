use economy_sim::{
    count_targets, default_profile, interest_gold, profile_with_reserve, rng_for, rows_sha256,
    run_range, simulate_arm, Arm, PoolPressure, Scenario,
};

#[test]
fn verifies_interest_brackets_zero_to_fifty_and_clamp() {
    let cases = [
        (-10, -1),
        (-1, 0),
        (0, 0),
        (9, 0),
        (10, 1),
        (19, 1),
        (20, 2),
        (29, 2),
        (30, 3),
        (39, 3),
        (40, 4),
        (49, 4),
        (50, 5),
        (59, 5),
        (60, 5),
        (120, 5),
    ];
    for (gold, expected) in cases {
        assert_eq!(interest_gold(gold), expected, "gold={gold}");
    }
}

#[test]
fn verifies_depleted_pool_zero_available_and_unaffordable_reserve_guards() {
    let profile = default_profile();

    // Zero available copies yields zero hits and zero refreshes even with ample gold.
    let depleted = Scenario {
        id: 101,
        level: 8,
        gold: 80,
        target_tier: 4,
        need: 2,
        available: 0,
        others: 88,
        current_targets: 0,
        xp_remaining: 8,
        pool_pressure: PoolPressure::Depleted,
    };
    for arm in [Arm::Hold, Arm::Roll] {
        let mut rng = rng_for(7, 101, 0);
        let outcome = simulate_arm(&depleted, arm, &mut || rng.next_f64(), &profile).unwrap();
        assert_eq!(outcome.hit, 0);
        assert_eq!(outcome.copies, 0);
        assert_eq!(outcome.refreshes, 0);
        assert_eq!(outcome.interest, 5);
    }

    // LevelThenRoll fails cleanly if XP spend breaches reserve, and succeeds right at reserve boundary.
    let low_reserve_profile = profile_with_reserve(20, 20);
    let tight = Scenario {
        id: 102,
        level: 7,
        gold: 23,
        target_tier: 3,
        need: 1,
        available: 6,
        others: 60,
        current_targets: 0,
        xp_remaining: 4,
        pool_pressure: PoolPressure::Open,
    };
    let mut rng_fail = rng_for(9, 102, 0);
    assert!(simulate_arm(
        &tight,
        Arm::LevelThenRoll,
        &mut || rng_fail.next_f64(),
        &low_reserve_profile
    )
    .is_err());

    let affordable = Scenario { gold: 24, ..tight };
    let mut rng_ok = rng_for(9, 102, 0);
    let ok = simulate_arm(
        &affordable,
        Arm::LevelThenRoll,
        &mut || rng_ok.next_f64(),
        &low_reserve_profile,
    )
    .unwrap();
    assert_eq!(ok.level, 8);
    assert_eq!(ok.gold, 20);
    assert_eq!(ok.interest, 2);
    assert_eq!(ok.refreshes, 0);
}

#[test]
fn verifies_level_one_to_ten_odds_and_deterministic_run_hashes() {
    let profile = default_profile();

    // At levels 1..=6, 5-cost shop odds are 0.0 -> zero targets across repeated rolls.
    for level in 1..=6 {
        let mut rng = rng_for(13, level, 0);
        let hits = count_targets(level, 5, 9, 63, &mut || rng.next_f64(), &profile).unwrap();
        assert_eq!(hits, 0, "tier-5 cannot appear at level {level}");
    }

    // Level 1..=10 all resolve odds cleanly, while out-of-range level rejects safely.
    for level in 1..=10 {
        let mut rng = rng_for(21, level, 0);
        assert!(count_targets(level, 1, 10, 50, &mut || rng.next_f64(), &profile).is_ok());
    }
    let mut oob_rng = rng_for(21, 99, 0);
    assert!(count_targets(12, 1, 10, 50, &mut || oob_rng.next_f64(), &profile).is_err());

    // Determinism across repeated identical multi-scenario batches.
    let run_a = run_range(2026, 0, 8, 25, &profile).unwrap();
    let run_b = run_range(2026, 0, 8, 25, &profile).unwrap();
    assert_eq!(run_a, run_b);
    assert_eq!(rows_sha256(&run_a).unwrap(), rows_sha256(&run_b).unwrap());
}
