//! Probe stdio cho transport MCP. Không phải `tft-coach` và không có cờ để giả dạng server đó.

#![forbid(unsafe_code)]

use std::io::{self, IsTerminal};
use std::process::ExitCode;

use mcp_transport::{serve_stdio, NodeAlignedCatalog, ServerInfo};

const SOURCE_ENV: &[&str] = &[
    "TFT_SOURCE",
    "TFT_REPLAY",
    "TFT_CAPTURE",
    "TFT_PROFILE_FILE",
    "TFT_RULES",
    "TFT_SET_FILE",
    "TFT_AUTO_LINE",
];

fn main() -> ExitCode {
    if let Some(reason) = production_guard() {
        eprintln!("tft-mcp-transport-probe: từ chối khởi động ({reason}). Probe không đọc nguồn trận và không chạy thay tft-coach.");
        return ExitCode::from(2);
    }
    // Banner chỉ trên stderr. Stdout thuộc protocol.
    eprintln!(
        "tft-mcp-transport-probe: không phải tft-coach. Chỉ MCP stdio (initialize, notifications/initialized, ping, tools/list). Không đọc nguồn trận, không gọi engine, không thực thi tool."
    );
    if io::stdin().is_terminal() {
        eprintln!("tft-mcp-transport-probe: stdin là terminal, không có phiên MCP. Thoát.");
        return ExitCode::from(2);
    }
    match serve_stdio(
        NodeAlignedCatalog,
        ServerInfo::probe(),
        io::stdin(),
        io::stdout(),
    ) {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("tft-mcp-transport-probe: {error}");
            ExitCode::from(1)
        }
    }
}

fn production_guard() -> Option<String> {
    for name in SOURCE_ENV {
        if std::env::var_os(name).is_some() {
            return Some(format!("biến {name} đang được đặt"));
        }
    }
    for arg in std::env::args().skip(1) {
        if arg == "--production" || arg.contains("tft-coach") {
            return Some(format!("đối số {arg}"));
        }
    }
    None
}
