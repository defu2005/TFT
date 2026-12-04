//! Danh mục và dispatcher chỉ đọc trên profile mặc định của Node.

use std::sync::LazyLock;

use serde::{Deserialize, Serialize};
use serde_json::{json, Map, Value};

use crate::read_only::{self, ReadOnlyTool};
use crate::recent::{self, DecisionSnapshot};
use crate::rules::RulesConfig;

#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
pub struct ToolDescriptor {
    pub name: String,
    pub title: String,
    pub description: String,
    #[serde(rename = "inputSchema")]
    pub input_schema: Value,
}

pub trait ToolCatalog {
    fn tools(&self) -> Vec<ToolDescriptor>;

    fn tools_list(&self) -> Value {
        json!({ "tools": self.tools() })
    }

    /// Trả kết quả MCP nếu tool được danh mục nhận diện.
    fn call(&self, _name: &str, _arguments: &Map<String, Value>) -> Option<Value> {
        None
    }
}

pub fn empty_input_schema() -> Value {
    json!({"type": "object", "properties": {}})
}

/// Snapshot tools/list từ entry point Node tại 013450a6, replay tổng hợp,
/// profile mặc định. Process test đối chiếu lại toàn bộ descriptor.
static NODE_TOOLS: LazyLock<Vec<Value>> = LazyLock::new(|| {
    serde_json::from_str(include_str!("node_tools.json")).expect("valid Node tool snapshot")
});

pub struct NodeAlignedCatalog;

impl NodeAlignedCatalog {
    pub fn with_rules(self, config: RulesConfig) -> impl ToolCatalog {
        self.with_offline_config(config, DecisionSnapshot::default())
    }

    pub fn with_offline_config(
        self,
        rules: RulesConfig,
        decisions: DecisionSnapshot,
    ) -> impl ToolCatalog {
        ConfiguredCatalog { rules, decisions }
    }
}

struct ConfiguredCatalog {
    rules: RulesConfig,
    decisions: DecisionSnapshot,
}

impl ToolCatalog for ConfiguredCatalog {
    fn tools(&self) -> Vec<ToolDescriptor> {
        NodeAlignedCatalog.tools()
    }

    fn tools_list(&self) -> Value {
        NodeAlignedCatalog.tools_list()
    }

    fn call(&self, name: &str, arguments: &Map<String, Value>) -> Option<Value> {
        if name == "tft_rules" {
            return Some(read_only::tool_text(self.rules.response()));
        }
        if name == recent::NAME {
            return Some(self.decisions.call(arguments));
        }
        NodeAlignedCatalog.call(name, arguments)
    }
}

impl ToolCatalog for NodeAlignedCatalog {
    fn tools(&self) -> Vec<ToolDescriptor> {
        NODE_TOOLS
            .iter()
            .map(|tool| serde_json::from_value(tool.clone()).expect("valid Node descriptor"))
            .collect()
    }

    fn tools_list(&self) -> Value {
        let mut tools = NODE_TOOLS.clone();
        for tool in &mut tools {
            let name = tool["name"].as_str().expect("Node tool name");
            if !matches!(name, "tft_rules" | recent::NAME) && ReadOnlyTool::named(name).is_none() {
                tool["_meta"] = json!({ "defu2005.github.io/supported": false });
            }
        }
        json!({ "tools": tools })
    }

    fn call(&self, name: &str, arguments: &Map<String, Value>) -> Option<Value> {
        if name == "tft_rules" {
            return Some(read_only::tool_text(RulesConfig::default().response()));
        }
        if name == recent::NAME {
            return Some(DecisionSnapshot::default().call(arguments));
        }
        if let Some(tool) = ReadOnlyTool::named(name) {
            return Some(tool.call(name, arguments));
        }
        NODE_TOOLS
            .iter()
            .any(|tool| tool["name"] == name)
            .then(|| read_only::tool_error(format!("Unsupported tool: {name}")))
    }
}
