use serde_json::{json, Value};
use tft_decision_core::{evaluate, Decision, Unsupported};

fn state() -> Value {
    json!({
        "gold": 20, "level": 7, "hp": 80, "stage": 4,
        "shop": [
            {"id": "Twin", "cost": 3, "priority": 2},
            {"id": "Twin", "cost": 3, "priority": 2},
            null, null, null
        ]
    })
}

#[test]
fn buys_earlier_tied_slot_with_ordered_trace() {
    let report = evaluate(state()).unwrap();
    assert!(matches!(report.decision, Decision::Buy { slot: 0, .. }));
    assert_eq!(report.candidates.len(), 5);
    assert_eq!(report.candidates[0]["score"], report.candidates[1]["score"]);
    for (slot, candidate) in report.candidates.iter().enumerate() {
        assert_eq!(candidate["slot"], slot);
    }
}

#[test]
fn retains_null_hit_and_distinguishes_unknown_slot_and_price() {
    let mut input = state();
    input["level"] = Value::Null;
    input["shop"][1]["price"] = Value::Null;
    input["shopUnknownSlots"] = json!([2]);
    let report = evaluate(input).unwrap();
    assert!(matches!(
        report.decision,
        Decision::Buy {
            slot: 0,
            hit: None,
            ..
        }
    ));
    assert!(report.candidates[0]["hit"].is_null());
    assert!(report.candidates[1].get("price").unwrap().is_null());
    assert_eq!(report.candidates[2]["unknown"], true);
    assert!(!report.factors.unwrap().shop_known);
}

#[test]
fn displayed_price_controls_affordability_even_when_it_is_zero() {
    let mut input = state();
    input["gold"] = json!(0);
    input["shop"][0]["price"] = json!(0);
    let report = evaluate(input).unwrap();
    assert!(matches!(report.decision, Decision::Buy { slot: 0, .. }));
    assert_eq!(report.candidates[0]["price"], 0);
    assert_eq!(report.candidates[1]["price"], 3);
    assert_eq!(report.candidates[1]["score"], 0);
}

#[test]
fn holds_after_hud_rejection_and_with_unknown_gold() {
    let report =
        evaluate(json!({"gold": null, "level": null, "hp": 100, "stage": 1, "shop": null}))
            .unwrap();
    assert!(matches!(report.decision, Decision::Hold));
    assert!(report.candidates.is_empty());
    let mut input = state();
    input["hudGoldUnknown"] = json!(true);
    let report = evaluate(input).unwrap();
    assert!(matches!(report.decision, Decision::Hold));
    assert_eq!(report.factors.unwrap().gold, None);
}

#[test]
fn reports_competing_winner_without_emitting_an_action_for_it() {
    let mut input = state();
    input["gold"] = json!(50);
    input["level"] = json!(4);
    let report = evaluate(input).unwrap();
    assert!(matches!(
        report.decision,
        Decision::Unsupported {
            reason: Unsupported::Xp
        }
    ));
    assert_eq!(report.candidates.len(), 5);
}

#[test]
fn reports_out_of_scope_configuration() {
    for (field, value, reason) in [
        ("profile", json!({}), "profile"),
        ("rules", json!({}), "rules"),
        ("items", json!([]), "item"),
        ("xpGoldRequired", json!(12), "set19_extension"),
    ] {
        let mut input = state();
        input[field] = value;
        let value = serde_json::to_value(evaluate(input).unwrap()).unwrap();
        assert_eq!(
            value,
            json!({"decision": {"action": "unsupported", "reason": reason}, "candidates": []})
        );
    }
}

#[test]
fn rejects_missing_required_fields_and_invalid_mcp_values() {
    let mut missing = state();
    missing.as_object_mut().unwrap().remove("gold");
    assert!(evaluate(missing).is_err());
    for (key, value) in [
        ("shop", json!([null, null])),
        ("shop", json!([["X", 1], null, null, null, null])),
        ("board", json!([["X"]])),
        ("target", json!(["X", 1, 0, 0])),
        ("level", json!(12)),
        ("gold", json!(1.5)),
        ("gold", json!(9_007_199_254_740_992_u64)),
        ("freeRolls", Value::Null),
        ("hudGoldUnknown", Value::Null),
        (
            "target",
            json!({"id": null, "cost": 1, "copiesLeft": 0, "priority": 0}),
        ),
        (
            "shop",
            json!([{"id": "X", "cost": 1, "poolCopies": null}, null, null, null, null]),
        ),
    ] {
        let mut input = state();
        input[key] = value;
        assert!(evaluate(input).is_err(), "invalid {key} accepted");
    }
}
