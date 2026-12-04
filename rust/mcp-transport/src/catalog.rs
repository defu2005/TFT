//! Điểm nối hẹp cho engine Rust ở mốc sau: transport hỏi danh mục, không gọi tool.

use serde::Serialize;
use serde_json::{json, Value};

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct ToolDescriptor {
    pub name: String,
    pub title: String,
    pub description: String,
    #[serde(rename = "inputSchema")]
    pub input_schema: Value,
}

pub trait ToolCatalog {
    fn tools(&self) -> Vec<ToolDescriptor>;
}

pub fn empty_input_schema() -> Value {
    json!({"type": "object", "properties": {}})
}

/// Tên, title và mô tả đúng thứ tự `registerTool` trong `src/mcp/tools.js` khi không có hồ sơ.
/// `inputSchema` cố ý là object rỗng: schema zod, `execution` và quyết định engine không nằm ở đây.
pub struct NodeAlignedCatalog;

impl ToolCatalog for NodeAlignedCatalog {
    fn tools(&self) -> Vec<ToolDescriptor> {
        const ROWS: &[(&str, &str, &str)] = &[
            (
                "tft_status",
                "Trạng thái nguồn và bộ nhớ đệm",
                "Nguồn dữ liệu (live hay replay), lỗi gần nhất, số lần đọc, trạng thái cache. Không đọc lại nguồn.",
            ),
            (
                "tft_current_decision",
                "Quyết định hiện tại kèm lý do",
                "Quyết định mới nhất từ vòng lặp realtime, lý do bằng tiếng Việt, các ứng viên và điểm số. Đọc từ cache.",
            ),
            (
                "tft_evaluate_state",
                "Chấm điểm một trạng thái giả định",
                "Chạy engine trên trạng thái người dùng cung cấp và trả về quyết định, lý do và ứng viên. Không ghi đè cache và không ghi log.",
            ),
            (
                "tft_hit_chance",
                "Xác suất gặp tướng trong shop",
                "Xác suất có ít nhất một bản của tướng xuất hiện trong shop 5 ô. bảng tỉ lệ shop trong rules.js chưa xác minh cho Set 18.",
            ),
            (
                "tft_interest",
                "Lãi theo vàng",
                "Số lãi nhận được ở cuối vòng với số vàng cho trước, theo MAX_INTEREST trong rules.js.",
            ),
            (
                "tft_rules",
                "Dữ liệu luật và bộ tướng",
                "Bảng tỉ lệ shop, số bản trong pool, số tướng theo cost, mốc level theo stage, và tóm tắt Set 17. Bảng tỉ lệ chưa xác minh cho Set 18.",
            ),
            (
                "tft_recent_decisions",
                "Các quyết định đã ghi log gần nhất",
                "Đọc các dòng cuối của log quyết định (JSONL), mới nhất trước.",
            ),
            (
                "tft_set_target",
                "Đặt mục tiêu tướng",
                "Đặt tướng đang nhắm tới (cost, số bản còn lại, ưu tiên). Gửi null để xóa. Ảnh hưởng vòng lặp kế tiếp.",
            ),
            (
                "tft_set_line",
                "Đặt priority cho một tướng trong line",
                "Đặt priority cho tướng (theo id trong shop). priority > 0 đưa tướng vào line để engine có thể mua; null hoặc 0 để bỏ. Ảnh hưởng vòng lặp kế tiếp. Trả về toàn bộ line hiện tại.",
            ),
        ];
        ROWS.iter()
            .map(|(name, title, description)| ToolDescriptor {
                name: (*name).to_string(),
                title: (*title).to_string(),
                description: (*description).to_string(),
                input_schema: empty_input_schema(),
            })
            .collect()
    }
}
