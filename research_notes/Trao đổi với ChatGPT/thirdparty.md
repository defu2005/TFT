# Công cụ trình duyệt và MCP bên thứ ba

## Công cụ nào trao đổi hai chiều với ChatGPT web?

### Takeaway

Có các cầu nối cộng đồng được thiết kế đúng cho Codex hỏi ChatGPT trên tài khoản cá nhân và nhận câu trả lời. Bằng chứng là tài liệu do tác giả công bố. Chưa chạy thử trên máy này.

### Cited Findings

- **ask-my-chatgpt** là bản thử nghiệm ưu tiên Windows. MCP cục bộ kết hợp tiện ích Chrome cài thủ công để nhập prompt trên tab ChatGPT đã đăng nhập, kiểm tra việc gửi và trả lời ngược về Codex. Tài liệu xác nhận workflow tiếp tục đúng chat theo URL đã lưu. Tiện ích có quyền tab, script và debugger. Tác giả cảnh báo điều khoản và giới hạn tài khoản. [Dự án](https://github.com/felixchenfy/ask-my-chatgpt) · [Workflow giữ đúng chat](https://github.com/felixchenfy/ask-my-chatgpt/blob/main/docs/workflows.md)
- **chatgpt-playwright-backend** là mẫu thử CLI/library/HTTP TypeScript, mở được URL riêng của chat cũ, gửi qua giao diện, đọc lượt hiển thị và chuyển văn bản trả lời bằng SSE. Tác giả cho biết không gọi endpoint ChatGPT riêng, nhưng cần phiên Chrome đã đăng nhập và quyền debug. Hỗ trợ phụ thuộc bộ định vị DOM và nhãn truy cập của trang. [Dự án](https://github.com/qayshp/chatgpt-playwright-backend)
- **codex-chatgpt-bridge** là alpha CLI/MCP hướng đến hỏi ý kiến thứ hai qua ChatGPT Project, với trình duyệt Playwright và hồ sơ riêng. Tác giả đã thử Chrome thu nhỏ trên Windows. Tài liệu nhấn mạnh sự phụ thuộc giao diện và quy định trích xuất tự động, chưa xác nhận điều khiển mọi chat cũ theo URL. [Dự án](https://github.com/RPG-478/codex-chatgpt-bridge)
- **ChatGPT Web MCP** là MCP không chính thức dùng hồ sơ trình duyệt riêng, lưu đăng nhập, gửi qua giao diện và có thể dùng endpoint nội bộ khi đọc lịch sử. [Mô tả tiếng Anh](https://github.com/Goudu666/chatgpt-web-mcp/blob/main/README.en.md)
- **ChatGPT Context MCP** nhập ngữ cảnh chat riêng vào Codex, yêu cầu bearer token và backend API riêng. Danh sách công cụ chỉ có nhập/đọc/liệt kê/xác thực. [Dự án](https://github.com/linktozk/chatgpt-context-mcp)

### Inferences

- ask-my-chatgpt sát câu hỏi nhất trong số các cầu nối đã tìm được. chatgpt-playwright-backend cung cấp bằng chứng rõ nhất về điều khiển URL chat đang tồn tại. chatgpt-context-mcp không đáp ứng trao đổi hai chiều.

### Gaps

- Chưa kiểm thử Windows, tài khoản hay phiên Chrome của người dùng. Chưa rà soát mã các dự án để bảo đảm phạm vi quyền truy cập hoặc bảo mật dữ liệu.

## Công cụ tổng quát nào điều khiển được trình duyệt trên Windows?

### Takeaway

Có Microsoft Playwright MCP và Google Chrome DevTools MCP để điều khiển trình duyệt đã đăng nhập. Công cụ browser chính thức của Codex cũng có khả năng điều khiển website nói chung.

### Cited Findings

- Microsoft có mục đăng ký Playwright MCP cho Codex. Tiện ích Playwright hỗ trợ Chrome/Edge/Chromium và truy cập tab đã đăng nhập. Kết nối mặc định có bước duyệt. [Playwright MCP](https://github.com/microsoft/playwright-mcp) · [Tài liệu tiện ích](https://github.com/microsoft/playwright/blob/main/packages/extension/README.md)
- Chrome DevTools MCP của Google có chế độ kết nối phiên Chrome 144+ đang chạy, do người dùng bật và duyệt. Quyền kết nối có thể bao gồm dữ liệu đăng nhập của toàn hồ sơ. Tool công bố hỗ trợ thao tác và snapshot. [Cấu hình Chrome DevTools MCP](https://developer.chrome.com/docs/devtools/agents/get-started/configuration/) · [Danh mục thao tác](https://github.com/ChromeDevTools/chrome-devtools-mcp/blob/main/docs/tool-reference.md)
- Tài liệu OpenAI mô tả Codex điều khiển website qua tiện ích Chrome/Edge hoặc trình duyệt tích hợp. Tiện ích hỗ trợ tab và phiên đã đăng nhập, tùy quyền website, rollout và thiết lập workspace. [Tiện ích trình duyệt](https://learn.chatgpt.com/docs/chrome-extension) · [Trình duyệt tích hợp](https://learn.chatgpt.com/docs/browser)

### Inferences

- Các công cụ tổng quát giúp điều khiển giao diện. Không suy rộng từ khả năng này thành xác nhận của nhà cung cấp rằng cơ chế hỏi và đọc tự động trên chính chatgpt.com được hỗ trợ.

### Gaps

- Chưa thử site chatgpt.com và chưa xác định với account này việc điều khiển được composer hoặc đọc câu trả lời bằng công cụ chính thức.

## Điều khoản và cách lấy ngữ cảnh có ảnh hưởng gì?

### Takeaway

Điều khoản cá nhân của OpenAI có hạn chế trực tiếp với bước tự động đọc kết quả. Với mục tiêu tiếp tục cùng một chat, chia sẻ hoặc xuất dữ liệu chỉ cung cấp nội dung đọc.

### Cited Findings

- Điều khoản sử dụng cá nhân có hiệu lực từ ngày 01/01/2026 cấm tự động trích xuất dữ liệu hoặc đầu ra bằng chương trình. Điều khoản cũng hạn chế vượt rate limit và biện pháp bảo vệ. API và dịch vụ doanh nghiệp chịu điều khoản riêng. [OpenAI Terms of Use, Using our Services](https://openai.com/policies/terms-of-use/#using-our-services)
- Với tài khoản cá nhân, ai có link chia sẻ đều xem được nội dung đã chia sẻ, các lượt mới cần cập nhật link, và tiếp tục từ link tạo bản sao riêng. Xuất dữ liệu chính thức cung cấp ZIP chứa lịch sử JSON để xem. [Chia sẻ hội thoại](https://help.openai.com/en/articles/7925741-sharing-conversations-and-scheduled-tasks-in-chatgpt) · [Xuất dữ liệu](https://help.openai.com/en/articles/7260999-exporting-your-chatgpt-history-and-data)
- OpenAI xác nhận thanh toán API tách biệt, dù Pro hoặc Business đủ điều kiện có thể nhận credit API theo chương trình. [Quyền lợi API credit](https://help.openai.com/en/articles/20001626-api-credits-benefit-for-eligible-chatgpt-subscriptions)

### Inferences

- Một cầu nối tự đọc câu trả lời ChatGPT web dù chỉ dùng giao diện thay vì endpoint riêng vẫn có điểm vướng ngay ở mô tả điều khoản. Chưa thấy ngoại lệ dành riêng cho các bridge cộng đồng; không nên coi đó là tích hợp sản xuất được hỗ trợ.
- Khi chỉ cần lấy ý kiến thứ hai, mô hình OpenAI gọi bằng API là hướng tự động hóa độc lập. Khi cần giữ đúng chat, gửi và copy thủ công vẫn giữ được lịch sử của chat đó.

### Gaps

- Chưa có nguồn cho thấy OpenAI cho phép chính thức bất kỳ bridge cộng đồng nào nêu trên.
