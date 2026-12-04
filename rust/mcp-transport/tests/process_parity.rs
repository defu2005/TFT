//! Đối chiếu process: cùng byte gửi tới `src/mcp/server.js` và `mcp-transport-probe`.
//! Cần `npm ci` ở gốc repo. Không sửa server Node.

use std::io::{Read, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicU64, Ordering};
use std::thread;
use std::time::{Duration, Instant};

use serde_json::{json, Value};

const COACH_ENV: &[&str] = &[
    "TFT_SOURCE",
    "TFT_REPLAY",
    "TFT_CAPTURE",
    "TFT_PROFILE_FILE",
    "TFT_RULES",
    "TFT_SET_FILE",
    "TFT_AUTO_LINE",
];

struct Outcome {
    messages: Vec<Value>,
    raw_stdout: String,
    stderr: String,
    code: Option<i32>,
}

fn repo_root() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("../..")
        .canonicalize()
        .expect("repo root")
}

fn ensure_node_sdk(root: &Path) {
    let sdk = root.join("node_modules/@modelcontextprotocol/sdk/package.json");
    assert!(
        sdk.is_file(),
        "thiếu {}. Chạy `npm ci` ở gốc repo trước process test. Test không cài dependency mới.",
        sdk.display()
    );
}

fn parse_frames(raw: &str) -> Vec<Value> {
    if raw.is_empty() {
        return Vec::new();
    }
    assert!(
        raw.ends_with('\n'),
        "stdout phải kết thúc bằng newline, không có byte lẻ: {raw:?}"
    );
    let mut frames = Vec::new();
    for (index, line) in raw.split('\n').enumerate() {
        if line.is_empty() {
            continue;
        }
        assert!(!line.contains('\r'), "frame {index} còn CR: {line:?}");
        let value: Value = serde_json::from_str(line)
            .unwrap_or_else(|error| panic!("stdout dòng {index} không phải JSON: {error}: {line}"));
        assert_eq!(value["jsonrpc"], "2.0", "frame {index}: {value}");
        assert!(
            value.get("id").is_some() || value.get("method").is_some(),
            "frame {index} không phải thông điệp JSON-RPC: {value}"
        );
        frames.push(value);
    }
    frames
}

fn drive(mut command: Command, payload: &[u8]) -> Outcome {
    command
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    let mut child = command
        .spawn()
        .unwrap_or_else(|error| panic!("spawn: {error}"));
    let mut stdin = child.stdin.take().expect("stdin");
    let stdout = child.stdout.take().expect("stdout");
    let stderr = child.stderr.take().expect("stderr");
    let stdout_thread = thread::spawn(move || read_to_string(stdout));
    let stderr_thread = thread::spawn(move || read_to_string(stderr));
    stdin
        .write_all(payload)
        .unwrap_or_else(|error| panic!("write stdin: {error}"));
    drop(stdin);

    let status = wait_child(&mut child, Duration::from_secs(8));
    let raw_stdout = stdout_thread.join().expect("stdout thread");
    let stderr = stderr_thread.join().expect("stderr thread");
    let messages = parse_frames(&raw_stdout);
    Outcome {
        messages,
        raw_stdout,
        stderr,
        code: status.code(),
    }
}

fn read_to_string(mut reader: impl Read) -> String {
    let mut buf = Vec::new();
    reader.read_to_end(&mut buf).expect("read pipe");
    String::from_utf8(buf).unwrap_or_else(|error| panic!("pipe không phải UTF-8: {error}"))
}

fn wait_child(child: &mut Child, timeout: Duration) -> std::process::ExitStatus {
    let start = Instant::now();
    loop {
        if let Some(status) = child.try_wait().expect("try_wait") {
            return status;
        }
        if start.elapsed() > timeout {
            let _ = child.kill();
            let _ = child.wait();
            panic!("quá {timeout:?} giây, đã kill");
        }
        thread::sleep(Duration::from_millis(20));
    }
}

fn temp_log() -> PathBuf {
    static N: AtomicU64 = AtomicU64::new(0);
    let dir = std::env::temp_dir().join(format!(
        "tft-mcp-transport-{}-{}",
        std::process::id(),
        N.fetch_add(1, Ordering::Relaxed)
    ));
    std::fs::create_dir_all(&dir).expect("temp dir");
    dir.join("decisions.jsonl")
}

fn node_command() -> (Command, PathBuf) {
    let root = repo_root();
    ensure_node_sdk(&root);
    let log = temp_log();
    let dir = log.parent().expect("log dir").to_path_buf();
    let mut command = Command::new("node");
    command
        .arg(root.join("src/mcp/server.js"))
        .current_dir(&root)
        .env("TFT_SOURCE", "replay")
        .env("TFT_LOG", &log)
        .env("TFT_INTERVAL_MS", "5000");
    (command, dir)
}

fn run_node(payload: &[u8]) -> Outcome {
    let (command, dir) = node_command();
    let outcome = drive(command, payload);
    let _ = std::fs::remove_dir_all(dir);
    outcome
}

fn run_probe(payload: &[u8]) -> Outcome {
    drive(probe_command(), payload)
}

fn probe_command() -> Command {
    let mut command = Command::new(env!("CARGO_BIN_EXE_mcp-transport-probe"));
    for name in COACH_ENV {
        command.env_remove(name);
    }
    command
}

fn init_line(version: &str, id: Value) -> Vec<u8> {
    let line = json!({
        "jsonrpc": "2.0",
        "id": id,
        "method": "initialize",
        "params": {
            "protocolVersion": version,
            "capabilities": {},
            "clientInfo": { "name": "probe", "version": "0.0.0" }
        }
    });
    format!("{line}\n").into_bytes()
}

fn assert_stdout_is_protocol(outcome: &Outcome, forbidden: &str) {
    assert!(
        !outcome.raw_stdout.contains(forbidden),
        "stdout lẫn chữ ngoài protocol {forbidden:?}: {}",
        outcome.raw_stdout
    );
    for message in &outcome.messages {
        assert_eq!(message["jsonrpc"], "2.0");
    }
}

#[test]
fn initialize_tools_list_and_ping_match_node_where_transport_owns_the_field() {
    let mut payload = init_line("2025-11-25", json!(1));
    payload.extend_from_slice(b"{\"jsonrpc\":\"2.0\",\"method\":\"notifications/initialized\"}\n");
    payload.extend_from_slice(b"{\"jsonrpc\":\"2.0\",\"id\":2,\"method\":\"tools/list\"}\n");
    payload.extend_from_slice(b"{\"jsonrpc\":\"2.0\",\"id\":\"ping-1\",\"method\":\"ping\"}\n");
    payload.extend_from_slice(b"{\"jsonrpc\":\"2.0\",\"id\":6,\"method\":\"no/such\"}\n");

    let node = run_node(&payload);
    let rust = run_probe(&payload);
    assert_eq!(node.code, Some(0), "node stderr: {}", node.stderr);
    assert_eq!(rust.code, Some(0), "rust stderr: {}", rust.stderr);
    assert!(node.stderr.contains("tft-coach MCP"));
    assert!(rust.stderr.contains("không phải tft-coach"));
    assert_stdout_is_protocol(&node, "tft-coach MCP");
    assert_stdout_is_protocol(&rust, "không phải tft-coach");
    assert_stdout_is_protocol(&rust, "tft-coach");

    assert_eq!(node.messages.len(), 4, "node: {}", node.raw_stdout);
    assert_eq!(rust.messages.len(), 4, "rust: {}", rust.raw_stdout);
    // Node xử lý request bằng promise, nên burst nhiều dòng có thể trả lời lệch thứ tự.
    // Đối chiếu theo id. Probe trả lời đúng thứ tự nhận.
    let node_init = by_id(&node.messages, json!(1));
    let rust_init = by_id(&rust.messages, json!(1));
    assert_eq!(rust.messages[0]["id"], 1);
    assert_eq!(node_init["result"]["protocolVersion"], "2025-11-25");
    assert_eq!(
        node_init["result"]["protocolVersion"],
        rust_init["result"]["protocolVersion"]
    );
    assert_eq!(
        node_init["result"]["capabilities"],
        rust_init["result"]["capabilities"]
    );
    assert_eq!(node_init["result"]["serverInfo"]["name"], "tft-coach");
    assert_eq!(node_init["result"]["serverInfo"]["version"], "0.1.0");
    assert_eq!(
        rust_init["result"]["serverInfo"]["name"],
        "tft-mcp-transport-probe"
    );
    assert_ne!(
        rust_init["result"]["serverInfo"]["name"],
        node_init["result"]["serverInfo"]["name"]
    );

    let node_tools_msg = by_id(&node.messages, json!(2));
    let rust_tools_msg = by_id(&rust.messages, json!(2));
    assert_eq!(rust.messages[1]["id"], 2);
    let node_tools = node_tools_msg["result"]["tools"]
        .as_array()
        .expect("node tools");
    let rust_tools = rust_tools_msg["result"]["tools"]
        .as_array()
        .expect("rust tools");
    assert_eq!(node_tools.len(), rust_tools.len());
    for (node_tool, rust_tool) in node_tools.iter().zip(rust_tools) {
        assert_eq!(node_tool["name"], rust_tool["name"]);
        assert_eq!(node_tool["title"], rust_tool["title"]);
        assert_eq!(
            node_tool["description"], rust_tool["description"],
            "mô tả {}",
            node_tool["name"]
        );
        assert_eq!(node_tool["execution"]["taskSupport"], "forbidden");
        assert!(rust_tool.get("execution").is_none());
        assert_eq!(node_tool["inputSchema"]["type"], "object");
        assert!(node_tool["inputSchema"].get("$schema").is_some());
        assert_eq!(
            rust_tool["inputSchema"],
            json!({"type": "object", "properties": {}})
        );
        assert!(rust_tool["inputSchema"].get("$schema").is_none());
    }

    assert_eq!(rust.messages[2]["id"], "ping-1");
    assert_eq!(rust.messages[3]["id"], 6);
    let node_ping = by_id(&node.messages, json!("ping-1"));
    let rust_ping = by_id(&rust.messages, json!("ping-1"));
    assert_eq!(node_ping["result"], json!({}));
    assert_eq!(rust_ping["result"], json!({}));

    let node_missing = by_id(&node.messages, json!(6));
    let rust_missing = by_id(&rust.messages, json!(6));
    assert_eq!(node_missing["error"]["code"], -32601);
    assert_eq!(rust_missing["error"]["code"], -32601);
    assert_eq!(node_missing["error"]["message"], "Method not found");
    assert_eq!(
        node_missing["error"]["message"],
        rust_missing["error"]["message"]
    );
}

fn by_id(messages: &[Value], id: Value) -> &Value {
    messages
        .iter()
        .find(|message| message["id"] == id)
        .unwrap_or_else(|| panic!("không thấy id {id} trong {messages:?}"))
}

#[test]
fn protocol_version_negotiation_matches_node() {
    for (version, expected) in [("2024-10-07", "2024-10-07"), ("1999-01-01", "2025-11-25")] {
        let mut payload = init_line(version, json!(7));
        assert_eq!(payload.pop(), Some(b'\n'));
        payload.extend_from_slice(b"\r\n");
        let node = run_node(&payload);
        let rust = run_probe(&payload);
        assert_eq!(node.code, Some(0), "{}", node.stderr);
        assert_eq!(rust.code, Some(0), "{}", rust.stderr);
        assert_eq!(node.messages.len(), 1, "{}", node.raw_stdout);
        assert_eq!(rust.messages.len(), 1, "{}", rust.raw_stdout);
        assert_eq!(node.messages[0]["result"]["protocolVersion"], expected);
        assert_eq!(
            node.messages[0]["result"]["protocolVersion"],
            rust.messages[0]["result"]["protocolVersion"]
        );
        assert_eq!(node.messages[0]["id"], 7);
        assert_eq!(rust.messages[0]["id"], 7);
    }
}

#[test]
fn malformed_requests_rust_emits_standard_errors_node_stays_silent_until_a_valid_frame() {
    let payload = concat!(
        "not json\n",
        "{\"foo\":1}\n",
        "{\"jsonrpc\":\"2.0\",\"id\":1.5,\"method\":\"ping\"}\n",
        "{\"jsonrpc\":\"2.0\",\"id\":4,\"method\":\"ping\",\"extra\":true}\n",
        "{\"jsonrpc\":\"2.0\",\"id\":5,\"method\":\"ping\"}\n",
    );
    let node = run_node(payload.as_bytes());
    let rust = run_probe(payload.as_bytes());
    assert_eq!(node.code, Some(0), "{}", node.stderr);
    assert_eq!(rust.code, Some(0), "{}", rust.stderr);
    assert_eq!(
        node.messages.len(),
        1,
        "Node nuốt frame hỏng, chỉ trả lời ping. stdout={} stderr={}",
        node.raw_stdout,
        node.stderr
    );
    assert_eq!(node.messages[0]["id"], 5);
    assert_eq!(node.messages[0]["result"], json!({}));

    assert_eq!(rust.messages.len(), 5, "{}", rust.raw_stdout);
    assert_eq!(rust.messages[0]["error"]["code"], -32700);
    assert!(rust.messages[0]["id"].is_null());
    assert_eq!(rust.messages[0]["error"]["message"], "Parse error");
    for message in &rust.messages[1..4] {
        assert_eq!(message["error"]["code"], -32600);
        assert_eq!(message["error"]["message"], "Invalid Request");
        assert!(message["id"].is_null() || message["id"] == 4);
    }
    assert_eq!(rust.messages[1]["id"], Value::Null);
    assert_eq!(rust.messages[2]["id"], Value::Null);
    assert_eq!(rust.messages[3]["id"], 4);
    assert_eq!(rust.messages[4]["id"], 5);
    assert_eq!(rust.messages[4]["result"], json!({}));
    assert_stdout_is_protocol(&rust, "không phải tft-coach");
}

#[test]
fn invalid_initialize_params_use_standard_code_node_uses_internal_error() {
    let payload = concat!(
        "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"initialize\",\"params\":{}}\n",
        "{\"jsonrpc\":\"2.0\",\"id\":2,\"method\":\"tools/list\",\"params\":{\"cursor\":1}}\n",
    );
    let node = run_node(payload.as_bytes());
    let rust = run_probe(payload.as_bytes());
    assert_eq!(
        node.messages.len(),
        2,
        "{} {}",
        node.raw_stdout,
        node.stderr
    );
    assert_eq!(rust.messages.len(), 2, "{}", rust.raw_stdout);
    for id in [json!(1), json!(2)] {
        let node_msg = by_id(&node.messages, id.clone());
        let rust_msg = by_id(&rust.messages, id);
        assert_eq!(node_msg["error"]["code"], -32603);
        assert_eq!(rust_msg["error"]["code"], -32602);
        assert_eq!(rust_msg["error"]["message"], "Invalid params");
    }
}

#[test]
fn eof_partial_frame_exits_clean_with_no_stdout_frame() {
    let payload = b"{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"ping\"";
    let node = run_node(payload);
    let rust = run_probe(payload);
    assert_eq!(node.code, Some(0), "{}", node.stderr);
    assert_eq!(rust.code, Some(0), "{}", rust.stderr);
    assert!(node.raw_stdout.is_empty(), "{}", node.raw_stdout);
    assert!(rust.raw_stdout.is_empty(), "{}", rust.raw_stdout);
    assert!(node.stderr.contains("tft-coach MCP"));
    assert!(rust.stderr.contains("không phải tft-coach"));
}

#[test]
fn tools_call_is_not_a_fake_decision() {
    let mut payload = init_line("2025-11-25", json!(1));
    payload.extend_from_slice(
        b"{\"jsonrpc\":\"2.0\",\"id\":2,\"method\":\"tools/call\",\"params\":{\"name\":\"tft_status\",\"arguments\":{}}}\n",
    );
    let rust = run_probe(&payload);
    assert_eq!(rust.code, Some(0), "{}", rust.stderr);
    assert_eq!(rust.messages.len(), 2, "{}", rust.raw_stdout);
    assert_eq!(rust.messages[1]["error"]["code"], -32601);
    assert!(rust.messages[1].get("result").is_none());
    assert!(!rust.raw_stdout.contains("hold"));
    assert!(!rust.raw_stdout.contains("\"action\""));
}

#[test]
fn probe_refuses_coach_environment_and_production_argument() {
    let mut with_source = probe_command();
    with_source.env("TFT_SOURCE", "replay");
    let refused = drive(with_source, b"");
    assert_eq!(refused.code, Some(2), "{}", refused.stderr);
    assert!(refused.raw_stdout.is_empty(), "{}", refused.raw_stdout);
    assert!(refused.stderr.contains("từ chối"));

    let mut with_arg = probe_command();
    with_arg.arg("--production");
    let refused_arg = drive(with_arg, b"");
    assert_eq!(refused_arg.code, Some(2), "{}", refused_arg.stderr);
    assert!(refused_arg.raw_stdout.is_empty());
    assert!(refused_arg.stderr.contains("từ chối"));
}
