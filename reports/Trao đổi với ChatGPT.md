# Codex trao đổi với ChatGPT

Codex desktop có sẵn công cụ tìm, đọc và gửi tin vào chat hiện có. Kiểm tra trong phiên này đã **liệt kê được lịch sử ChatGPT và đọc được một lượt trong một chat**. Kết quả chỉ ghi `kind: chatgpt`, nên chưa xác định chat được đọc thuộc chế độ Chat hay Work. Tài liệu công cụ cho phép gửi tin khi người dùng ủy quyền rõ ràng cho chat đích. Bước gửi và đọc phản hồi mới trong Chat thường chưa được thử. OpenAI xác nhận Chat và Work cùng xuất hiện trong danh sách gần đây, còn Codex có lịch sử riêng. ([OpenAI Help Center](https://help.openai.com/en/articles/20001275-chatgpt-work-and-codex))

## Công cụ desktop có thể dùng lại một chat có sẵn

`list_threads` với `source: chatgpt` tìm các cuộc trò chuyện trong lịch sử của ứng dụng desktop. `read_thread` đọc lượt gần đây theo ID. Cả hai thao tác đã chạy thành công với kết quả kiểm tra được lọc bỏ tên, ID và nội dung. Theo mô tả của công cụ, `send_message_to_thread` gửi vào ID của chat và tin nhắn hiện dưới tên người dùng. Nếu mục tiêu là lấy ý kiến thứ hai trong **đúng chat thường đã có ngữ cảnh**, phép thử còn thiếu là gửi một câu được phép vào chat do người dùng chỉ định rồi kiểm tra phản hồi bằng `read_thread`. ([Ghi chú kiểm tra công cụ desktop](<../research_notes/Trao%20%C4%91%E1%BB%95i%20v%E1%BB%9Bi%20ChatGPT/native.md>))

## Các cầu nối cộng đồng phụ thuộc vào ChatGPT web

`ask-my-chatgpt` là bản thử nghiệm ưu tiên Windows. Tác giả mô tả một MCP kết hợp tiện ích Chrome để gửi, đọc phản hồi và tiếp tục cùng một chat. `chatgpt-playwright-backend` mô tả khả năng mở chat cũ theo URL, gửi và đọc qua giao diện. `codex-chatgpt-bridge` tập trung vào việc hỏi ý kiến thứ hai trong ChatGPT Projects. Ba dự án này được đánh giá theo tài liệu tác giả và chưa được cài hoặc thử trên máy này. ([ask-my-chatgpt](https://github.com/felixchenfy/ask-my-chatgpt)) ([chatgpt-playwright-backend](https://github.com/qayshp/chatgpt-playwright-backend)) ([codex-chatgpt-bridge](https://github.com/RPG-478/codex-chatgpt-bridge))

Điều khoản ChatGPT cá nhân cấm tự động trích xuất dữ liệu hoặc đầu ra. OpenAI cũng ghi rõ Computer Use không tự động hóa ChatGPT. Với Browser Use, người dùng Windows đã báo cáo Chrome hoặc Edge phát hiện tab ChatGPT nhưng bị chặn khi truy cập nội dung. ([Điều khoản sử dụng](https://openai.com/policies/terms-of-use/#using-our-services)) ([Tài liệu Computer Use](https://learn.chatgpt.com/docs/computer-use)) ([Báo cáo Browser Use](https://github.com/openai/codex/issues/59803))

## API giữ ngữ cảnh riêng cho ứng dụng

Responses API cho phép gọi GPT từ mã. Conversations API giữ trạng thái hội thoại do API quản lý. Tài liệu công khai được kiểm tra chưa có cơ chế dùng ID của một chat cá nhân trên ChatGPT để gửi tiếp vào đó. Bản thử nghiệm Sign in with ChatGPT cũng yêu cầu ứng dụng cung cấp ngữ cảnh. API phù hợp khi cần tự động hỏi GPT và có thể cung cấp ngữ cảnh cần thiết từ ứng dụng. ([Conversation state](https://developers.openai.com/api/docs/guides/conversation-state)) ([Giới hạn Sign in with ChatGPT](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations))
