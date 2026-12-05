//! Offline Rust tft_rules parity against the pinned Node entry point.

use std::fs;

use serde_json::{json, Value};

use super::{by_id, call_line, drive, init_line, node_command, probe_command, repo_root, Outcome};

const PROFILE_FIXTURE: &str = "rust/mcp-transport/tests/rules_oracle/profile.json";
const SET17_FAULT: &str = "./rust/mcp-transport/tests/rules_oracle/set17-fault.mjs";
const DEFAULT_CAVEAT: &str = "bảng tỉ lệ shop trong rules.js chưa xác minh cho Set 18";

fn rules_request() -> Vec<u8> {
    let mut payload = init_line("2025-11-25", json!(0));
    payload.extend_from_slice(b"{\"jsonrpc\":\"2.0\",\"id\":2,\"method\":\"tools/list\"}\n");
    call_line(1, json!({"name":"tft_rules","arguments":{}}), &mut payload);
    payload
}

fn rules_result(outcome: &Outcome) -> Value {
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
        let mut rust = probe_command();
        if let Some(rules) = rules {
            node.env("TFT_RULES", rules);
            rust.args(["--rules", rules]);
        }
        if use_profile {
            node.env("TFT_PROFILE_FILE", &profile_file);
            rust.arg("--profile").arg(&profile_file);
        }
        if let Some(patch) = patch {
            node.env("TFT_PATCH", patch);
            rust.args(["--patch", patch]);
        }
        let outcome = drive(node, &request);
        let rust = drive(rust, &request);
        fs::remove_dir_all(dir).unwrap();
        let actual = rules_result(&outcome);
        rules_result(&rust);
        assert_eq!(
            by_id(&rust.messages, json!(1)),
            by_id(&outcome.messages, json!(1)),
            "{label}"
        );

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
fn tft_rules_resolves_a_resized_profile_without_changing_calculators() {
    let (mut node, dir) = node_command(None);
    let profile = dir.join("resized.json");
    fs::write(
        &profile,
        r#"{
            "set":"local","base":{"maxCost":2,"shopOdds":[null,[1,0]],
                "poolCopies":[0,1e-7,10],"champsPerCost":[0,1,2]},
            "patches":[{"version":"2","maxCost":3,"shopOdds":{"1":[0.8,0.2,0]},
                "poolCopies":{"3":3},"champsPerCost":{"3":4}}]
        }"#,
    )
    .unwrap();
    node.env("TFT_PROFILE_FILE", &profile)
        .env("TFT_PATCH", "2.0");
    let mut rust = probe_command();
    rust.arg("--profile").arg(&profile).args(["--patch", "2.0"]);
    let mut request = rules_request();
    call_line(
        3,
        json!({"name":"tft_hit_chance","arguments":{"level":8,"cost":4,"copiesLeft":6}}),
        &mut request,
    );
    call_line(
        4,
        json!({"name":"tft_hit_chance","arguments":{"level":8,"cost":6,"copiesLeft":6}}),
        &mut request,
    );
    let rust = drive(rust, &request);
    let default = drive(probe_command(), &request);
    let node = drive(node, &rules_request());
    fs::remove_dir_all(dir).unwrap();

    let expected = rules_result(&node);
    assert_eq!(expected["maxCost"], 3);
    assert_eq!(expected["shopOdds"], json!([null, [0.8, 0.2, 0]]));
    assert_eq!(expected["profile"]["applied"], "2");
    assert_eq!(
        by_id(&rust.messages, json!(1)),
        by_id(&node.messages, json!(1))
    );
    for id in 2..=4 {
        assert_eq!(
            by_id(&rust.messages, json!(id)),
            by_id(&default.messages, json!(id))
        );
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
            "profile index key precedes ordinary keys",
            Some(r#"{"set":"x","z":1,"2":1}"#),
            r#"trường không rõ "2""#,
        ),
        (
            "profile ordinary keys keep insertion order",
            Some(r#"{"set":"x","z":1,"a":1}"#),
            r#"trường không rõ "z""#,
        ),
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
        (
            "duplicate patch version",
            Some(r#"{"set":"local","patches":[{"version":"1"},{"version":"1.0"}]}"#),
            "trùng phiên bản: 1.0",
        ),
        (
            "invalid odds sum",
            Some(r#"{"set":"local","patches":[{"version":"1","shopOdds":{"1":[0,0,0,0,0]}}]}"#),
            "có tổng 0, cần 1",
        ),
        (
            "unknown overlay key",
            Some(r#"{"set":"local","patches":[{"version":"1","poolCopies":{"6":10}}]}"#),
            "khóa \"6\" không hợp lệ",
        ),
    ];
    for (scenario, profile, error) in cases {
        let (mut node, dir) = node_command(None);
        let profile_path = dir.join("profile.json");
        let mut rust = probe_command();
        match scenario {
            "unknown rule" => {
                node.env("TFT_RULES", "unknownRule");
                rust.args(["--rules", "unknownRule"]);
            }
            "patch without profile" => {
                node.env("TFT_PATCH", "16.20");
                rust.args(["--patch", "16.20"]);
            }
            "invalid patch version" => {
                node.env("TFT_PROFILE_FILE", &fixture)
                    .env("TFT_PATCH", "bad-version");
                rust.arg("--profile")
                    .arg(&fixture)
                    .args(["--patch", "bad-version"]);
            }
            _ => {
                if let Some(profile) = profile {
                    fs::write(&profile_path, profile).unwrap();
                }
                node.env("TFT_PROFILE_FILE", &profile_path);
                rust.arg("--profile").arg(&profile_path);
            }
        }

        // Startup faults can close the stdin pipe immediately.
        let outcome = drive(node, b"");
        let rust = drive(rust, b"");
        fs::remove_dir_all(dir).unwrap();
        assert_eq!(rust.code, outcome.code, "{scenario}: {}", rust.stderr);
        assert!(rust.raw_stdout.is_empty(), "{scenario}");
        let rust_error = match scenario {
            "patch without profile" => "--patch cần --profile",
            "malformed JSON" => "JSON không hợp lệ",
            _ => error,
        };
        assert!(
            rust.stderr.contains(rust_error),
            "{scenario}: {}",
            rust.stderr
        );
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
fn tft_rules_oracle_reads_an_offline_roster_and_reports_file_errors_in_content() {
    let request = rules_request();
    for (data, error) in [
        (None, Some("ENOENT")),
        (Some("not-json"), Some("JSON")),
        (
            Some(
                r#"{"set":17,"name":"local","championCount":2,"traitCount":1,"championsByCost":[2]}"#,
            ),
            None,
        ),
    ] {
        let (mut node, dir) = node_command(Some(SET17_FAULT));
        let roster = dir.join("set17.json");
        if let Some(data) = data {
            fs::write(&roster, data).unwrap();
        }
        node.env("MCP_TEST_SET17_PATH", &roster);
        let mut rust = probe_command();
        rust.arg("--set17-file").arg(&roster);

        let node = drive(node, &request);
        let rust = drive(rust, &request);
        fs::remove_dir_all(dir).unwrap();
        let mut expected = rules_result(&node);
        let mut actual = rules_result(&rust);
        if let Some(error) = error {
            for result in [&mut expected, &mut actual] {
                let set17 = result["set17"].as_object().unwrap();
                assert_eq!(set17.len(), 1, "{set17:?}");
                let message = set17["error"].as_str().unwrap();
                assert!(message.starts_with("không đọc được ") && message.contains("set17.json"));
                assert!(message.contains(error), "{message}");
                result["set17"]["error"] = json!(error);
            }
        } else {
            assert_eq!(actual["set17"]["name"], "local");
            assert_eq!(
                by_id(&rust.messages, json!(1)),
                by_id(&node.messages, json!(1))
            );
        }
        assert_eq!(actual, expected);
    }
}

#[test]
fn tft_rules_orders_nested_set17_keys_like_node() {
    let (mut node, dir) = node_command(Some(SET17_FAULT));
    let roster = dir.join("set17.json");
    fs::write(
        &roster,
        r#"{"set":17,"name":{"9":"nine","2":"two","z":[{"b":1,"a":2}]}}"#,
    )
    .unwrap();
    node.env("MCP_TEST_SET17_PATH", &roster);
    let mut rust = probe_command();
    rust.arg("--set17-file").arg(&roster);

    let request = rules_request();
    let node = drive(node, &request);
    let rust = drive(rust, &request);
    fs::remove_dir_all(dir).unwrap();
    let expected = rules_result(&node);
    let name = expected["set17"]["name"].as_object().unwrap();
    assert_eq!(
        name.keys().map(String::as_str).collect::<Vec<_>>(),
        ["2", "9", "z"]
    );
    let regular = name["z"][0].as_object().unwrap();
    assert_eq!(
        regular.keys().map(String::as_str).collect::<Vec<_>>(),
        ["b", "a"]
    );

    rules_result(&rust);
    assert_eq!(
        by_id(&rust.messages, json!(1)),
        by_id(&node.messages, json!(1))
    );
}
