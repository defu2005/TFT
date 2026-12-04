//! Contract tests for the pinned Node entry point. Rust tft_rules stays unsupported.

use std::fs;

use serde_json::{json, Value};

use super::{by_id, call_line, drive, init_line, node_command, repo_root, Outcome};

const PROFILE_FIXTURE: &str = "rust/mcp-transport/tests/rules_oracle/profile.json";
const SET17_FAULT: &str = "./rust/mcp-transport/tests/rules_oracle/set17-fault.mjs";
const DEFAULT_CAVEAT: &str = "bảng tỉ lệ shop trong rules.js chưa xác minh cho Set 18";

fn rules_request() -> Vec<u8> {
    let mut payload = init_line("2025-11-25", json!(0));
    payload.extend_from_slice(b"{\"jsonrpc\":\"2.0\",\"id\":2,\"method\":\"tools/list\"}\n");
    call_line(1, json!({"name":"tft_rules","arguments":{}}), &mut payload);
    payload
}

fn rules_result(outcome: Outcome) -> Value {
    assert_eq!(outcome.code, Some(0), "{}", outcome.stderr);
    assert_eq!(outcome.messages.len(), 3, "{}", outcome.raw_stdout);
    let catalog = &by_id(&outcome.messages, json!(2))["result"]["tools"];
    let pinned_catalog: Vec<Value> =
        serde_json::from_str(include_str!("../../src/node_tools.json")).unwrap();
    let listed_rules = |tools: &[Value]| {
        tools
            .iter()
            .position(|tool| tool["name"] == "tft_rules")
            .unwrap()
    };
    let catalog = catalog.as_array().expect("Node tools/list");
    assert_eq!(
        catalog[listed_rules(catalog)],
        pinned_catalog[listed_rules(&pinned_catalog)]
    );
    let response = by_id(&outcome.messages, json!(1));
    assert!(response.get("error").is_none(), "{response}");
    let result = &response["result"];
    assert!(result.get("isError").is_none(), "{result}");
    let content = result["content"].as_array().expect("result.content");
    assert_eq!(content.len(), 1);
    assert_eq!(content[0]["type"], "text");
    serde_json::from_str(content[0]["text"].as_str().expect("result text"))
        .expect("tft_rules JSON in MCP text")
}

#[test]
fn tft_rules_oracle_config_and_patch_projection() {
    let request = rules_request();
    let profile_file = repo_root().join(PROFILE_FIXTURE);
    let mut defaults = None;

    for (rules, use_profile, patch) in [
        (None, false, None),
        (Some("guideLevels"), false, None),
        (
            Some(" keepInterest, ,earlyLevel,keepInterest "),
            false,
            None,
        ),
        (None, true, None),
        (Some("keepInterest,guideLevels"), true, Some("16.10")),
        (None, true, Some("16.8")),
    ] {
        let label = format!("rules={rules:?}, profile={use_profile}, patch={patch:?}");
        let (mut node, dir) = node_command(None);
        if let Some(rules) = rules {
            node.env("TFT_RULES", rules);
        }
        if use_profile {
            node.env("TFT_PROFILE_FILE", &profile_file);
        }
        if let Some(patch) = patch {
            node.env("TFT_PATCH", patch);
        }
        let outcome = drive(node, &request);
        fs::remove_dir_all(dir).unwrap();
        let actual = rules_result(outcome);

        let default = defaults.get_or_insert_with(|| {
            assert_eq!(actual.as_object().unwrap().len(), 13);
            assert_eq!(actual["profile"], Value::Null);
            assert_eq!(actual["rules"], Value::Null);
            assert_eq!(actual["verified"], false);
            assert_eq!(actual["maxCost"], 5);
            assert_eq!(actual["buyXpCost"], 4);
            assert_eq!(actual["rerollCost"], 2);
            assert_eq!(actual["maxInterest"], 5);
            assert_eq!(actual["caveat"], DEFAULT_CAVEAT);
            assert_eq!(actual["levelByStage"], json!([0, 2, 4, 6, 8, 8, 9, 9]));
            assert_eq!(actual["poolCopies"], json!([0, 30, 25, 18, 10, 9]));
            assert_eq!(actual["champsPerCost"], json!([0, 13, 13, 13, 12, 8]));
            assert_eq!(actual["shopOdds"].as_array().unwrap().len(), 12);
            assert_eq!(actual["shopOdds"][0], Value::Null);
            assert_eq!(actual["shopOdds"][8], json!([0.17, 0.24, 0.32, 0.24, 0.03]));
            assert_eq!(
                actual["set17"],
                json!({
                    "set":17,"name":"Set17","championCount":77,"traitCount":43,
                    "championsByCost":[16,13,14,14,10],
                    "note":"Dữ liệu Set 17 (set cũ). Không phải set đang chơi; dùng để tham khảo cấu trúc."
                })
            );
            actual.clone()
        });

        let mut expected = default.clone();
        let rule_enabled =
            |name| rules.is_some_and(|flags| flags.split(',').any(|flag| flag.trim() == name));
        if rules.is_some() {
            expected["rules"] = json!({
                "keepInterest": rule_enabled("keepInterest"),
                "earlyLevel": rule_enabled("earlyLevel"),
                "guideLevels": rule_enabled("guideLevels"),
            });
        }
        if rule_enabled("guideLevels") {
            expected["levelByStage"] = json!([0, 2, 4, 6, 7, 8, 9, 9]);
        }
        if use_profile {
            expected["poolCopies"][1] = json!(31);
            let applied = match patch {
                Some("16.8") => None,
                Some("16.10") => Some("16.9"),
                None => Some("16.20"),
                _ => unreachable!("unknown test case"),
            };
            if applied.is_some() {
                expected["poolCopies"][1] = json!(32);
                expected["champsPerCost"][1] = json!(14);
            }
            if applied == Some("16.20") {
                expected["shopOdds"][8] = json!([0.1, 0.2, 0.3, 0.35, 0.05]);
                expected["poolCopies"][4] = json!(11);
                expected["champsPerCost"][4] = json!(10);
            }
            expected["profile"] = json!({"set":"synthetic","requested":patch,"applied":applied});
            expected["caveat"] = json!(format!(
                "bảng tỉ lệ shop của set synthetic, bản yêu cầu {}, bản áp dụng {}, từ file hồ sơ, chưa xác minh",
                patch.unwrap_or("mới nhất"),
                applied.unwrap_or("không có")
            ));
        }
        assert_eq!(actual, expected, "{label}");
    }
}

#[test]
fn tft_rules_oracle_rejects_bad_startup_data_before_mcp() {
    let fixture = repo_root().join(PROFILE_FIXTURE);
    let cases = [
        (
            "unknown rule",
            None,
            "TFT_RULES có tên không rõ: unknownRule",
        ),
        (
            "patch without profile",
            None,
            "TFT_PATCH cần TFT_PROFILE_FILE",
        ),
        ("missing file", None, "ENOENT"),
        ("malformed JSON", Some("not-json"), "is not valid JSON"),
        ("missing set", Some("{}"), "file profile cần trường set"),
        (
            "bad table",
            Some(r#"{"set":"synthetic","base":{"poolCopies":[0]}}"#),
            "poolCopies cần 6 phần tử",
        ),
        (
            "invalid patch version",
            None,
            "phiên bản không hợp lệ: bad-version",
        ),
    ];
    for (scenario, profile, error) in cases {
        let (mut node, dir) = node_command(None);
        let profile_path = dir.join("profile.json");
        match scenario {
            "unknown rule" => {
                node.env("TFT_RULES", "unknownRule");
            }
            "patch without profile" => {
                node.env("TFT_PATCH", "16.20");
            }
            "invalid patch version" => {
                node.env("TFT_PROFILE_FILE", &fixture)
                    .env("TFT_PATCH", "bad-version");
            }
            _ => {
                if let Some(profile) = profile {
                    fs::write(&profile_path, profile).unwrap();
                }
                node.env("TFT_PROFILE_FILE", &profile_path);
            }
        }

        // Startup faults can close the stdin pipe immediately.
        let outcome = drive(node, b"");
        fs::remove_dir_all(dir).unwrap();
        assert_eq!(outcome.code, Some(1), "{scenario}: {}", outcome.stderr);
        assert!(outcome.raw_stdout.is_empty(), "{scenario}");
        assert!(
            outcome.stderr.contains(error),
            "{scenario}: {}",
            outcome.stderr
        );
    }
}

#[test]
fn tft_rules_oracle_reports_roster_errors_inside_successful_tool_content() {
    let request = rules_request();
    for (fault, error) in [("missing", "ENOENT"), ("malformed", "JSON")] {
        let (mut node, dir) = node_command(Some(SET17_FAULT));
        node.env("MCP_TEST_SET17_FAULT", fault);
        let outcome = drive(node, &request);
        fs::remove_dir_all(dir).unwrap();
        let actual = rules_result(outcome);
        assert_eq!(actual["verified"], false);
        let set17 = actual["set17"].as_object().unwrap();
        assert_eq!(set17.len(), 1, "{fault}: {set17:?}");
        let message = set17["error"].as_str().unwrap();
        assert!(message.starts_with("không đọc được ") && message.contains("set17.json"));
        assert!(message.contains(error), "{fault}: {message}");
    }
}
