//! Vòng đời phiên MCP trên một kết nối stdio.
//!
//! Phase được ghi lại để engine sau này đọc. Mặc định không chặn request trước
//! `notifications/initialized`, vì stdio của SDK Node 1.32.2 cũng không chặn
//! (khác transport HTTP của cùng SDK). Bật [`Session::require_acknowledged`] khi
//! engine muốn cửa chặt hơn.

use serde_json::{json, Map, Value};

use crate::catalog::ToolCatalog;
use crate::message::{
    decode_line, error_message, result_message, DecodeFail, Incoming, RequestId, INVALID_PARAMS,
    INVALID_REQUEST, METHOD_NOT_FOUND, PARSE_ERROR,
};
use crate::read_only::tool_error;

/// Phiên bản mới nhất mà SDK 1.32.2 (`LATEST_PROTOCOL_VERSION`) trả khi client hỏi bản không hỗ trợ.
pub const LATEST_PROTOCOL_VERSION: &str = "2025-11-25";

/// Đúng `SUPPORTED_PROTOCOL_VERSIONS` trong `@modelcontextprotocol/sdk` 1.32.2.
pub const SUPPORTED_PROTOCOL_VERSIONS: &[&str] = &[
    LATEST_PROTOCOL_VERSION,
    "2025-06-18",
    "2025-03-26",
    "2024-11-05",
    "2024-10-07",
];

pub const PROBE_SERVER_NAME: &str = "tft-mcp-transport-probe";
pub const PROBE_SERVER_VERSION: &str = "0.1.0";

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Phase {
    /// Đã nối, chưa có `initialize` hợp lệ.
    Connected,
    /// Đã trả lời `initialize`, chưa thấy `notifications/initialized`.
    InitializeResponded,
    /// Đã nhận `notifications/initialized` sau initialize.
    Acknowledged,
    /// Stdin đã đóng.
    Closed,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ServerInfo {
    pub name: String,
    pub version: String,
}

impl ServerInfo {
    pub fn probe() -> Self {
        Self {
            name: PROBE_SERVER_NAME.to_string(),
            version: PROBE_SERVER_VERSION.to_string(),
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ClientInfo {
    pub name: String,
    pub version: String,
    pub requested_protocol: String,
}

pub struct Session<C> {
    catalog: C,
    info: ServerInfo,
    phase: Phase,
    require_ready: bool,
    negotiated: Option<String>,
    client: Option<ClientInfo>,
}

impl<C: ToolCatalog> Session<C> {
    pub fn new(catalog: C, info: ServerInfo) -> Self {
        Self {
            catalog,
            info,
            phase: Phase::Connected,
            require_ready: false,
            negotiated: None,
            client: None,
        }
    }

    /// Khi bật, request khác `initialize` và `ping` bị từ chối cho tới `notifications/initialized`.
    pub fn require_acknowledged(mut self, enabled: bool) -> Self {
        self.require_ready = enabled;
        self
    }

    pub fn phase(&self) -> Phase {
        self.phase
    }

    pub fn negotiated_protocol(&self) -> Option<&str> {
        self.negotiated.as_deref()
    }

    pub fn client_info(&self) -> Option<&ClientInfo> {
        self.client.as_ref()
    }

    pub fn handle_line(&mut self, line: &str) -> Vec<Value> {
        if self.phase == Phase::Closed {
            return Vec::new();
        }
        match decode_line(line) {
            Ok(Incoming::Silent) => Vec::new(),
            Ok(Incoming::Notification { method, params }) => {
                self.on_notification(&method, params.as_ref());
                Vec::new()
            }
            Ok(Incoming::Request { id, method, params }) => {
                vec![self.on_request(id, &method, params.as_ref())]
            }
            Err(DecodeFail::Parse) => vec![error_message(None, PARSE_ERROR, "Parse error")],
            Err(DecodeFail::Invalid { id }) => {
                vec![error_message(id, INVALID_REQUEST, "Invalid Request")]
            }
        }
    }

    pub fn handle_invalid_utf8(&mut self) -> Vec<Value> {
        if self.phase == Phase::Closed {
            return Vec::new();
        }
        vec![error_message(None, PARSE_ERROR, "Parse error")]
    }

    pub fn close(&mut self) {
        self.phase = Phase::Closed;
    }

    fn on_notification(&mut self, method: &str, _params: Option<&Map<String, Value>>) {
        if method == "notifications/initialized" && self.phase == Phase::InitializeResponded {
            self.phase = Phase::Acknowledged;
        }
    }

    fn on_request(
        &mut self,
        id: RequestId,
        method: &str,
        params: Option<&Map<String, Value>>,
    ) -> Value {
        if self.require_ready
            && self.phase != Phase::Acknowledged
            && method != "initialize"
            && method != "ping"
        {
            return error_message(Some(id), INVALID_REQUEST, "Server not initialized");
        }
        match method {
            "initialize" => self.initialize(id, params),
            "ping" => result_message(id, json!({})),
            "tools/list" => self.tools_list(id, params),
            "tools/call" => self.tools_call(id, params),
            _ => error_message(Some(id), METHOD_NOT_FOUND, "Method not found"),
        }
    }

    fn initialize(&mut self, id: RequestId, params: Option<&Map<String, Value>>) -> Value {
        let Some(params) = params else {
            return error_message(Some(id), INVALID_PARAMS, "Invalid params");
        };
        let Some(requested) = params.get("protocolVersion").and_then(Value::as_str) else {
            return error_message(Some(id), INVALID_PARAMS, "Invalid params");
        };
        if !params.get("capabilities").is_some_and(Value::is_object) {
            return error_message(Some(id), INVALID_PARAMS, "Invalid params");
        }
        let Some(client) = params.get("clientInfo").and_then(Value::as_object) else {
            return error_message(Some(id), INVALID_PARAMS, "Invalid params");
        };
        let Some(name) = client.get("name").and_then(Value::as_str) else {
            return error_message(Some(id), INVALID_PARAMS, "Invalid params");
        };
        let Some(version) = client.get("version").and_then(Value::as_str) else {
            return error_message(Some(id), INVALID_PARAMS, "Invalid params");
        };

        let negotiated = if SUPPORTED_PROTOCOL_VERSIONS.contains(&requested) {
            requested.to_string()
        } else {
            LATEST_PROTOCOL_VERSION.to_string()
        };
        self.negotiated = Some(negotiated.clone());
        self.client = Some(ClientInfo {
            name: name.to_string(),
            version: version.to_string(),
            requested_protocol: requested.to_string(),
        });
        if self.phase == Phase::Connected {
            self.phase = Phase::InitializeResponded;
        }

        result_message(
            id,
            json!({
                "protocolVersion": negotiated,
                "capabilities": { "tools": { "listChanged": true } },
                "serverInfo": { "name": self.info.name, "version": self.info.version }
            }),
        )
    }

    fn tools_list(&mut self, id: RequestId, params: Option<&Map<String, Value>>) -> Value {
        if let Some(params) = params {
            if let Some(cursor) = params.get("cursor") {
                if !cursor.is_string() {
                    return error_message(Some(id), INVALID_PARAMS, "Invalid params");
                }
            }
        }
        result_message(id, self.catalog.tools_list())
    }

    fn tools_call(&self, id: RequestId, params: Option<&Map<String, Value>>) -> Value {
        let Some(params) = params else {
            return error_message(Some(id), INVALID_PARAMS, "Invalid params");
        };
        let Some(name) = params.get("name").and_then(Value::as_str) else {
            return error_message(Some(id), INVALID_PARAMS, "Invalid params");
        };
        let empty = Map::new();
        let args = match params.get("arguments") {
            None => &empty,
            Some(Value::Object(args)) => args,
            _ => return error_message(Some(id), INVALID_PARAMS, "Invalid params"),
        };
        if params.contains_key("task") || params.get("_meta").is_some_and(|meta| !meta.is_object())
        {
            return error_message(Some(id), INVALID_PARAMS, "Invalid params");
        }
        let result = self
            .catalog
            .call(name, args)
            .unwrap_or_else(|| tool_error(format!("MCP error -32602: Tool {name} not found")));
        result_message(id, result)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::catalog::NodeAlignedCatalog;
    use serde_json::json;

    fn session() -> Session<NodeAlignedCatalog> {
        Session::new(NodeAlignedCatalog, ServerInfo::probe())
    }

    fn init(version: &str, id: Value) -> String {
        json!({
            "jsonrpc": "2.0",
            "id": id,
            "method": "initialize",
            "params": {
                "protocolVersion": version,
                "capabilities": {},
                "clientInfo": { "name": "probe", "version": "0.0.0" }
            }
        })
        .to_string()
    }

    #[test]
    fn lifecycle_tracks_initialized_without_blocking_tools_list() {
        let mut session = session();
        assert_eq!(session.phase(), Phase::Connected);
        let early = session.handle_line(r#"{"jsonrpc":"2.0","id":3,"method":"tools/list"}"#);
        assert_eq!(early.len(), 1);
        assert_eq!(early[0]["result"]["tools"].as_array().unwrap().len(), 9);
        assert_eq!(session.phase(), Phase::Connected);

        let ready = session.handle_line(&init("2024-10-07", json!(7)));
        assert_eq!(ready[0]["result"]["protocolVersion"], "2024-10-07");
        assert_eq!(ready[0]["id"], 7);
        assert_eq!(session.phase(), Phase::InitializeResponded);
        assert!(session
            .handle_line(r#"{"jsonrpc":"2.0","method":"notifications/initialized"}"#)
            .is_empty());
        assert_eq!(session.phase(), Phase::Acknowledged);

        let again = session.handle_line(&init("1999-01-01", json!("x")));
        assert_eq!(
            again[0]["result"]["protocolVersion"],
            LATEST_PROTOCOL_VERSION
        );
        assert_eq!(again[0]["id"], "x");
        assert_eq!(session.phase(), Phase::Acknowledged);
        assert_eq!(again[0]["result"]["serverInfo"]["name"], PROBE_SERVER_NAME);
    }

    #[test]
    fn strict_mode_rejects_tools_until_acknowledged_and_still_pings() {
        let mut session = session().require_acknowledged(true);
        let denied = session.handle_line(r#"{"jsonrpc":"2.0","id":1,"method":"tools/list"}"#);
        assert_eq!(denied[0]["error"]["code"], INVALID_REQUEST);
        assert_eq!(denied[0]["error"]["message"], "Server not initialized");
        let pong = session.handle_line(r#"{"jsonrpc":"2.0","id":"p","method":"ping"}"#);
        assert_eq!(pong[0]["result"], json!({}));
        assert_eq!(pong[0]["id"], "p");
        session.handle_line(&init(LATEST_PROTOCOL_VERSION, json!(1)));
        let still = session.handle_line(r#"{"jsonrpc":"2.0","id":2,"method":"tools/list"}"#);
        assert_eq!(still[0]["error"]["code"], INVALID_REQUEST);
        session.handle_line(r#"{"jsonrpc":"2.0","method":"notifications/initialized"}"#);
        let listed = session.handle_line(r#"{"jsonrpc":"2.0","id":3,"method":"tools/list"}"#);
        assert!(listed[0]["result"]["tools"].is_array());
    }

    #[test]
    fn standard_errors_and_unsupported_tool() {
        let mut session = session();
        let parse = session.handle_line("not json");
        assert_eq!(parse[0]["error"]["code"], PARSE_ERROR);
        assert!(parse[0]["id"].is_null());
        let invalid = session.handle_line(r#"{"foo":1}"#);
        assert_eq!(invalid[0]["error"]["code"], INVALID_REQUEST);
        let missing = session.handle_line(r#"{"jsonrpc":"2.0","id":6,"method":"no/such"}"#);
        assert_eq!(missing[0]["error"]["code"], METHOD_NOT_FOUND);
        assert_eq!(missing[0]["error"]["message"], "Method not found");
        let call = session.handle_line(
            r#"{"jsonrpc":"2.0","id":9,"method":"tools/call","params":{"name":"tft_status","arguments":{}}}"#,
        );
        assert_eq!(call[0]["result"]["isError"], true);
        assert_eq!(
            call[0]["result"]["content"][0]["text"],
            "Unsupported tool: tft_status"
        );
        let bad_init =
            session.handle_line(r#"{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}"#);
        assert_eq!(bad_init[0]["error"]["code"], INVALID_PARAMS);
        assert_eq!(session.phase(), Phase::Connected);
        let bad_cursor = session
            .handle_line(r#"{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{"cursor":1}}"#);
        assert_eq!(bad_cursor[0]["error"]["code"], INVALID_PARAMS);
    }

    #[test]
    fn eof_drops_further_lines() {
        let mut session = session();
        session.close();
        assert!(session
            .handle_line(r#"{"jsonrpc":"2.0","id":1,"method":"ping"}"#)
            .is_empty());
        assert_eq!(session.phase(), Phase::Closed);
    }

    #[test]
    fn parse_and_invalid_jsonrpc_errors_keep_session_alive() {
        let mut session = session();
        let parse_err = session.handle_line(r#"{"jsonrpc":"2.0","#);
        assert_eq!(parse_err[0]["error"]["code"], PARSE_ERROR);
        assert!(parse_err[0]["id"].is_null());

        let wrong_version = session.handle_line(r#"{"jsonrpc":"1.0","id":11,"method":"ping"}"#);
        assert_eq!(wrong_version[0]["error"]["code"], INVALID_REQUEST);
        assert_eq!(wrong_version[0]["id"], 11);

        let non_str_method = session.handle_line(r#"{"jsonrpc":"2.0","id":12,"method":42}"#);
        assert_eq!(non_str_method[0]["error"]["code"], INVALID_REQUEST);
        assert_eq!(non_str_method[0]["id"], 12);

        let pong = session.handle_line(r#"{"jsonrpc":"2.0","id":13,"method":"ping"}"#);
        assert_eq!(pong[0]["result"], json!({}));
        assert_eq!(pong[0]["id"], 13);
    }
}
