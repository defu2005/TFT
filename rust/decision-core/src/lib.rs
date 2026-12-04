//! Offline buy/hold slice of the pinned Node decision engine.

mod odds;
mod state;

use odds::{hit_chance, interest_gold, POOL_COPIES};
use serde::{de::Error, Serialize};
use serde_json::{json, Value};
use state::{Price, ShopUnit, State};

// Default economy thresholds from src/data/rules.js and src/engine/decide.js.
const LEVEL_BY_STAGE: [i32; 8] = [0, 2, 4, 6, 8, 8, 9, 9];
const XP_GOLD: i32 = 50;
const REROLL_COST: i32 = 2;

#[derive(Debug, Serialize)]
#[serde(tag = "action", rename_all = "snake_case")]
pub enum Decision {
    Buy {
        slot: usize,
        score: f64,
        hit: Option<f64>,
    },
    Hold,
    Unsupported {
        reason: Unsupported,
    },
}

#[derive(Debug, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Unsupported {
    Xp,
    Roll,
    Sell,
    Profile,
    Rules,
    Item,
    Set19Extension,
}

#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Factors {
    pub gold: Option<i32>,
    pub level: Option<i32>,
    pub hp_urgent: bool,
    pub stage: i32,
    pub shop_known: bool,
    pub target_set: bool,
}

#[derive(Debug, Serialize)]
pub struct Evaluation {
    pub decision: Decision,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub factors: Option<Factors>,
    pub candidates: Vec<Value>,
}

/// Accepts the default-profile MCP input shape. Unknown metadata is ignored.
/// Recognized out-of-scope configuration and winning actions return `Unsupported`.
pub fn evaluate(input: Value) -> serde_json::Result<Evaluation> {
    let Some(object) = input.as_object() else {
        return Err(serde_json::Error::custom("expected a state object"));
    };
    let has = |key| object.get(key).is_some_and(|value| !value.is_null());
    let extension = if has("profile") {
        Some(Unsupported::Profile)
    } else if has("rules") {
        Some(Unsupported::Rules)
    } else if ["item", "items", "itemDecision"].into_iter().any(has) {
        Some(Unsupported::Item)
    } else if [
        "xpGoldRequired",
        "position",
        "suggestion",
        "invalidate",
        "suggestionRefresh",
    ]
    .into_iter()
    .any(|key| object.contains_key(key))
        || object
            .get("set")
            .is_some_and(|set| set.as_f64() == Some(19.0) || set == "19" || set == "TFTSet19")
    {
        Some(Unsupported::Set19Extension)
    } else {
        None
    };
    if let Some(reason) = extension {
        return Ok(Evaluation {
            decision: Decision::Unsupported { reason },
            factors: None,
            candidates: Vec::new(),
        });
    }
    // Serde structs also accept positional arrays. MCP requires objects.
    let is_object_or_null = |value: &Value| value.is_object() || value.is_null();
    for field in ["shop", "board", "bench"] {
        if let Some(slots) = object.get(field).and_then(Value::as_array) {
            if !slots.iter().all(is_object_or_null) {
                return Err(serde_json::Error::custom(format!(
                    "{field} entries must be objects or null"
                )));
            }
        }
    }
    if object
        .get("target")
        .is_some_and(|target| !is_object_or_null(target))
    {
        return Err(serde_json::Error::custom(
            "target must be an object or null",
        ));
    }
    Ok(evaluate_state(&serde_json::from_value(input)?))
}

#[derive(Clone, Copy)]
struct Buy {
    slot: usize,
    score: f64,
    hit: Option<f64>,
    price: i32,
    blocked: bool,
}

impl Buy {
    fn decision(self) -> Decision {
        Decision::Buy {
            slot: self.slot,
            score: round_score(self.score),
            hit: self.hit,
        }
    }
}

fn evaluate_state(state: &State) -> Evaluation {
    let gold = state.known_gold();
    let level = state.known_level();
    let urgent = state.urgent();
    let stage = state.stage.0 as i32;
    let reserve = if urgent { 0 } else { 10 };
    let free = state.free_rolls.0 as i32;
    let roll_needs = if free > 0 { 0 } else { REROLL_COST + reserve };
    let bench_full = state
        .bench
        .as_ref()
        .is_some_and(|bench| !bench.is_empty() && bench.iter().all(Option::is_some));
    let mut target_in_shop = false;
    let mut best: Option<Buy> = None;
    let mut before_roll: Option<Buy> = None;
    let mut blocked: Option<Buy> = None;
    let mut candidates = Vec::new();

    if let Some(shop) = &state.shop {
        for (slot, unit) in shop.iter().enumerate() {
            let Some(unit) = unit else {
                let unknown = state.shop_unknown_slots.as_ref().is_some_and(|slots| {
                    slots
                        .iter()
                        .any(|unknown_slot| unknown_slot.0 as usize == slot)
                });
                candidates.push(if unknown {
                    json!({"action": "buy", "slot": slot, "score": 0, "unknown": true, "note": "chưa đọc được ô này"})
                } else {
                    json!({"action": "buy", "slot": slot, "score": 0, "note": "ô trống"})
                });
                continue;
            };

            let matches_target = state
                .target
                .as_ref()
                .is_some_and(|target| target.id.as_deref() == Some(unit.id.as_str()));
            target_in_shop |= matches_target;
            let (candidate, buy) = score_buy(state, slot, unit, matches_target, bench_full);
            candidates.push(candidate);
            if let Some(buy) = buy.filter(|buy| buy.score > 0.0) {
                if buy.blocked {
                    if blocked.is_none_or(|previous| buy.score > previous.score) {
                        blocked = Some(buy);
                    }
                    continue;
                }
                // A strict comparison keeps the earlier slot on equal raw scores.
                if best.is_none_or(|previous| buy.score > previous.score) {
                    best = Some(buy);
                }
                if gold.is_some_and(|gold| gold - buy.price >= roll_needs)
                    && before_roll.is_none_or(|previous| buy.score > previous.score)
                {
                    before_roll = Some(buy);
                }
            }
        }
    }

    // These scores only arbitrate whether the engine can return buy/hold.
    // The slice never emits an XP, roll, or sell recommendation.
    let wanted = LEVEL_BY_STAGE.get(stage as usize).copied().unwrap_or(9);
    let xp = match (gold, level) {
        (Some(gold), Some(level)) if gold >= XP_GOLD && level < wanted => {
            f64::from(wanted - level) * if urgent { 0.6 } else { 1.1 }
        }
        _ => 0.0,
    };
    let roll = match (gold, level, &state.target) {
        (Some(gold), Some(level), Some(target)) if gold >= roll_needs && !target_in_shop => {
            let hit = hit_chance(
                level,
                target.cost.0 as usize,
                target.copies_left.0 as f64,
                target.champs_at_cost.map(|n| n.0),
            );
            let penalty = if !urgent && free == 0 { 0.5 } else { 0.0 };
            let score = hit * target.priority.0 * if urgent { 2.0 } else { 0.8 } - penalty;
            if score > 0.45 {
                score
            } else {
                0.0
            }
        }
        _ => 0.0,
    };

    // The sell score is the best blocked buy score. The only sell value
    // needed here is the largest eligible one, for the roll budget check.
    let sell = blocked.and_then(|buy| best_sell_value(state).map(|value| (buy, value)));
    let sell_wins = best.is_none()
        && sell.is_some_and(|(blocked, _)| blocked.score >= xp && blocked.score >= roll);
    let decision = if sell_wins {
        Decision::Unsupported {
            reason: Unsupported::Sell,
        }
    } else if let Some(buy) = best.filter(|buy| buy.score >= xp && buy.score >= roll) {
        buy.decision()
    } else if xp > 0.5 && xp >= roll {
        Decision::Unsupported {
            reason: Unsupported::Xp,
        }
    } else if roll > 0.0 {
        if let Some(buy) = before_roll {
            buy.decision()
        } else if sell.is_some_and(|(blocked, value)| {
            f64::from(gold.unwrap_or_default()) + value - f64::from(blocked.price)
                >= f64::from(roll_needs)
        }) {
            Decision::Unsupported {
                reason: Unsupported::Sell,
            }
        } else {
            Decision::Unsupported {
                reason: Unsupported::Roll,
            }
        }
    } else {
        Decision::Hold
    };

    Evaluation {
        decision,
        factors: Some(Factors {
            gold,
            level,
            hp_urgent: urgent,
            stage,
            shop_known: state.shop.is_some()
                && state.shop_unknown_slots.as_ref().is_none_or(Vec::is_empty),
            target_set: state.target.is_some(),
        }),
        candidates,
    }
}

fn best_sell_value(state: &State) -> Option<f64> {
    state
        .bench
        .iter()
        .flatten()
        .flatten()
        .filter(|unit| {
            unit.priority.is_none_or(|priority| priority.0 == 0.0)
                && !state
                    .target
                    .as_ref()
                    .is_some_and(|target| target.id.as_deref() == Some(unit.id.as_str()))
                && !state
                    .shop
                    .iter()
                    .flatten()
                    .flatten()
                    .any(|shop_unit| shop_unit.id == unit.id && shop_unit.priority.0 > 0.0)
        })
        .filter_map(|unit| unit.sell_value.map(|value| value.0))
        .reduce(f64::max)
}

fn score_buy(
    state: &State,
    slot: usize,
    unit: &ShopUnit,
    matches_target: bool,
    bench_full: bool,
) -> (Value, Option<Buy>) {
    let tier = unit.cost.0 as usize;
    let target = state.target.as_ref().filter(|_| matches_target);
    let priority = target.map_or(unit.priority.0, |target| {
        unit.priority.0.max(target.priority.0)
    });
    let mut candidate =
        json!({"action": "buy", "slot": slot, "unit": unit.id, "cost": tier, "score": 0});
    if priority <= 0.0 {
        candidate["note"] = json!("không nằm trong line (priority 0)");
        return (candidate, None);
    }

    let price = match unit.price {
        Price::Tier => tier as i32,
        Price::Displayed(price) => price,
        Price::Unreadable => {
            candidate["price"] = Value::Null;
            candidate["note"] = json!("chưa đọc được giá mua");
            return (candidate, None);
        }
    };
    let Some(gold) = state.known_gold() else {
        candidate["price"] = json!(price);
        candidate["note"] = json!("chưa đọc được vàng");
        return (candidate, None);
    };
    if gold < price {
        candidate["price"] = json!(price);
        candidate["note"] = json!(format!("thiếu vàng (cần {price}, có {gold})"));
        return (candidate, None);
    }

    let reported = (unit.copies_owned.0 as i32).max(0) as usize;
    let owned = reported.max(state.copies_on_board_and_bench(&unit.id));
    if owned >= 9 {
        candidate["note"] = json!("đã đủ 9 bản (3 sao)");
        return (candidate, None);
    }
    let taken = unit.taken_by_others.map_or(0, |taken| taken.0 as i32);
    let target_copies = target.map_or(0, |target| target.copies_left.0);
    let copies_source = if target_copies > 0 {
        "target"
    } else if unit.pool_copies.is_some() {
        "poolCopies"
    } else if unit.taken_by_others.is_some() {
        "pool - copiesOwned - takenByOthers"
    } else {
        "pool - copiesOwned (ước lượng)"
    };
    let pool = unit.pool_copies.map_or(POOL_COPIES[tier], |pool| pool.0);
    let copies_left = if target_copies > 0 {
        target_copies as f64
    } else {
        (pool as f64 - owned as f64 - f64::from(taken)).max(0.0)
    };
    let hit = state
        .known_level()
        .map(|level| hit_chance(level, tier, copies_left, unit.champs_at_cost.map(|n| n.0)));
    let interest_loss = interest_gold(gold) - interest_gold(gold - price);
    let mut score = priority * (1 + owned) as f64 * (0.4 + hit.unwrap_or(0.0));
    if !state.urgent() {
        score -= f64::from(interest_loss) * 0.35;
    }
    let completes_upgrade = owned % 3 == 2;
    if completes_upgrade {
        score += 1.5;
    }
    let blocked = bench_full && !completes_upgrade;
    candidate["price"] = json!(price);
    candidate["score"] = json!(round_score(score));
    candidate["hit"] = json!(hit);
    candidate["copiesLeft"] = json!(copies_left);
    candidate["copiesSource"] = json!(copies_source);
    candidate["interestLoss"] = json!(interest_loss);
    candidate["priority"] = json!(priority);
    candidate["copiesOwned"] = json!(owned);
    candidate["takenByOthers"] = json!(taken);
    candidate["note"] = json!(if blocked {
        "bench đầy, lượt mua không hoàn thành sao"
    } else {
        ""
    });
    (
        candidate,
        Some(Buy {
            slot,
            score,
            hit,
            price,
            blocked,
        }),
    )
}

fn round_score(score: f64) -> f64 {
    let scaled = score * 1000.0;
    if !scaled.is_finite() {
        return scaled;
    }
    // JavaScript Math.round resolves a half toward positive infinity.
    let floor = scaled.floor();
    (if scaled - floor >= 0.5 {
        floor + 1.0
    } else {
        floor
    }) / 1000.0
}
