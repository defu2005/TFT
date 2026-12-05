# Bàn giao vòng đời router stdio thử nghiệm

- Base #77 `06a70a7745f3f52030098f6f13974b2252856e73`, xếp trên #76 `576115452e2eb9777023cd45268dd7a5dbee8163`
- Decision-core #54 `ee60172b791cfe73049050757ad1c7b9cf559079`
- Node oracle `013450a6d57ad766401660e6999fa92f99cceb42`
- Nhánh `codex/rust-mcp-stdio-lifecycle`. Draft ghi SHA head và kết quả runner.

## Hành vi trong harness

| Tình huống | Kết quả |
|---|---|
| Node đóng khi request đang chờ | Trả JSON-RPC `-32603` với `Node backend closed` một lần cho từng ID do Node xử lý, kể cả request mới cần Node sau khi backend đóng. Bỏ frame bị cắt giữa dòng. |
| Đầy bốn slot theo phiên | Request mới có ID nhận ngay JSON-RPC `-32603` với `Test router is at its in-flight limit`. Mã dùng `ErrorCode.InternalError` trong SDK MCP. Lỗi nằm trong envelope JSON-RPC, ngoài kết quả `tools/call`. ID số và chuỗi giữ nguyên kiểu. ID từng trả lời, kể cả bị từ chối, giữ quy tắc một phản hồi mỗi phiên. Thông báo không ID vẫn chuyển tiếp. |
| Request có ID | Bắt đầu một deadline monotonic, mặc định 5 giây. Khi chuyển từ Rust sang Node, Node chỉ dùng thời gian còn lại. Nếu hết hạn trên tuyến qua Rust, trả một lỗi `Request deadline exceeded`. Với tuyến đi thẳng tới Node, trả `Node backend timed out`. Phản hồi đến muộn bị bỏ theo ID. |
| Client gửi `notifications/cancelled` | Khi request còn chờ, router dừng chờ phản hồi và hủy CLI nếu Rust đang chạy. Nếu đã chuyển sang Node, để lệnh chạy tới khi nhận phản hồi hoặc Node đóng. Slot được giữ đến lúc backend hoàn tất. Không có phản hồi cho notification hoặc request đã hủy, kể cả khi backend trả muộn. Thông báo sai schema, ID lạ, đã xong hoặc `initialize` được bỏ qua. |
| Node còn giữ lệnh đã hủy sau deadline gốc cộng grace | Khi bật `TFT_TEST_NODE_RECOVERY_GRACE_MS`, router đóng stdin Node cũ, dừng nhận việc Node và dùng ngân sách drain để buộc dừng nếu cần. Slot của Node cũ chỉ được giải phóng khi nhận phản hồi hoặc child đóng. Các ID Node còn chờ nhận tối đa một lỗi nếu chưa có phản hồi. Tuyến Rust vẫn dùng deadline gốc. |
| Khởi tạo lại sau phục hồi | Sau khi PID cũ đóng, client gửi `initialize` với ID mới. Router chỉ mở tuyến Node khi nhận kết quả `initialize` hợp lệ và `notifications/initialized` trong deadline khởi tạo. Thiếu xác nhận, gặp lỗi, timeout, EOF hoặc shutdown đều dọn child. Có thể thử lại với ID mới sau khi child lỗi đóng. Router không phát lại request cũ. |
| CLI thoát lỗi hoặc treo | Nếu CLI đóng khi còn ngân sách và phiên còn mở, chuyển nguyên request một lần sang Node. Khi hết hạn, hủy CLI bằng `SIGKILL` và không mở fallback. Router đợi child đóng khi kết thúc phiên. |
| Client đóng stdin khi còn request | Giữ stdout mở và cho request một cửa sổ drain tối đa 5 giây mặc định. Hết hạn trả `Router input closed before response` cho các ID còn chờ, hủy CLI, dừng Node và đợi đóng cả hai child. |
| Kênh stdout báo lỗi | Ngừng gửi frame, hủy công việc còn chờ và dọn child. |
| Router nhận SIGTERM hoặc SIGINT | Ngừng nhận request ngay. Hủy CLI, dừng Node và đợi cả hai child đóng. Stdout còn mở thì trả một lỗi `-32603` cho mỗi ID còn chờ. Mã thoát lần lượt là 143 và 130. |

Fixture stub chạy trong child thật trên hai OS. Test đợi tín hiệu stub đã nhận request và ghi PID trước khi ngắt phiên. Sau khi router thoát, test kiểm tra PID của các child liên quan đã biến mất. Ca timeout Node gửi lại phản hồi muộn để khóa việc bỏ frame trùng. Các test adapter, router happy path và Node oracle thật của #77 tiếp tục chạy.

Gửi burst 12 `tools/call` trên `010a42f8812f8829eabad1ecc9e15158b36da7b0` ghi nhận sáu PID CLI còn sống và sáu lệnh đang chờ trong một child Node. Với giới hạn bốn slot, cùng burst giữ hai PID CLI và hai lệnh Node, từ chối tám ID còn lại. Mỗi request đã nhận giữ đúng một slot qua fallback. Request hết hạn vẫn giữ slot đến khi CLI đóng, Node trả lời hoặc Node đóng. Có thể từ chối lệnh mới khi Node vẫn giữ đủ bốn slot đã timeout. EOF và shutdown dựa trên các phản hồi còn chờ và vẫn dọn backend theo giới hạn drain. Harness từ chối ngay khi đầy nên không có thời gian xếp hàng. Giới hạn này kiểm số yêu cầu đang xử lý. Bộ nhớ lịch sử ID vẫn tăng theo số ID khác nhau trong phiên.

Probe Node ghim với SDK 1.32.2 gửi các ID `7`, `"7"`, `0`, `""` trong cùng lượt và hủy `7`, `0`, `""`. Node bỏ phản hồi cho `7` và vẫn trả `"7"`, `0`, `""`. `_oncancel` kiểm truthiness của `requestId`, còn wire schema cho phép cả `0` và `""`. Harness khớp theo kiểu và giá trị nên xử lý được hai ID này. Marker trên head `006fa5a495f45cc4e1fb3ba1cc8baea48b102b8c` cho thấy cả ba ca stub đưa notification sang Node. Sau sửa, stub kiểm CLI đóng trước EOF, không fallback do hủy, lệnh Node khác vẫn trả, slot vẫn đầy khi Node còn giữ lệnh đã hủy, phản hồi muộn giải phóng slot, và EOF đóng Node khi lệnh bị hủy chưa trả. [MCP cancellation 2025-11-25](https://modelcontextprotocol.io/specification/2025-11-25/basic/utilities/cancellation)

Adapter Rust đợi child đóng sau abort. Node SDK có thể bỏ reply khi abort controller được kích hoạt, nhưng handler `tft_evaluate_state` không đọc `signal`, và stdio không có xác nhận lệnh thực sự dừng. Harness xử lý hủy tại router. Probe bật grace và drain 400 ms, gồm late reply sau deadline vẫn dùng cùng PID, bốn slot còn bị giữ khi Node cũ đang đóng, PID mới chỉ nhận việc sau handshake, Node còn chờ nhận một lỗi và Rust giữ deadline, lỗi khởi tạo rồi thử lại, thiếu xác nhận khởi tạo, timeout, EOF và SIGTERM. Khi biến grace vắng mặt, cơ chế tự thu hồi tắt. Cấu hình này dành cho probe. Cutover còn cần hợp đồng reconnect với client và cách báo gián đoạn khi phải đóng Node dùng chung. Phiên bản harness chỉ xử lý notification hướng client → router cho request thường. Task cancellation nằm ngoài lát.

Probe deadline đợi `trace-waiting`, thả CLI bằng `trace-release` và đợi `node-held-evaluate` trước khi đo phần ngân sách còn lại. Trên `b20d1021fb0b81aaddee051c13f1f87572d7587f`, request có ngân sách 2.400 ms mất 3.924 ms, trong đó Node đợi 2.392 ms. Sau sửa, một lượt Linux đo 2.408 ms, trong đó Node đợi 891 ms. Probe thả phản hồi Node sau timeout và kiểm mỗi ID chỉ có một frame. Ca CLI treo với ngân sách 1.500 ms kiểm thời gian kết thúc, PID CLI và sự vắng mặt của marker Node nhận fallback.

Regression Linux đợi marker `node-holding` và `trace.pid` trước khi gửi tín hiệu chỉ tới PID router. Trên head trước bản sửa tín hiệu, SIGTERM làm router thoát trong khi PID CLI còn sống. Sau sửa, cả SIGTERM và SIGINT trả đúng một frame lỗi mỗi ID, không mở fallback mới và dọn đủ hai PID trước khi thoát. Windows chạy sáu ca lifecycle chung, gồm deadline, EOF và dọn child. Hai ca POSIX được skip có lý do vì gửi tín hiệu tới PID trên Windows không đi qua handler POSIX như Linux.

Dispatcher và production giữ nguyên. Giá trị bốn slot áp dụng cho harness. Production còn cần chốt giao diện tạo và hủy backend, ngân sách deadline/EOF, giới hạn admission và mã lỗi phân biệt backend timeout, disconnect và shutdown.

## Client SDK mở phiên stdio mới

`client-reconnect.test.mjs` dùng `Client` và `StdioClientTransport` của SDK 1.32.2. Fixture gọi handler `tft_interest` thật của Node ghim rồi giữ phản hồi cho `gold: 71` và `gold: 82`. Hủy lệnh đầu để kích hoạt phục hồi. Lệnh thứ hai đã tính xong ở Node cũ, nhưng phía client nhận `-32603 Node backend closed` và ghi trạng thái `unknown`. Test khóa admission trong khi đóng stream cũ và mở stream mới, xác minh SDK thương lượng `2025-11-25` rồi gửi `notifications/initialized`, sau đó chạy `ping` và lệnh mới `tft_interest(gold: 34)`. Chỉ lệnh mới xuất hiện ở Node mới. Transcript theo từng stream và log oracle kiểm cả lần gửi lẫn số lần chạy handler.

SDK không tự đóng transport chỉ vì Node con của router mất. Ca này kiểm chính sách đóng và mở lại do client test điều khiển. `.mcp.json` vẫn chỉ khai báo server. Host thực tế chưa được kiểm về nhận gián đoạn, chặn lệnh, reconnect và xử lý kết quả chưa rõ trước cutover.

## Tái lập

### Probe `tft_hit_chance` Set 19/19.1

Ca này dùng Git và Node 24.22.3 trên Linux hoặc Windows. Dùng hai checkout có dependency từ lockfile. Checkout ứng viên chạy test. Checkout oracle ở `013450a6d57ad766401660e6999fa92f99cceb42` chạy Node. Repo chứa fixture có thể là một trong hai checkout hoặc repo riêng. Lấy object qua `git fetch --no-tags origin refs/pull/62/head` nếu cần và xác minh ref là `0653c8c5f146bc27dc33bb01f7c95acaa72ba8a7`. Khi chạy, test đọc Git object cục bộ, dùng `TFT_SOURCE=replay` và ghi tệp vào thư mục tạm của OS.

Test xác minh blob `496b07eaba43a127962cf14d513c97129b604084` và trích nguyên byte `[11402, 12085)` của `.config.profile`. SHA-256 là `ac36f6a8b423cae5e84658390752eceb25ae19299e16c23232da5847de617a72`. Fixture expected khóa bốn frame theo ID, gồm descriptor Set 19/19.1, `hitChance: 0.038` cho level 8 cost 4 và lỗi cost 6. Router custom chạy oracle đã ghim. Test mặc định và profile #75 vẫn chạy riêng trong cùng nhóm lệnh. Nhóm hai ca này không cần dựng CLI decision-core. Nếu `TFT_TEST_SET19_SOURCE` chưa đặt, ca Set 19 báo skip với lý do.

Linux, từ gốc checkout ứng viên:

```sh
export TFT_TEST_SET19_SOURCE=/path/to/repo-with-pr-62
export TFT_TEST_NODE_ORACLE_ROOT=/path/to/pinned-node-checkout
node --test --test-name-pattern='hit chance keeps Node|Set 19 hit chance' rust/mcp-transport/tests/evaluate_oracle/router.test.mjs
```

PowerShell, từ gốc checkout ứng viên:

```powershell
$env:TFT_TEST_SET19_SOURCE = (Resolve-Path 'C:\path\to\repo-with-pr-62').Path
$env:TFT_TEST_NODE_ORACLE_ROOT = (Resolve-Path 'C:\path\to\pinned-node-checkout').Path
node --test --test-name-pattern 'hit chance keeps Node|Set 19 hit chance' rust/mcp-transport/tests/evaluate_oracle/router.test.mjs
```

### Lifecycle và parity

Dựng CLI ghim theo [handoff #76](codex-rust-mcp-evaluate-adapter-harness.md). Chạy từ gốc repo đã cài `npm ci`. Suite lifecycle dùng stub Node nên có thể chạy riêng trước khi dựng CLI.

```sh
node --test rust/mcp-transport/tests/evaluate_oracle/client-reconnect.test.mjs
node --test --test-name-pattern='Node recovery' rust/mcp-transport/tests/evaluate_oracle/router-lifecycle.test.mjs
node --test --test-name-pattern='(cancellation|cancelled call)' rust/mcp-transport/tests/evaluate_oracle/router-lifecycle.test.mjs
node --test --test-name-pattern='(tools/call burst|expired Node calls)' rust/mcp-transport/tests/evaluate_oracle/router-lifecycle.test.mjs
node --test --test-name-pattern='(fallback gets only|hung Rust CLI)' rust/mcp-transport/tests/evaluate_oracle/router-lifecycle.test.mjs
node --test rust/mcp-transport/tests/evaluate_oracle/router-lifecycle.test.mjs
TFT_EVALUATE_TRACE_BIN="$binary" node --test rust/mcp-transport/tests/evaluate_oracle/adapter.test.mjs rust/mcp-transport/tests/evaluate_oracle/router.test.mjs rust/mcp-transport/tests/evaluate_oracle/router-lifecycle.test.mjs
cargo +1.83.0 test --locked --manifest-path rust/mcp-transport/Cargo.toml --lib --bins
cargo +1.83.0 test --locked --manifest-path rust/mcp-transport/Cargo.toml --test process_parity
```
