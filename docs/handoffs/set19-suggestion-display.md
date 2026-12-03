# Hiển thị gợi ý Set 19 trong terminal

Trạng thái xong trên nhánh `codex/set19-suggestion-display`, dựa trên `1a8c1ce`.

```bash
cargo build --release --locked --manifest-path rust/shop-change/Cargo.toml
node scripts/replay-set19-hud.js --video /path/to/un33d-xp.mp4 \
  --profile scripts/hud-campaign/un33d-2946880569-game1-xp-1080p.json \
  --config src/data/fixtures/set19-live-xp/hud-config.json \
  --planning-clip --xp-pilot --stride 6 | node scripts/show-set19-suggestions.js
```

Chạy lệnh từ gốc repo. Có thể nối bất kỳ lệnh `replay-set19-hud.js` đang dùng vào cùng trình hiển thị. Chèn `tee replay.jsonl` vào giữa hai lệnh để lưu luồng gốc. Nếu chuyển stdout của trình hiển thị vào tệp, mỗi lần hiện hoặc thu hồi sẽ được ghi dưới dạng văn bản.

Terminal hiện một gợi ý đang hoạt động, gồm hành động, mục tiêu, chi phí, frame, PTS và bằng chứng. Gợi ý đổi vị trí hiện điều kiện về đối thủ cùng hai frame scout. Hàng và cột được đánh số từ 1 theo hệ tọa độ của chủ bàn. Người chơi tự quyết định và thực hiện thao tác.

`suggestionRefresh` gia hạn gợi ý đang hiện khi khớp revision và frame gốc. `invalidate` thu hồi gợi ý tương ứng. Hết hạn hoặc hết luồng cũng xóa gợi ý. Khi lưu luồng rồi đọc lại từ tệp, các bản ghi chạy theo tốc độ đọc của tệp.

## Đo tới lúc ghi thẻ

Khi pipe trực tiếp trên cùng máy, thêm `--live-clock` để trừ thời gian truyền khỏi hạn gợi ý. Gợi ý đến sau hạn bị bỏ qua. Có thể thêm `--timings terminal.jsonl` với một tên tệp mới. Mỗi dòng ghi thời điểm Node phát gợi ý, terminal bắt đầu xử lý bản ghi và callback stdout xác nhận ghi xong thẻ. Mỗi thẻ ghi một dòng `suggestionWritten`. Lần gia hạn giữ thẻ và không ghi thêm dòng. Khi phát lại trace đã lưu, dùng chế độ mặc định.

Bộ chấm nối log terminal với trace capture bằng revision, frame, PTS và giờ phát. Kết quả đo tới lúc callback ghi stdout hoàn tất. Độ trễ render của terminal và màn hình vật lý nằm ngoài phép đo này.

Lượt Cloud phát clip Un33d qua desktop ảo, capture 25 giây ở 15 Hz và pipe vào terminal giả lập. Cả 3 gợi ý roll đều có bản ghi hoàn tất. p50/p95 từ phát sự kiện đến ghi xong thẻ là 2/3 ms, từ bắt đầu chụp đến ghi xong thẻ là 83,23/126,24 ms. Cỡ mẫu là 3 cho mỗi cặp số. Có 0 gợi ý sai ngữ cảnh hoặc sau khi capture kết thúc.

## Kiểm thử

- `npm test` đạt 272/272, gồm 5 ca mới kiểm nhãn của bốn hành động, gia hạn, thu hồi cũ, hết hạn và kết thúc luồng.
- Replay qua terminal giả lập với clip Un33d trận một 25:40–25:50, SHA-256 `629d00d628648a4ce3b2cb4eeaa2e7c00b4b178d1def286ddae52f40913c5e98`. Luồng có 11 gợi ý XP, 10 lần gia hạn và 11 lần thu hồi. Terminal hiện 11 thẻ giá 4 vàng và xóa 11 lần, rồi khôi phục màn hình terminal. Phép thử đối chiếu luồng với nội dung hiển thị.
