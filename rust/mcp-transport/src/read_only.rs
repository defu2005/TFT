use serde_json::{json, Map, Value};

use crate::message::JS_MAX_SAFE_INTEGER;

// src/data/rules.js (013450a6), profile mặc định. Các hàng ứng với level 1..=11.
pub(crate) const SHOP_ODDS: [[f64; 5]; 11] = [
    [1.00, 0.00, 0.00, 0.00, 0.00],
    [1.00, 0.00, 0.00, 0.00, 0.00],
    [0.75, 0.25, 0.00, 0.00, 0.00],
    [0.55, 0.30, 0.15, 0.00, 0.00],
    [0.45, 0.33, 0.20, 0.02, 0.00],
    [0.30, 0.40, 0.25, 0.05, 0.00],
    [0.19, 0.30, 0.40, 0.10, 0.01],
    [0.17, 0.24, 0.32, 0.24, 0.03],
    [0.15, 0.18, 0.25, 0.30, 0.12],
    [0.05, 0.10, 0.20, 0.40, 0.25],
    [0.01, 0.02, 0.12, 0.50, 0.35],
];
pub(crate) const POOL_COPIES: [f64; 5] = [30.0, 25.0, 18.0, 10.0, 9.0];
pub(crate) const CHAMPS_PER_COST: [f64; 5] = [13.0, 13.0, 13.0, 12.0, 8.0];
pub(crate) const CAVEAT_ODDS: &str = "bảng tỉ lệ shop trong rules.js chưa xác minh cho Set 18";
pub(crate) const MAX_INTEREST: i64 = 5;

pub(crate) enum ReadOnlyTool {
    Interest,
    HitChance,
}

impl ReadOnlyTool {
    pub(crate) fn named(name: &str) -> Option<Self> {
        match name {
            "tft_interest" => Some(Self::Interest),
            "tft_hit_chance" => Some(Self::HitChance),
            _ => None,
        }
    }

    pub(crate) fn call(self, name: &str, arguments: &Map<String, Value>) -> Value {
        let result = match self {
            Self::Interest => interest(arguments),
            Self::HitChance => hit_chance(arguments),
        };
        match result {
            Ok(text) => tool_text(text),
            Err(issues) => invalid_arguments(name, &issues),
        }
    }
}

pub(crate) fn invalid_arguments(name: &str, issues: &[String]) -> Value {
    tool_error(format!(
        "MCP error -32602: Input validation error: Invalid arguments for tool {name}: {}",
        issues.join("\n")
    ))
}

pub(crate) fn tool_text(text: String) -> Value {
    json!({ "content": [{ "type": "text", "text": text }] })
}

pub(crate) fn tool_error(text: String) -> Value {
    json!({ "content": [{ "type": "text", "text": text }], "isError": true })
}

fn interest(args: &Map<String, Value>) -> Result<String, Vec<String>> {
    let mut issues = Vec::new();
    let gold = integer(
        args.get("gold"),
        "gold",
        0,
        JS_MAX_SAFE_INTEGER,
        &mut issues,
    );
    if !issues.is_empty() {
        return Err(issues);
    }

    // Node dùng (gold / 10) | 0: cắt phần lẻ rồi giữ 32 bit thấp có dấu.
    let stacks = i64::from((gold / 10) as i32);
    let interest = stacks.min(MAX_INTEREST);
    let next = (interest < MAX_INTEREST).then(|| (interest + 1) * 10);
    Ok(format!(
        "{{\n  \"gold\": {gold},\n  \"interest\": {interest},\n  \"nextThreshold\": {}\n}}",
        json!(next)
    ))
}

fn hit_chance(args: &Map<String, Value>) -> Result<String, Vec<String>> {
    let mut issues = Vec::new();
    let level = integer(
        args.get("level"),
        "level",
        1,
        SHOP_ODDS.len() as i64,
        &mut issues,
    );
    let cost = integer(
        args.get("cost"),
        "cost",
        1,
        POOL_COPIES.len() as i64,
        &mut issues,
    );
    let copies = integer(
        args.get("copiesLeft"),
        "copiesLeft",
        0,
        JS_MAX_SAFE_INTEGER,
        &mut issues,
    );
    let champs = args.get("champsAtCost").map(|value| {
        integer(
            Some(value),
            "champsAtCost",
            1,
            JS_MAX_SAFE_INTEGER,
            &mut issues,
        ) as f64
    });
    if !issues.is_empty() {
        return Err(issues);
    }

    let tier = cost as usize - 1;
    let odds = SHOP_ODDS[level as usize - 1][tier];
    let champs = champs.unwrap_or(CHAMPS_PER_COST[tier]);
    let copies = copies as f64;
    let chance = if copies == 0.0 || odds == 0.0 {
        0.0
    } else {
        let total = copies + (champs - 1.0) * POOL_COPIES[tier];
        let miss = 1.0 - odds * (copies / total);
        // Giữ thứ tự nhân và cách làm tròn ba chữ số của Node.
        ((1.0 - miss * miss * miss * miss * miss) * 1000.0).round() / 1000.0
    };
    Ok(format!(
        "{{\n  \"hitChance\": {chance},\n  \"caveat\": {}\n}}",
        json!(CAVEAT_ODDS)
    ))
}

/// Dùng số IEEE-754 như JSON.parse. Giữ thứ tự issue của Zod để text lỗi khớp Node.
pub(crate) fn integer(
    value: Option<&Value>,
    field: &str,
    min: i64,
    max: i64,
    issues: &mut Vec<String>,
) -> i64 {
    let Some(number) = value.and_then(Value::as_f64) else {
        let kind = match value {
            None => "undefined",
            Some(Value::Null) => "null",
            Some(Value::Bool(_)) => "boolean",
            Some(Value::String(_)) => "string",
            Some(Value::Array(_)) => "array",
            Some(Value::Object(_)) => "object",
            Some(Value::Number(_)) => unreachable!("JSON number convertible to f64"),
        };
        issues.push(format!(
            "Invalid input: expected number, received {kind} at {field}"
        ));
        return 0;
    };
    if number.fract() != 0.0 {
        issues.push(format!(
            "Invalid input: expected int, received number at {field}"
        ));
        return 0;
    }

    let safe = JS_MAX_SAFE_INTEGER;
    if number < -(safe as f64) {
        issues.push(format!(
            "Too small: expected int to be >=-{safe} at {field}"
        ));
    } else if number > safe as f64 {
        issues.push(format!("Too big: expected int to be <={safe} at {field}"));
    }
    if number < min as f64 {
        issues.push(format!(
            "Too small: expected number to be >={min} at {field}"
        ));
    } else if max < safe && number > max as f64 {
        issues.push(format!("Too big: expected number to be <={max} at {field}"));
    }
    number as i64
}
