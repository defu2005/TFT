//! Stdio parity for an offline copy of the Node logger's startup snapshot.

use std::fs;
use std::io::{BufRead, BufReader, Write};
use std::path::Path;
use std::process::{Command, Stdio};
use std::sync::mpsc;
use std::thread;
use std::time::Duration;

use serde_json::{json, Value};

use super::{by_id, call_line, drive, init_line, node_command, probe_command, wait_child};

fn call_recent(id: usize, arguments: Value, payload: &mut Vec<u8>) {
    call_line(
        id,
        json!({"name":"tft_recent_decisions","arguments":arguments}),
        payload,
    );
}

fn entries(frame: &Value) -> Vec<Value> {
    let text = frame["result"]["content"][0]["text"]
        .as_str()
        .expect("recent decisions text");
    let value: Value = serde_json::from_str(text).expect("recent decisions JSON");
    value["entries"].as_array().expect("entries array").clone()
}

#[test]
fn recent_snapshot_matches_node_for_defaults_limits_unknown_fields_and_line_endings() {
    let mut payload = init_line("2025-11-25", json!(0));
    let arguments = [
        json!({}),
        json!({"limit":1,"unknownArgument":true}),
        json!({"limit":200}),
        json!({"limit":0}),
        json!({"limit":201}),
        json!({"limit":1.5}),
        json!({"limit":"1"}),
        json!({"limit":null}),
        json!({"limit":9007199254740992_u64}),
    ];
    for (index, args) in arguments.into_iter().enumerate() {
        call_recent(index + 1, args, &mut payload);
    }
    call_line(
        10,
        json!({"name":"unknown_recent_tool","arguments":{}}),
        &mut payload,
    );

    for newline in ["\n", "\r\n"] {
        let (mut node, dir) = node_command(None);
        let log = dir.join("decisions.jsonl");
        let mut fixture = String::new();
        for seq in 0..205 {
            fixture.push_str(&format!(r#"{{"seq":{seq},"z":{{"after":true,"10":10,"2":2,"a":1e-7}},"extra":[null,"Việt"]}}"#));
            fixture.push_str(newline);
        }
        fixture.push_str(newline);
        fixture.push_str("{torn");
        fs::write(&log, &fixture).unwrap();
        node.env("TFT_INTERVAL_MS", "60000");
        let mut probe = probe_command();
        probe.arg("--decision-log").arg(&log);
        if newline == "\r\n" {
            node.env("TFT_RULES", "guideLevels");
            probe.args(["--rules", "guideLevels"]);
        }

        let oracle = drive(node, &payload);
        let rust = drive(probe, &payload);
        assert_eq!(fs::read(&log).unwrap(), fixture.as_bytes());
        fs::remove_dir_all(dir).unwrap();
        for outcome in [&oracle, &rust] {
            assert_eq!(outcome.code, Some(0), "{}", outcome.stderr);
            assert_eq!(outcome.messages.len(), 11, "{}", outcome.raw_stdout);
        }
        for id in 1..=10 {
            assert_eq!(
                by_id(&rust.messages, json!(id)),
                by_id(&oracle.messages, json!(id)),
                "id {id}, newline {newline:?}"
            );
        }
        assert_eq!(entries(by_id(&rust.messages, json!(1))).len(), 20);
        let newest = entries(by_id(&rust.messages, json!(2)));
        assert_eq!(newest.len(), 1);
        assert_eq!(newest[0]["seq"], 204);
        assert_eq!(newest[0]["extra"], json!([null, "Việt"]));
        let tail = entries(by_id(&rust.messages, json!(3)));
        // A blank CRLF line contains CR after the LF split, so it uses a slot.
        let oldest = if newline == "\r\n" { 7 } else { 6 };
        assert_eq!(tail.len(), 205 - oldest);
        assert_eq!(tail.last().unwrap()["seq"], oldest);
        for id in 4..=10 {
            assert_eq!(by_id(&rust.messages, json!(id))["result"]["isError"], true);
        }
    }
}

#[test]
fn missing_snapshot_is_empty_and_unreadable_snapshot_fails_startup() {
    let (mut node, dir) = node_command(None);
    node.env("TFT_INTERVAL_MS", "60000");
    let mut payload = init_line("2025-11-25", json!(0));
    call_recent(1, json!({}), &mut payload);
    let missing = dir.join("absent").join("decisions.jsonl");

    let default = drive(probe_command(), &payload);
    let mut probe = probe_command();
    probe.arg("--decision-log").arg(&missing);
    let missing_result = drive(probe, &payload);
    assert!(!missing.parent().unwrap().exists());
    node.env("TFT_LOG", &missing);
    let oracle = drive(node, &payload);
    for result in [&default, &missing_result, &oracle] {
        assert_eq!(result.code, Some(0), "{}", result.stderr);
        assert!(entries(by_id(&result.messages, json!(1))).is_empty());
        assert_eq!(
            by_id(&result.messages, json!(1)),
            by_id(&oracle.messages, json!(1))
        );
    }

    let mut probe = probe_command();
    probe.arg("--decision-log").arg(&dir);
    let rust = drive(probe, b"");
    let (mut node, other_dir) = node_command(None);
    node.env("TFT_LOG", &dir);
    let oracle = drive(node, b"");
    fs::remove_dir_all(dir).unwrap();
    fs::remove_dir_all(other_dir).unwrap();
    for outcome in [rust, oracle] {
        assert_eq!(outcome.code, Some(1), "{}", outcome.stderr);
        assert!(outcome.raw_stdout.is_empty());
    }
}

#[test]
fn startup_snapshot_does_not_reload_changes_between_requests() {
    let (mut node, dir) = node_command(None);
    let log = dir.join("decisions.jsonl");
    node.env("TFT_INTERVAL_MS", "60000");
    let mut rust = probe_command();
    rust.arg("--decision-log").arg(&log);
    let expected = call_after_replacing_log(node, &log);
    let actual = call_after_replacing_log(rust, &log);
    fs::remove_dir_all(dir).unwrap();
    assert_eq!(entries(&actual), vec![json!({"original":true})]);
    assert_eq!(actual, expected);
}

fn call_after_replacing_log(mut command: Command, log: &Path) -> Value {
    fs::write(log, b"{\"original\":true}\n").unwrap();
    let mut child = command
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .unwrap();
    let mut stdin = child.stdin.take().unwrap();
    let stdout = BufReader::new(child.stdout.take().unwrap());
    let (send, receive) = mpsc::channel();
    let reader = thread::spawn(move || {
        for line in stdout.lines() {
            if send.send(line.unwrap()).is_err() {
                break;
            }
        }
    });

    stdin.write_all(&init_line("2025-11-25", json!(0))).unwrap();
    let mut next = || {
        let line = receive
            .recv_timeout(Duration::from_secs(8))
            .unwrap_or_else(|error| {
                let _ = child.kill();
                let _ = child.wait();
                panic!("MCP response missing: {error}");
            });
        serde_json::from_str::<Value>(&line).unwrap()
    };
    assert_eq!(next()["id"], 0);
    let mut request = Vec::new();
    call_recent(1, json!({}), &mut request);
    stdin.write_all(&request).unwrap();
    let original = next();
    fs::write(log, b"{\"replacement\":true}\n").unwrap();
    request.clear();
    call_recent(2, json!({}), &mut request);
    stdin.write_all(&request).unwrap();
    let updated = next();
    assert_eq!(original["result"], updated["result"]);
    drop(stdin);
    assert!(wait_child(&mut child, Duration::from_secs(8)).success());
    reader.join().unwrap();
    updated
}
