# Bàn giao replay XP Set 19

- Nhánh: `codex/set19-replay-xp`
- Commit gốc: `487185c524b3bca359317eff0463c512a4a0f8d0`
- Ngày: 2026-12-03
- Trạng thái: hoàn tất logic/config/test; replay ảnh video trực tiếp chưa xác minh do không có media trong môi trường.

## Cách chạy

Replay fixture Un33d theo PTS gốc, tốc độ 1×:

```bash
node scripts/replay-set19-realtime.js \
  --input src/data/fixtures/set19-live-xp/input.json \
  --config src/data/fixtures/set19-live-xp/hud-config.json \
  --speed 1 > /tmp/set19-xp-game1.jsonl

node scripts/replay-set19-realtime.js \
  --input src/data/fixtures/set19-live-game2/input.json \
  --config src/data/fixtures/set19-live-xp/hud-config.json \
  --speed 1 > /tmp/set19-xp-game2.jsonl
```

Chạy từ video qua OCR thật khi khôi phục được MP4:

```bash
node scripts/replay-set19-hud.js --video /path/to/un33d-xp.mp4 \
  --profile scripts/hud-campaign/un33d-2946880569-1080p.json \
  --config src/data/fixtures/set19-live-xp/hud-config.json \
  --planning-clip --xp-pilot --stride 15 > xp-hud-replay.jsonl
```

`--planning-clip` là xác nhận thủ công cho góc nhìn self và pha planning của clip. Config xác nhận Set 19 patch 19.1; đọc kinh tế phải đến từ cùng frame HUD. Không có bước đọc nhãn giao dịch trước khi phát quyết định.

## Kết quả

Lệnh đo summary chạy trên fixture VOD có PTS và nhãn thủ công, không cần media. `matched` nghĩa là gợi ý còn hiệu lực đúng lúc giao dịch, đúng loại và giá 4 vàng. Các dòng `no_active_suggestion` không được tính là khớp.

| Trận / chính sách | Gợi ý XP | Nhãn mua XP có gợi ý hiệu lực | Không có gợi ý khi mua | Ghi chú |
|---|---:|---:|---:|---|
| Trận 1, mặc định 50 vàng | 5 | 5/11 | 6 | ngưỡng engine cũ |
| Trận 1, dự trữ 0/10/20/23 | 7 | 7/11 | 4 | mỗi giao dịch khớp có giá 4 vàng |
| Trận 1, dự trữ 24 | 0 | 0/11 | 11 | 8 lần abstain `no_supported_action` |
| Trận 2, mặc định 50 vàng | 4 | 4/7 | 3 | giao dịch roll miễn phí riêng: không có gợi ý XP |
| Trận 2, dự trữ 0/10/20/23/24 | 8 | 7/7 | 0 | gợi ý thứ tám hết hạn/không có giao dịch XP tiếp theo |

Các cấu hình đường cũ cũng chạy lại được: Varus phát 1 gợi ý mua và thu hồi trước giao dịch thật; roll 2 vàng phát 1 gợi ý khớp giao dịch frame 308; roll 0 vàng của trận hai được ghi riêng là giao dịch không có gợi ý XP. Xem lệnh summary trong [tài liệu replay](../set19-realtime-replay.md).

Mức dự trữ 20 vàng được giữ làm tham số thử nghiệm vì cải thiện số giao dịch khớp trong hai fixture; kết quả không đánh giá chất lượng chiến thuật và không đủ để khẳng định 20 là mức tối ưu. Mức dự trữ 23 vẫn cho 7/11 ở trận một; mức 24 chặn mọi gợi ý của đoạn này. Ở trận hai, toàn dải 0–24 tạo cùng số gợi ý. Đây là heuristic phụ thuộc trạng thái quan sát, không phải ngưỡng khuyến nghị của Riot.

Replay fixture ở tốc độ 1× giữ PTS nguyên bản. P95 `lagMs` từ ảnh lịch phát đến lần emit của engine là 6,86 ms (7 gợi ý) ở trận một và 10,00 ms (8 gợi ý) ở trận hai. Đây chỉ là độ trễ phát lại snapshot đã chú thích; không gồm decode/OCR từ ảnh và không thay cho p95 ảnh→gợi ý. Trên fixture, giao dịch XP đều giảm 4 vàng, tăng 4 XP; dữ liệu cho thấy mốc cuối lên cấp 8.

Ví dụ log tại frame 330, trận một:

```json
{"type":"suggestion","action":"xp","goldCost":4,"xpRemaining":42,"xpPurchasesToLevel":11,"goldToNextLevel":44,"goldAfterLevel":23,"levelUpReserveGold":20,"at":{"frame":330,"pts":1609533000},"mediaTimeMs":5500,"lagMs":7.50,"validUntilMediaMs":5750}
```

Gợi ý chỉ mua một lần XP; `goldAfterLevel` là vàng dự kiến nếu mua đủ 11 lần từ snapshot này tới cấp tiếp theo. Sau mỗi ảnh mới, thay đổi XP/cấp/vàng/round thu hồi hoặc tính lại gợi ý. Tooltip khiến HUD không đọc được cũng thu hồi gợi ý. Mẫu cũ phát muộn hơn PTS của HUD mới bị loại.

## Giả định, nguồn và giới hạn

- `BUY_XP_COST=4` và `XP_PER_PURCHASE=4` được tái sử dụng từ `src/data/profile.js` / `src/data/rules.js`; XP thresholds patch 19.1 trong `hud-config.json` là cấp 7: 60 và cấp 8: 68, lấy từ fixture Un33d đã đối chiếu frame. Không có bảng XP Riot client đã xác minh trong tài liệu patch của repo.
- Clip config khẳng định self-view/planning; OCR hiện xác nhận `hudDetected`, stage/round, vàng, cấp, HP, XP cùng frame, nhưng không tự phân loại góc nhìn hoặc pha.
- Đã kiểm tra `/workspace/scratch`, `/workspace/shared/downloads`, thư mục fixtures và không thấy MP4 hoặc ảnh Un33d được giữ lại. Vì vậy chưa chạy bộ đọc ảnh 1× trên trận một/hai; fixture VOD là đường đo thay thế theo yêu cầu. File JSONL đo tạm được ghi trong `/tmp`, không commit.
- Chưa xác minh replay ảnh trực tiếp, p95 OCR→gợi ý, hoặc hành vi tooltip bằng media. Test vòng đời mô phỏng đã kiểm tra đổi XP, thu hồi gợi ý và OCR PTS cũ tới trễ.
- Config Varus, roll 0 vàng và roll 2 vàng giữ nguyên. Bộ quyết định XP có config riêng `set19-live-xp/hud-config.json`.

## Xác minh

- `npm test`: 229/229 đạt, gồm ca mua/roll hiện có và test XP mới.
- `npm run bench`: 200.000 quyết định, 22,46 ms ở một lượt chạy; đây là đo smoke, không phải so sánh benchmark có kiểm soát.
- Các summary mua Varus, roll 0 vàng và roll 2 vàng đều kết thúc mã 0 sau thay đổi.
- Bước tiếp theo khi có media: chạy lệnh OCR phía trên cho cả segment trận một và trận hai; lưu fixture/log riêng; đối chiếu `pts`, số gợi ý phát trước thao tác, còn hiệu lực, bị bỏ và lý do, cùng p95 ảnh→gợi ý.
