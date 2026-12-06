use serde_json::{json, Value};
use tft_decision_core::{evaluate, evaluate_with_trace, Decision, Unsupported};

fn base_state(gold: Value, level: Value, hp: u32, stage: u32, shop: Value) -> Value {
    json!({
        "gold": gold,
        "level": level,
        "hp": hp,
        "stage": stage,
        "shop": shop,
    })
}

#[test]
fn covers_all_interest_brackets_and_urgent_penalty_suppression() {
    // Stage 3 wanted=6; level=8 ensures xp score == 0 across all gold brackets.
    for (gold, expected_loss) in [
        (3, 0),
        (9, 0),
        (10, 1),
        (19, 0),
        (20, 1),
        (29, 0),
        (30, 1),
        (39, 0),
        (40, 1),
        (49, 0),
        (50, 1),
        (55, 0),
        (80, 0),
    ] {
        let normal = evaluate(base_state(
            json!(gold),
            json!(8),
            80,
            3,
            json!([{"id": "Sett", "cost": 3, "priority": 2}, null, null, null, null]),
        ))
        .unwrap();
        assert_eq!(
            normal.candidates[0]["interestLoss"], expected_loss,
            "gold={gold}"
        );

        let urgent = evaluate(base_state(
            json!(gold),
            json!(8),
            30,
            3,
            json!([{"id": "Sett", "cost": 3, "priority": 2}, null, null, null, null]),
        ))
        .unwrap();
        assert!(urgent.factors.as_ref().unwrap().hp_urgent);
        assert!(
            urgent.candidates[0]["score"].as_f64().unwrap()
                >= normal.candidates[0]["score"].as_f64().unwrap()
        );
    }

    // hp=30 is urgent, while hp=31 is non-urgent and pays interest penalty.
    let hp30 = evaluate(base_state(
        json!(10),
        json!(8),
        30,
        3,
        json!([{"id": "Sett", "cost": 3, "priority": 2}, null, null, null, null]),
    ))
    .unwrap();
    let hp31 = evaluate(base_state(
        json!(10),
        json!(8),
        31,
        3,
        json!([{"id": "Sett", "cost": 3, "priority": 2}, null, null, null, null]),
    ))
    .unwrap();
    assert!(hp30.factors.unwrap().hp_urgent);
    assert!(!hp31.factors.unwrap().hp_urgent);
    assert!(
        hp30.candidates[0]["score"].as_f64().unwrap()
            > hp31.candidates[0]["score"].as_f64().unwrap()
    );
}

#[test]
fn separates_zero_gold_from_unknown_gold_fail_closed() {
    // Explicit gold=0 keeps factors.gold == Some(0) and blocks paid slots cleanly.
    let zero_paid = evaluate(base_state(
        json!(0),
        json!(6),
        80,
        3,
        json!([{"id": "Elise", "cost": 1, "priority": 5}, null, null, null, null]),
    ))
    .unwrap();
    assert!(matches!(zero_paid.decision, Decision::Hold));
    assert_eq!(zero_paid.factors.unwrap().gold, Some(0));
    assert_eq!(zero_paid.candidates[0]["score"], 0);

    // hudGoldUnknown=true with gold=0 MUST NOT expose Some(0) or allow a zero-price buy.
    let mut masked_zero = base_state(
        json!(0),
        json!(6),
        80,
        3,
        json!([{"id": "Elise", "cost": 1, "priority": 5, "price": 0}, null, null, null, null]),
    );
    masked_zero["hudGoldUnknown"] = json!(true);
    let masked = evaluate(masked_zero).unwrap();
    assert!(matches!(masked.decision, Decision::Hold));
    assert_eq!(masked.factors.unwrap().gold, None);

    // hudLevelUnknown=true keeps factors.level == None and omits hit odds.
    let mut unknown_lvl = base_state(
        json!(20),
        json!(7),
        80,
        3,
        json!([{"id": "Elise", "cost": 1, "priority": 5}, null, null, null, null]),
    );
    unknown_lvl["hudLevelUnknown"] = json!(true);
    let lvl_res = evaluate(unknown_lvl).unwrap();
    assert_eq!(lvl_res.factors.unwrap().level, None);
    assert!(lvl_res.candidates[0]["hit"].is_null());
}

#[test]
fn validates_level_one_to_ten_xp_boundaries() {
    // Stage 2 wanted=4: level 1 with 50g has strong XP gap -> Unsupported::Xp.
    let lvl1_trace = evaluate_with_trace(base_state(
        json!(50),
        json!(1),
        80,
        2,
        json!([null, null, null, null, null]),
    ))
    .unwrap();
    assert!(matches!(
        lvl1_trace.decision,
        Decision::Unsupported {
            reason: Unsupported::Xp
        }
    ));
    let xp_cand = lvl1_trace
        .candidates
        .iter()
        .find(|cand| cand["action"] == "xp")
        .unwrap();
    assert_eq!(xp_cand["wanted"], 4);
    assert_eq!(xp_cand["score"], 3.3);

    // Stage 7 wanted=9: level 10 already satisfies wanted level -> XP score 0 / Hold.
    let lvl10_trace = evaluate_with_trace(base_state(
        json!(50),
        json!(10),
        80,
        7,
        json!([null, null, null, null, null]),
    ))
    .unwrap();
    assert!(matches!(lvl10_trace.decision, Decision::Hold));
    let xp_lvl10 = lvl10_trace
        .candidates
        .iter()
        .find(|cand| cand["action"] == "xp")
        .unwrap();
    assert_eq!(xp_lvl10["score"], 0.0);
}

#[test]
fn enforces_pool_depletion_zero_copies_and_upgrade_completion() {
    // poolCopies=0 yields copiesLeft=0 and hit=0.0.
    let depleted = evaluate(base_state(
        json!(30),
        json!(8),
        80,
        4,
        json!([{
            "id": "Zeri",
            "cost": 5,
            "priority": 3,
            "poolCopies": 0
        }, null, null, null, null]),
    ))
    .unwrap();
    assert_eq!(depleted.candidates[0]["copiesLeft"], 0.0);
    assert_eq!(depleted.candidates[0]["hit"], 0.0);

    // takenByOthers >= pool also clamps copiesLeft cleanly at 0.
    let over_taken = evaluate(base_state(
        json!(30),
        json!(8),
        80,
        4,
        json!([{
            "id": "Zeri",
            "cost": 5,
            "priority": 3,
            "takenByOthers": 15
        }, null, null, null, null]),
    ))
    .unwrap();
    assert_eq!(over_taken.candidates[0]["copiesLeft"], 0.0);
    assert_eq!(over_taken.candidates[0]["hit"], 0.0);

    // Full 9-slot bench blocks non-completing copies but allows the 3rd copy (owned == 2).
    let full_bench = json!([
        {"id": "Gnar"}, {"id": "Gnar"}, {"id": "Olaf"},
        {"id": "Olaf"}, {"id": "Kenn"}, {"id": "Kenn"},
        {"id": "Taric"}, {"id": "Taric"}, {"id": "Lillia"}
    ]);
    let mut blocked_state = base_state(
        json!(20),
        json!(7),
        80,
        3,
        json!([{"id": "Gnar", "cost": 1, "priority": 3}, null, null, null, null]),
    );
    blocked_state["bench"] = full_bench.clone();
    let complete = evaluate(blocked_state).unwrap();
    assert!(matches!(complete.decision, Decision::Buy { slot: 0, .. }));

    // Non-completing unit on full 9-slot bench is blocked (`score > 0`, note mentions `bench đầy`).
    let mut non_upgrade = base_state(
        json!(20),
        json!(7),
        80,
        3,
        json!([{"id": "Elise", "cost": 1, "priority": 3}, null, null, null, null]),
    );
    non_upgrade["bench"] = full_bench;
    let elise_res = evaluate(non_upgrade).unwrap();
    assert!(!matches!(elise_res.decision, Decision::Buy { .. }));
    assert!(elise_res.candidates[0]["note"]
        .as_str()
        .unwrap()
        .contains("bench đầy"));

    // 3-star owned (9 copies on board) blocks buying extra copies.
    let mut three_star = base_state(
        json!(20),
        json!(7),
        80,
        3,
        json!([{"id": "Sett", "cost": 1, "priority": 5}, null, null, null, null]),
    );
    three_star["board"] = json!([{"id": "Sett", "star": 3}]);
    let capped = evaluate(three_star).unwrap();
    assert!(matches!(capped.decision, Decision::Hold));
    assert_eq!(capped.candidates[0]["score"], 0);
}

#[test]
fn breaks_three_way_ties_deterministically_and_filters_unaffordable_slots() {
    // Slots 1, 2, 3 are exact clones while slots 0 and 4 are empty -> earliest tied slot (1) wins.
    let tied = base_state(
        json!(25),
        json!(8),
        80,
        3,
        json!([
            null,
            {"id": "Syndra", "cost": 2, "priority": 4},
            {"id": "Syndra", "cost": 2, "priority": 4},
            {"id": "Syndra", "cost": 2, "priority": 4},
            null
        ]),
    );
    for _ in 0..5 {
        let rep = evaluate(tied.clone()).unwrap();
        assert!(matches!(rep.decision, Decision::Buy { slot: 1, .. }));
        assert_eq!(rep.candidates[1]["score"], rep.candidates[2]["score"]);
        assert_eq!(rep.candidates[2]["score"], rep.candidates[3]["score"]);
    }

    // Higher-priority unaffordable slots (4g, 5g) must score 0 when gold == 3, leaving slot 2 eligible.
    let unaffordable = evaluate(base_state(
        json!(3),
        json!(8),
        80,
        3,
        json!([
            {"id": "Zeri", "cost": 5, "priority": 100},
            {"id": "Ahri", "cost": 4, "priority": 50},
            {"id": "Syndra", "cost": 3, "priority": 2},
            null,
            null
        ]),
    ))
    .unwrap();
    assert!(matches!(unaffordable.decision, Decision::Buy { slot: 2, .. }));
    assert_eq!(unaffordable.candidates[0]["score"], 0);
    assert_eq!(unaffordable.candidates[1]["score"], 0);
}
