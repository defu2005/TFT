//! Resolve the local base and numeric patch overlays from src/data/profileFile.js.

use std::collections::BTreeMap;

use serde::Serialize;
use serde_json::{json, Map, Value};

use super::Tables;
use crate::message::JS_MAX_SAFE_INTEGER;

const FIELDS: [&str; 3] = ["shopOdds", "poolCopies", "champsPerCost"];
type IndexedTable = BTreeMap<usize, Value>;

#[derive(Serialize)]
pub(super) struct ProfileInfo {
    pub set: String,
    pub requested: Option<String>,
    pub applied: Option<String>,
}

pub(super) struct Profile {
    pub info: ProfileInfo,
    pub tables: Tables,
}

impl Profile {
    pub fn resolve(file: &Value, requested: Option<&str>) -> Result<Self, String> {
        let set = file["set"].as_str().ok_or("file profile cần trường set")?;
        let root = object(file, &["set", "base", "patches", "unmodelled"], "file")?;
        check_notes(root.get("unmodelled"), "file")?;
        let empty = Map::new();
        let base = match root.get("base") {
            None | Some(Value::Null) => &empty,
            Some(base) => object(
                base,
                &["maxCost", "shopOdds", "poolCopies", "champsPerCost"],
                "base",
            )?,
        };
        let mut max_cost = match base.get("maxCost") {
            None | Some(Value::Null) => super::DEFAULT_MAX_COST,
            Some(value) => cost_limit(value)?,
        };
        let defaults = Tables::default();
        let mut shop = base_table(base, FIELDS[0], defaults.shop_odds, max_cost)?;
        let mut pool = base_table(base, FIELDS[1], defaults.pool_copies, max_cost)?;
        let mut champs = base_table(base, FIELDS[2], defaults.champs_per_cost, max_cost)?;

        let mut patches = match root.get("patches") {
            None | Some(Value::Null) => Vec::new(),
            Some(patches) => patches
                .as_array()
                .ok_or("file: patches cần một mảng")?
                .iter()
                .map(Patch::parse)
                .collect::<Result<Vec<_>, _>>()?,
        };
        patches.sort_by(|a, b| a.version.cmp(&b.version));
        for pair in patches.windows(2) {
            if pair[0].version == pair[1].version {
                return Err(format!("trùng phiên bản: {}", pair[1].label));
            }
        }

        let cutoff = requested.map(Version::parse).transpose()?;
        let mut applied = None;
        for patch in patches {
            if cutoff
                .as_ref()
                .is_some_and(|version| patch.version > *version)
            {
                break;
            }
            if let Some(value) = patch.data.get("maxCost") {
                max_cost = cost_limit(value)?;
            }
            for (table, field, limit) in [
                (&mut shop, FIELDS[0], 99),
                (&mut pool, FIELDS[1], max_cost),
                (&mut champs, FIELDS[2], max_cost),
            ] {
                apply_overlay(
                    table,
                    patch.data.get(field),
                    limit,
                    &format!("bản vá {} {field}", patch.label),
                )?;
            }
            check_notes(patch.data.get("unmodelled"), patch.label)?;
            applied = Some(patch.label.to_owned());
        }

        let tables = Tables {
            max_cost,
            shop_odds: validate_shop(shop, max_cost)?,
            pool_copies: validate_cost_table(pool, max_cost, FIELDS[1])?,
            champs_per_cost: validate_cost_table(champs, max_cost, FIELDS[2])?,
        };
        Ok(Self {
            info: ProfileInfo {
                set: set.to_owned(),
                requested: requested.map(str::to_owned),
                applied,
            },
            tables,
        })
    }
}

// Trailing zero components are equivalent in the oracle's numeric comparison.
#[derive(Eq, Ord, PartialEq, PartialOrd)]
struct Version(Vec<u64>);

impl Version {
    fn parse(label: &str) -> Result<Self, String> {
        let mut parts = Vec::new();
        for part in label.split('.') {
            let value = part
                .bytes()
                .all(|byte| byte.is_ascii_digit())
                .then(|| part.parse::<u64>().ok())
                .flatten()
                .filter(|value| *value <= JS_MAX_SAFE_INTEGER as u64)
                .ok_or_else(|| format!("phiên bản không hợp lệ: {label}"))?;
            parts.push(value);
        }
        while parts.last() == Some(&0) {
            parts.pop();
        }
        Ok(Self(parts))
    }
}

struct Patch<'a> {
    label: &'a str,
    version: Version,
    data: &'a Map<String, Value>,
}

impl<'a> Patch<'a> {
    fn parse(value: &'a Value) -> Result<Self, String> {
        let label = value["version"]
            .as_str()
            .ok_or("mỗi bản vá cần trường version")?;
        let data = object(
            value,
            &[
                "version",
                "notes",
                "maxCost",
                "shopOdds",
                "poolCopies",
                "champsPerCost",
                "unmodelled",
            ],
            &format!("bản vá {label}"),
        )?;
        Ok(Self {
            label,
            version: Version::parse(label)?,
            data,
        })
    }
}

fn object<'a>(
    value: &'a Value,
    allowed: &[&str],
    context: &str,
) -> Result<&'a Map<String, Value>, String> {
    let fields = value
        .as_object()
        .ok_or_else(|| format!("{context}: cần object JSON"))?;
    if let Some(key) = fields.keys().find(|key| !allowed.contains(&key.as_str())) {
        return Err(format!("{context}: trường không rõ \"{key}\""));
    }
    Ok(fields)
}

fn check_notes(value: Option<&Value>, context: &str) -> Result<(), String> {
    if value.is_some_and(|value| !value.is_null() && !value.is_array()) {
        return Err(format!("{context}: unmodelled cần một mảng"));
    }
    Ok(())
}

fn cost_limit(value: &Value) -> Result<usize, String> {
    value
        .as_f64()
        .filter(|value| {
            value.fract() == 0.0
                && *value >= 1.0
                && *value <= JS_MAX_SAFE_INTEGER as f64
                && *value < usize::MAX as f64
        })
        .map(|value| value as usize)
        .ok_or_else(|| "maxCost phải là số nguyên dương".into())
}

fn base_table(
    base: &Map<String, Value>,
    field: &str,
    default: Vec<Value>,
    max_cost: usize,
) -> Result<IndexedTable, String> {
    let rows = match base.get(field) {
        Some(table) => table
            .as_array()
            .ok_or_else(|| format!("base {field}: cần một mảng"))?
            .clone(),
        None if max_cost == super::DEFAULT_MAX_COST => default,
        None => return Err(format!("maxCost {max_cost} cần {field} trong base")),
    };
    Ok(rows.into_iter().enumerate().collect())
}

fn apply_overlay(
    table: &mut IndexedTable,
    patch: Option<&Value>,
    max: usize,
    context: &str,
) -> Result<(), String> {
    let Some(patch) = patch.filter(|value| !value.is_null()) else {
        return Ok(());
    };
    let patch = patch
        .as_object()
        .ok_or_else(|| format!("{context}: cần object JSON"))?;
    let mut entries = BTreeMap::new();
    for (key, value) in patch {
        let index = key
            .bytes()
            .all(|byte| byte.is_ascii_digit())
            .then(|| key.parse::<usize>().ok())
            .flatten()
            .filter(|index| (1..=max).contains(index))
            .ok_or_else(|| {
                format!("{context}: khóa \"{key}\" không hợp lệ (cần số từ 1 đến {max})")
            })?;
        if entries.insert(index, value.clone()).is_some() {
            return Err(format!("{context}: khóa trùng chỉ số {index}"));
        }
    }
    table.extend(entries);
    Ok(())
}

fn validate_shop(table: IndexedTable, max_cost: usize) -> Result<Vec<Value>, String> {
    let mut rows = Vec::with_capacity(table.len());
    for (level, row) in table {
        if level == 0 {
            rows.push(row);
            continue;
        }
        let odds = row
            .as_array()
            .filter(|odds| level == rows.len() && odds.len() == max_cost)
            .ok_or_else(|| {
                format!(
                    "shopOdds level {} cần một hàng {max_cost} phần tử",
                    rows.len().max(1)
                )
            })?;
        let mut sum = 0.0;
        for value in odds {
            let odds = value
                .as_f64()
                .filter(|value| (0.0..=1.0).contains(value))
                .ok_or_else(|| format!("shopOdds level {level} có giá trị ngoài [0, 1]"))?;
            sum += odds;
        }
        if (sum - 1.0).abs() > 1e-6 {
            return Err(format!("shopOdds level {level} có tổng {sum}, cần 1"));
        }
        rows.push(row);
    }
    Ok(rows)
}

fn validate_cost_table(
    table: IndexedTable,
    max_cost: usize,
    field: &str,
) -> Result<Vec<Value>, String> {
    let length = max_cost + 1;
    if table.len() != length || table.last_key_value().map(|(key, _)| *key) != Some(max_cost) {
        return Err(format!("{field} cần {length} phần tử"));
    }
    table
        .into_iter()
        .map(|(index, value)| {
            let value = value
                .as_f64()
                .filter(|value| value.is_finite() && *value >= 0.0)
                .ok_or_else(|| format!("{field}[{index}] phải là số không âm"))?;
            // Node stores every number as f64.
            Ok(json!(value))
        })
        .collect()
}
