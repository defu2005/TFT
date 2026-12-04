//! Full Node MCP contract for a future adapter. The Rust probe is checked only
//! for its current, explicit unsupported behavior.

use std::{env, fs};

use serde::Deserialize;
use serde_json::{json, Map, Value};

use super::{by_id, drive, init_line, node_command, probe_command, repo_root, Outcome};

const TOOL: &str = "tft_evaluate_state";
const LIST_ID: &str = "evaluate-descriptor";
const ORACLE_PROFILE: &str = "rust/mcp-transport/tests/evaluate_oracle/profile.json";

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Fixture {
    node_pin: String,
    comparator_pin: String,
    groups: Vec<Group>,
}

#[derive(Deserialize)]
struct Group {
    id: String,
    rules: Option<String>,
    #[serde(default)]
    profile: bool,
    patch: Option<String>,
    cases: Vec<Case>,
}

#[derive(Deserialize)]
struct Case {
    id: String,
    arguments: Value,
}

fn fixture() -> Fixture {
    serde_json::from_str(include_str!("cases.json")).expect("evaluate oracle inputs")
}

fn payload(group: &Group) -> Vec<u8> {
    let mut payload = init_line("2025-11-25", json!("evaluate-init"));
    payload.extend_from_slice(b"{\"jsonrpc\":\"2.0\",\"method\":\"notifications/initialized\"}\n");
    for frame in std::iter::once(json!({"jsonrpc":"2.0","id":LIST_ID,"method":"tools/list"})).chain(
        group.cases.iter().map(|case| {
            json!({"jsonrpc":"2.0","id":case.id,"method":"tools/call",
                   "params":{"name":TOOL,"arguments":case.arguments}})
        }),
    ) {
        payload.extend_from_slice(format!("{frame}\n").as_bytes());
    }
    payload
}

fn descriptor(outcome: &Outcome, group: &Group) -> Value {
    assert_eq!(outcome.code, Some(0), "{}: {}", group.id, outcome.stderr);
    assert_eq!(
        outcome.messages.len(),
        group.cases.len() + 2,
        "{}: {}",
        group.id,
        outcome.raw_stdout
    );
    by_id(&outcome.messages, json!(LIST_ID))["result"]["tools"]
        .as_array()
        .expect("tools/list result")
        .iter()
        .find(|tool| tool["name"] == TOOL)
        .expect("evaluate descriptor")
        .clone()
}

#[test]
fn evaluate_node_stdio_matches_full_descriptor_and_wire_fixture() {
    let fixture = fixture();
    let mut groups = Vec::new();
    let mut descriptors = Map::new();
    for group in &fixture.groups {
        let (mut node, dir) = node_command(None);
        node.env("TFT_INTERVAL_MS", "60000");
        if let Some(rules) = &group.rules {
            node.env("TFT_RULES", rules);
        }
        if group.profile {
            node.env("TFT_PROFILE_FILE", repo_root().join(ORACLE_PROFILE));
        }
        if let Some(patch) = &group.patch {
            node.env("TFT_PATCH", patch);
        }

        let oracle = drive(node, &payload(group));
        fs::remove_dir_all(dir).expect("remove synthetic logs");
        let listed = descriptor(&oracle, group);
        let schema_config = if group.profile { "profile" } else { "default" };
        if let Some(previous) = descriptors.insert(schema_config.into(), listed.clone()) {
            assert_eq!(listed, previous, "descriptor in group {}", group.id);
        }
        let responses: Vec<_> = group
            .cases
            .iter()
            .map(|case| by_id(&oracle.messages, json!(case.id)))
            .collect();
        groups.push(json!({"id":group.id,"responses":responses}));
    }
    let actual = json!({
        "nodePin":fixture.node_pin,
        "comparatorPin":fixture.comparator_pin,
        "descriptors":descriptors,
        "groups":groups,
    });
    // Optional capture for reviewing oracle changes, always followed by verification.
    if let Some(path) = env::var_os("TFT_EVALUATE_ORACLE_CAPTURE") {
        fs::write(
            path,
            format!("{}\n", serde_json::to_string_pretty(&actual).unwrap()),
        )
        .expect("write evaluated Node frames");
    }
    let expected: Value = serde_json::from_str(include_str!("expected.json")).unwrap();
    assert_eq!(actual["nodePin"], expected["nodePin"]);
    assert_eq!(actual["comparatorPin"], expected["comparatorPin"]);
    assert_eq!(actual["descriptors"], expected["descriptors"]);
    let actual = actual["groups"].as_array().unwrap();
    let expected = expected["groups"].as_array().expect("recorded groups");
    assert_eq!(actual.len(), expected.len());
    for (actual, expected) in actual.iter().zip(expected) {
        assert_eq!(actual["id"], expected["id"]);
        assert_eq!(
            actual["descriptor"], expected["descriptor"],
            "group {}",
            actual["id"]
        );
        let actual = actual["responses"].as_array().unwrap();
        let expected = expected["responses"].as_array().unwrap();
        assert_eq!(actual.len(), expected.len());
        for (actual, expected) in actual.iter().zip(expected) {
            // Ignore transport object key order. This compares content[0].text byte for byte.
            assert_eq!(actual, expected, "case {}", actual["id"]);
        }
    }
}

#[test]
fn evaluate_probe_advertises_and_returns_unsupported() {
    for group in fixture().groups {
        let outcome = drive(probe_command(), &payload(&group));
        assert_eq!(
            descriptor(&outcome, &group)["_meta"]["defu2005.github.io/supported"],
            false
        );
        for case in group.cases {
            let expected = json!({
                "jsonrpc":"2.0",
                "id":case.id,
                "result":{
                    "isError":true,
                    "content":[{"type":"text","text":"Unsupported tool: tft_evaluate_state"}]
                }
            });
            assert_eq!(by_id(&outcome.messages, json!(case.id)), &expected);
        }
    }
}
