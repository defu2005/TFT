//! Probe stdio cho transport MCP. Không phải `tft-coach` và không có cờ để giả dạng server đó.

#![forbid(unsafe_code)]

use std::io::{self, IsTerminal};
use std::path::PathBuf;
use std::process::ExitCode;

use mcp_transport::{serve_stdio, DecisionSnapshot, NodeAlignedCatalog, RulesConfig, ServerInfo};

const SOURCE_ENV: &[&str] = &[
    "TFT_SOURCE",
    "TFT_REPLAY",
    "TFT_CAPTURE",
    "TFT_PROFILE_FILE",
    "TFT_PATCH",
    "TFT_RULES",
    "TFT_SET_FILE",
    "TFT_AUTO_LINE",
];

fn main() -> ExitCode {
    if let Some(reason) = production_guard() {
        eprintln!("tft-mcp-transport-probe: từ chối khởi động ({reason}). Probe không đọc nguồn trận và không chạy thay tft-coach.");
        return ExitCode::from(2);
    }
    let (rules, decisions) = match offline_config() {
        Ok(config) => config,
        Err(error) => {
            eprintln!("tft-mcp-transport-probe: {error}");
            return ExitCode::from(1);
        }
    };
    // Banner chỉ trên stderr. Stdout thuộc protocol.
    eprintln!(
        "tft-mcp-transport-probe: không phải tft-coach. MCP stdio với các tool chỉ đọc offline. Không đọc nguồn trận và không gọi engine."
    );
    if io::stdin().is_terminal() {
        eprintln!("tft-mcp-transport-probe: stdin là terminal, không có phiên MCP. Thoát.");
        return ExitCode::from(2);
    }
    match serve_stdio(
        NodeAlignedCatalog.with_offline_config(rules, decisions),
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
    for arg in std::env::args_os().skip(1) {
        let arg = arg.to_string_lossy();
        if arg == "--production" || arg.contains("tft-coach") {
            return Some(format!("đối số {arg}"));
        }
    }
    None
}

fn offline_config() -> Result<(RulesConfig, DecisionSnapshot), String> {
    let mut args = std::env::args_os().skip(1);
    let (mut flags, mut patch, mut profile, mut roster, mut log) = (None, None, None, None, None);
    while let Some(option) = args.next() {
        let option = option.to_str().ok_or("tên tùy chọn phải là UTF-8")?;
        let slot = match option {
            "--rules" => &mut flags,
            "--patch" => &mut patch,
            "--profile" => &mut profile,
            "--set17-file" => &mut roster,
            "--decision-log" => &mut log,
            _ => return Err(format!("tùy chọn không rõ: {option}")),
        };
        if slot.is_some() {
            return Err(format!("tùy chọn bị lặp: {option}"));
        }
        *slot = Some(
            args.next()
                .filter(|value| !value.to_string_lossy().starts_with("--"))
                .ok_or_else(|| format!("{option} cần một giá trị"))?,
        );
    }
    let utf8 = |value: std::ffi::OsString| {
        value
            .into_string()
            .map_err(|_| "giá trị rules hoặc patch phải là UTF-8")
    };
    let flags = flags.map(utf8).transpose()?;
    let patch = patch.map(utf8).transpose()?;
    let profile = profile.map(PathBuf::from);
    let rules = RulesConfig::load(
        flags.as_deref(),
        profile.as_deref(),
        patch.as_deref(),
        roster.map(PathBuf::from),
    )?;
    let decisions = match log.map(PathBuf::from) {
        Some(path) => DecisionSnapshot::load(&path)
            .map_err(|error| format!("không đọc được snapshot {}: {error}", path.display()))?,
        None => DecisionSnapshot::default(),
    };
    Ok((rules, decisions))
}
