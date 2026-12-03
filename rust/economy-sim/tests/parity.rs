use economy_sim::{
    all_one_tier_profile, count_targets, default_profile, make_scenario, profile_with_reserve,
    rng_draws, rows_sha256, run_range, run_scenario, simulate_arm, Arm, ArmOutcome, Profile,
    RunResult, Scenario, RNG_ABS_TOLERANCE, RNG_JSON_ABS_TOLERANCE,
};
use serde::Deserialize;

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Fixtures {
    schema: String,
    integer_contract: String,
    rng_abs_tolerance: f64,
    rng_json_abs_tolerance: f64,
    rng: Vec<RngCase>,
    run_scenario: Vec<RunCase>,
    simulate_arm: Vec<ArmCase>,
    count_targets: Vec<CountCase>,
    reserve_sweep: Vec<ReserveCase>,
    level_unaffordable: LevelCase,
    named: Named,
    batch_sha256: Vec<BatchCase>,
}

#[derive(Deserialize)]
struct RngCase {
    seed: u32,
    scenario: i32,
    trial: i32,
    draws: Vec<Draw>,
}

#[derive(Deserialize)]
struct Draw {
    draw: f64,
    bits: u32,
}

#[derive(Deserialize)]
struct RunCase {
    seed: u32,
    id: i32,
    trials: i32,
    result: RunResult,
}

#[derive(Deserialize)]
struct ArmCase {
    arm: String,
    rng: String,
    profile: String,
    scenario: Scenario,
    result: ArmOutcome,
}

#[derive(Deserialize)]
struct CountCase {
    level: i32,
    #[serde(rename = "targetTier")]
    target_tier: i32,
    available: i32,
    others: i32,
    rng: String,
    profile: String,
    result: i32,
}

#[derive(Deserialize)]
struct ReserveCase {
    seed: u32,
    id: i32,
    scenario: Scenario,
    low: ArmOutcome,
    high: ArmOutcome,
}

#[derive(Deserialize)]
struct LevelCase {
    scenario: Scenario,
    error: String,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Named {
    open_shop: Scenario,
    contested: Scenario,
    depleted_empty: Scenario,
    depleted_roll: ArmOutcome,
    open_hold: ArmOutcome,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct BatchCase {
    seed: u32,
    from: i32,
    to: i32,
    trials: i32,
    reserve: i32,
    scenario_reserve: i32,
    rows_sha256: String,
}

fn load() -> Fixtures {
    let path = concat!(env!("CARGO_MANIFEST_DIR"), "/fixtures/parity.json");
    let text = std::fs::read_to_string(path).expect("fixtures/parity.json");
    serde_json::from_str(&text).expect("fixture schema")
}

fn profile_named(name: &str) -> Profile {
    match name {
        "all-one-tier" => all_one_tier_profile(),
        "default" => default_profile(),
        other => panic!("unknown profile {other}"),
    }
}

#[test]
fn fixtures_match_the_reference_kernel_before_timing() {
    let fixtures = load();
    assert_eq!(fixtures.schema, "tft.economy-kernel.fixtures.v1");
    assert_eq!(fixtures.integer_contract, "exact");
    assert_eq!(fixtures.rng_abs_tolerance, RNG_ABS_TOLERANCE);
    assert_eq!(fixtures.rng_json_abs_tolerance, RNG_JSON_ABS_TOLERANCE);
    assert_eq!(RNG_ABS_TOLERANCE, 0.0);

    let mut max_kernel = 0.0_f64;
    let mut max_json = 0.0_f64;
    for case in &fixtures.rng {
        let actual = rng_draws(case.seed, case.scenario, case.trial, case.draws.len());
        for (got, expected) in actual.iter().zip(&case.draws) {
            let exact = f64::from(expected.bits) / 4294967296.0;
            max_kernel = max_kernel.max((got - exact).abs());
            max_json = max_json.max((got - expected.draw).abs());
            let bits = (got * 4294967296.0).round() as u32;
            assert_eq!(
                bits, expected.bits,
                "seed {} scenario {} trial {}",
                case.seed, case.scenario, case.trial
            );
        }
    }
    assert!(
        max_kernel <= RNG_ABS_TOLERANCE,
        "RNG kernel abs error {max_kernel} exceeds tolerance {RNG_ABS_TOLERANCE}"
    );
    assert!(
        max_json <= RNG_JSON_ABS_TOLERANCE,
        "RNG JSON abs error {max_json} exceeds tolerance {RNG_JSON_ABS_TOLERANCE}"
    );

    for case in &fixtures.run_scenario {
        let actual = run_scenario(case.seed, case.id, case.trials, &default_profile()).unwrap();
        assert_eq!(
            actual, case.result,
            "seed {} id {} trials {}",
            case.seed, case.id, case.trials
        );
    }

    for case in &fixtures.simulate_arm {
        assert_eq!(case.rng, "zero");
        let profile = profile_named(&case.profile);
        let mut zero = || 0.0;
        let arm = Arm::parse(&case.arm).unwrap();
        let actual = simulate_arm(&case.scenario, arm, &mut zero, &profile).unwrap();
        assert_eq!(actual, case.result, "{}", case.arm);
    }

    for case in &fixtures.count_targets {
        assert_eq!(case.rng, "zero");
        let profile = profile_named(&case.profile);
        let mut zero = || 0.0;
        let actual = count_targets(
            case.level,
            case.target_tier,
            case.available,
            case.others,
            &mut zero,
            &profile,
        )
        .unwrap();
        assert_eq!(actual, case.result);
    }

    let low = profile_with_reserve(20, 40);
    let high = profile_with_reserve(40, 40);
    for case in &fixtures.reserve_sweep {
        let scenario = make_scenario(case.seed, case.id, &low).unwrap();
        assert_eq!(make_scenario(case.seed, case.id, &high).unwrap(), scenario);
        assert_eq!(scenario, case.scenario);
        let mut low_rng = economy_sim::rng_for(case.seed, case.id, 0);
        let mut high_rng = economy_sim::rng_for(case.seed, case.id, 0);
        let lower = simulate_arm(&scenario, Arm::Roll, &mut || low_rng.next_f64(), &low).unwrap();
        let higher =
            simulate_arm(&scenario, Arm::Roll, &mut || high_rng.next_f64(), &high).unwrap();
        assert_eq!(lower, case.low);
        assert_eq!(higher, case.high);
        assert!(lower.copies >= higher.copies);
        assert!(higher.gold >= high.reserve);
    }

    let mut zero = || 0.0;
    let error = simulate_arm(
        &fixtures.level_unaffordable.scenario,
        Arm::LevelThenRoll,
        &mut zero,
        &default_profile(),
    )
    .unwrap_err();
    assert_eq!(error.0, fixtures.level_unaffordable.error);

    let open = make_scenario(17, 0, &default_profile()).unwrap();
    let contested = make_scenario(17, 48, &default_profile()).unwrap();
    let depleted = make_scenario(17, 96, &default_profile()).unwrap();
    assert_eq!(open, fixtures.named.open_shop);
    assert_eq!(contested, fixtures.named.contested);
    assert_eq!(depleted, fixtures.named.depleted_empty);
    assert_eq!(depleted.available, 0);
    assert_eq!(depleted.current_targets, 0);
    let mut depleted_rng = economy_sim::rng_for(17, 96, 0);
    let mut open_rng = economy_sim::rng_for(17, 0, 0);
    assert_eq!(
        simulate_arm(
            &depleted,
            Arm::Roll,
            &mut || depleted_rng.next_f64(),
            &default_profile()
        )
        .unwrap(),
        fixtures.named.depleted_roll
    );
    assert_eq!(
        simulate_arm(
            &open,
            Arm::Hold,
            &mut || open_rng.next_f64(),
            &default_profile()
        )
        .unwrap(),
        fixtures.named.open_hold
    );
    assert_eq!(fixtures.named.open_hold.refreshes, 0);
    assert_eq!(fixtures.named.depleted_roll.copies, 0);
    assert_eq!(fixtures.named.depleted_roll.refreshes, 0);

    for case in &fixtures.batch_sha256 {
        let mut profile = default_profile();
        profile.reserve = case.reserve;
        profile.scenario_reserve = case.scenario_reserve;
        let rows = run_range(case.seed, case.from, case.to, case.trials, &profile).unwrap();
        let digest = rows_sha256(&rows).unwrap();
        assert_eq!(digest, case.rows_sha256, "batch seed {}", case.seed);
    }
}
