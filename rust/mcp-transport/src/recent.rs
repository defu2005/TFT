//! Read the decision log tail once, before accepting MCP requests.

use std::collections::VecDeque;
use std::fs::File;
use std::io::{self, BufRead, BufReader};
use std::path::Path;

use serde::Serialize;
use serde_json::{Map, Value};

use crate::{node_json, read_only};

pub(crate) const NAME: &str = "tft_recent_decisions";
const MAX_ENTRIES: usize = 200;
const DEFAULT_LIMIT: usize = 20;

#[derive(Default)]
pub struct DecisionSnapshot {
    // Stored in response order.
    entries: Vec<Value>,
}

impl DecisionSnapshot {
    pub fn load(path: &Path) -> io::Result<Self> {
        let file = match File::open(path) {
            Ok(file) => file,
            Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(Self::default()),
            Err(error) => return Err(error),
        };

        let mut reader = BufReader::new(file);
        let mut tail = VecDeque::with_capacity(MAX_ENTRIES);
        let mut line = Vec::new();
        while reader.read_until(b'\n', &mut line)? != 0 {
            if line.last() == Some(&b'\n') {
                line.pop();
            }
            // Node uses split("\n").filter(Boolean) before taking the last 200 lines.
            // A blank LF line is skipped; a CR-only or malformed line consumes a slot.
            if !line.is_empty() {
                if tail.len() == MAX_ENTRIES {
                    tail.pop_front();
                }
                tail.push_back(std::mem::take(&mut line));
            }
        }

        let entries = tail
            .into_iter()
            .rev()
            .filter_map(|line| serde_json::from_str(&String::from_utf8_lossy(&line)).ok())
            .map(|mut entry| {
                order_integer_keys(&mut entry);
                entry
            })
            .collect();
        Ok(Self { entries })
    }

    pub(crate) fn call(&self, arguments: &Map<String, Value>) -> Value {
        let mut issues = Vec::new();
        let limit = arguments.get("limit").map_or(DEFAULT_LIMIT, |value| {
            read_only::integer(Some(value), "limit", 1, MAX_ENTRIES as i64, &mut issues) as usize
        });
        if !issues.is_empty() {
            return read_only::invalid_arguments(NAME, &issues);
        }

        #[derive(Serialize)]
        struct Response<'a> {
            entries: &'a [Value],
        }
        read_only::tool_text(node_json::pretty(&Response {
            entries: &self.entries[..limit.min(self.entries.len())],
        }))
    }
}

// JSON.stringify emits array-index keys first, in numeric order, then all
// other keys in insertion order. serde_json preserves insertion order here.
fn order_integer_keys(value: &mut Value) {
    match value {
        Value::Object(object) => {
            let mut fields: Vec<_> = std::mem::take(object).into_iter().collect();
            fields.sort_by_key(|(key, _)| {
                key.parse::<u32>()
                    .ok()
                    .filter(|index| index.to_string() == *key)
                    .unwrap_or(u32::MAX)
            });
            for (key, mut value) in fields {
                order_integer_keys(&mut value);
                object.insert(key, value);
            }
        }
        Value::Array(values) => values.iter_mut().for_each(order_integer_keys),
        _ => {}
    }
}
