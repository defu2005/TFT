//! JSON-RPC 2.0 như SDK Node đang parse: `jsonrpc` đúng `"2.0"`, `id` là chuỗi hoặc
//! số nguyên trong khoảng safe integer của JavaScript, `params` nếu có thì là object.
//! MCP không dùng batch.

use serde::Serialize;
use serde_json::{Map, Value};

pub const PARSE_ERROR: i64 = -32700;
pub const INVALID_REQUEST: i64 = -32600;
pub const METHOD_NOT_FOUND: i64 = -32601;
pub const INVALID_PARAMS: i64 = -32602;
pub const INTERNAL_ERROR: i64 = -32603;

pub(crate) const JS_MAX_SAFE_INTEGER: i64 = 9_007_199_254_740_991;

#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
#[serde(untagged)]
pub enum RequestId {
    Number(i64),
    String(String),
}

#[derive(Debug)]
pub enum Incoming {
    Request {
        id: RequestId,
        method: String,
        params: Option<Map<String, Value>>,
    },
    Notification {
        method: String,
        params: Option<Map<String, Value>>,
    },
    /// Phản hồi từ client, hoặc notification hỏng: không được trả lời.
    Silent,
}

#[derive(Debug)]
pub enum DecodeFail {
    Parse,
    Invalid { id: Option<RequestId> },
}

pub fn decode_line(line: &str) -> Result<Incoming, DecodeFail> {
    if line.trim().is_empty() {
        return Ok(Incoming::Silent);
    }
    let value: Value = serde_json::from_str(line).map_err(|_| DecodeFail::Parse)?;
    let Value::Object(mut obj) = value else {
        return Err(DecodeFail::Invalid { id: None });
    };

    let id = match obj.remove("id") {
        None => None,
        Some(raw) => Some(parse_id(&raw).ok_or(DecodeFail::Invalid { id: None })?),
    };
    let jsonrpc_ok = obj.get("jsonrpc").and_then(Value::as_str) == Some("2.0");
    obj.remove("jsonrpc");

    let method = obj.remove("method");
    let params = obj.remove("params");
    let has_result = obj.remove("result").is_some();
    let has_error = obj.remove("error").is_some();
    let extra = !obj.is_empty();

    if !jsonrpc_ok || extra || (has_result && method.is_some()) || (has_error && method.is_some()) {
        return invalid_or_silent(id, method.is_some());
    }

    if let Some(method) = method {
        let Value::String(method) = method else {
            return invalid_or_silent(id, true);
        };
        let params = match params {
            None => None,
            Some(Value::Object(map)) => Some(map),
            Some(_) => return invalid_or_silent(id, true),
        };
        return Ok(match id {
            Some(id) => Incoming::Request { id, method, params },
            None => {
                if has_result || has_error {
                    Incoming::Silent
                } else {
                    Incoming::Notification { method, params }
                }
            }
        });
    }

    if id.is_some() && (has_result || has_error) && !extra {
        return Ok(Incoming::Silent);
    }
    Err(DecodeFail::Invalid { id })
}

fn invalid_or_silent(id: Option<RequestId>, saw_method: bool) -> Result<Incoming, DecodeFail> {
    match id {
        Some(id) => Err(DecodeFail::Invalid { id: Some(id) }),
        None if saw_method => Ok(Incoming::Silent),
        None => Err(DecodeFail::Invalid { id: None }),
    }
}

fn parse_id(value: &Value) -> Option<RequestId> {
    match value {
        Value::String(text) => Some(RequestId::String(text.clone())),
        Value::Number(number) => {
            let id = number.as_i64()?;
            if !(-JS_MAX_SAFE_INTEGER..=JS_MAX_SAFE_INTEGER).contains(&id) {
                return None;
            }
            Some(RequestId::Number(id))
        }
        _ => None,
    }
}

pub fn error_message(id: Option<RequestId>, code: i64, message: &str) -> Value {
    #[derive(Serialize)]
    struct Body<'a> {
        code: i64,
        message: &'a str,
    }
    #[derive(Serialize)]
    struct Envelope<'a> {
        jsonrpc: &'a str,
        id: Option<RequestId>,
        error: Body<'a>,
    }
    serde_json::to_value(Envelope {
        jsonrpc: "2.0",
        id,
        error: Body { code, message },
    })
    .expect("error envelope")
}

pub fn result_message(id: RequestId, result: Value) -> Value {
    #[derive(Serialize)]
    struct Envelope {
        jsonrpc: &'static str,
        id: RequestId,
        result: Value,
    }
    serde_json::to_value(Envelope {
        jsonrpc: "2.0",
        id,
        result,
    })
    .expect("result envelope")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn request_id_number_and_string_round_trip() {
        let msg = decode_line(r#"{"jsonrpc":"2.0","id":0,"method":"ping"}"#).unwrap();
        match msg {
            Incoming::Request { id, method, params } => {
                assert_eq!(id, RequestId::Number(0));
                assert_eq!(method, "ping");
                assert!(params.is_none());
            }
            _ => panic!("expected request"),
        }
        let msg = decode_line(r#"{"jsonrpc":"2.0","id":"abc","method":"ping"}"#).unwrap();
        match msg {
            Incoming::Request { id, .. } => assert_eq!(id, RequestId::String("abc".into())),
            _ => panic!("expected request"),
        }
    }

    #[test]
    fn rejects_unsafe_float_and_null_ids() {
        assert!(matches!(
            decode_line(r#"{"jsonrpc":"2.0","id":1.5,"method":"ping"}"#),
            Err(DecodeFail::Invalid { id: None })
        ));
        assert!(matches!(
            decode_line(r#"{"jsonrpc":"2.0","id":null,"method":"ping"}"#),
            Err(DecodeFail::Invalid { id: None })
        ));
        assert!(matches!(
            decode_line(r#"{"jsonrpc":"2.0","id":9007199254740992,"method":"ping"}"#),
            Err(DecodeFail::Invalid { id: None })
        ));
    }

    #[test]
    fn notification_has_no_id_and_blank_line_is_silent() {
        assert!(matches!(
            decode_line(r#"{"jsonrpc":"2.0","method":"notifications/initialized"}"#),
            Ok(Incoming::Notification { .. })
        ));
        assert!(matches!(decode_line("   "), Ok(Incoming::Silent)));
        assert!(matches!(decode_line("not json"), Err(DecodeFail::Parse)));
        assert!(matches!(
            decode_line("[1]"),
            Err(DecodeFail::Invalid { id: None })
        ));
    }

    #[test]
    fn broken_notification_does_not_invent_an_id() {
        assert!(matches!(
            decode_line(r#"{"jsonrpc":"2.0","method":"notifications/initialized","extra":true}"#),
            Ok(Incoming::Silent)
        ));
    }

    #[test]
    fn error_frame_uses_null_id_for_parse_errors() {
        let value = error_message(None, PARSE_ERROR, "Parse error");
        assert_eq!(value["jsonrpc"], "2.0");
        assert!(value["id"].is_null());
        assert_eq!(value["error"]["code"], PARSE_ERROR);
        assert_eq!(value["error"]["message"], "Parse error");
        let text = serde_json::to_string(&value).unwrap();
        assert!(!text.contains('\n'));
    }
}
