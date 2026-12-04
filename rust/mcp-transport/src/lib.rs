//! Transport MCP qua stdio, bám protocol mà SDK Node `@modelcontextprotocol/sdk` 1.32.2
//! và `src/mcp/server.js` đang dùng.
//!
//! Crate này chỉ đóng khung phiên, framing và JSON-RPC. Danh mục tool đi qua
//! [`ToolCatalog`]. Không có đường gọi tool, không đọc nguồn trận, không chạy engine.
//! Binary `mcp-transport-probe` cố định danh tính probe và từ chối biến môi trường của coach.

#![forbid(unsafe_code)]

mod catalog;
mod framing;
mod message;
mod session;
mod stdio;

pub use catalog::{empty_input_schema, NodeAlignedCatalog, ToolCatalog, ToolDescriptor};
pub use framing::{Frame, FrameBuffer, FrameError, DEFAULT_MAX_BUFFER_SIZE};
pub use message::{
    error_message, RequestId, INTERNAL_ERROR, INVALID_PARAMS, INVALID_REQUEST, METHOD_NOT_FOUND,
    PARSE_ERROR,
};
pub use session::{
    ClientInfo, Phase, ServerInfo, Session, LATEST_PROTOCOL_VERSION, PROBE_SERVER_NAME,
    PROBE_SERVER_VERSION, SUPPORTED_PROTOCOL_VERSIONS,
};
pub use stdio::serve_stdio;
