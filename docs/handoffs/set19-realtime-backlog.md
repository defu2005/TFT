# TFT Coach Set 19 — tích hợp replay và capture cho bản thử

Mốc tích hợp là `1a8c1ce`, gồm hai ca scout k3soju và profile về bàn mình. Bản tiếp theo xuất thêm `hud.observation` theo [schema runtime](../../schemas/tft.runtime.observation.v1.schema.json) từ cả replay và capture màn hình. Hợp đồng giữ năm ô shop, danh tính, bậc và giá riêng, ô trống đã xác nhận, trạng thái chưa đọc được, nguồn và mốc quan sát. `at` của ảnh tách khỏi `context.at` mà cổng quyết định đang dùng. Set và patch lấy từ metadata của reader. Schema không chứa hành động người chơi hoặc kết quả tương lai. [Hợp đồng trích xuất VOD](../vod-input-schema.md)

Bản ghi HUD cũ vẫn mang các trường đã có để các scorer đang dùng đọc được. `decisionDurationMs` đo thời gian gọi engine với dữ kiện đã được guard chấp nhận. Bộ chấm X11 tách thời gian chụp, detector, OCR, quyết định, phát và thu hồi. Các trường `suggestion`, `suggestionRefresh` và `invalidate` giữ vai trò khác nhau. Ca hồi quy gắn thứ tự kiểm một ảnh lặp chỉ làm mới hiệu lực, rồi shop đổi thu hồi gợi ý cũ, loại OCR gửi muộn và chỉ phát một gợi ý cho xác nhận mới.

## Kết quả hồi quy và gợi ý

Ca mua Varus, roll miễn phí và roll 2 vàng đều qua bộ chấm ở mốc `1a8c1ce` và sau hợp đồng quan sát `f4a5e5e`. Lượt sau thay đổi có lời khuyên đúng trước 1/1 mốc ở mỗi ca shop. Ca mua XP đúng trước 7/7 mốc, còn hiệu lực ở 4/7, và có 0 phát gợi ý cũ qua các mốc giao dịch. Ca shop và XP dùng chính sách replay đang có và clip gốc có hash khóa. Không dùng các kết quả này để suy ra độ trễ ở client TFT.

[Giao diện terminal](set19-suggestion-display.md) đọc trực tiếp JSONL. Nó giữ một thẻ, gia hạn trên `suggestionRefresh` mà không vẽ lại, và dọn thẻ khi thu hồi, hết hạn hoặc đóng luồng. Smoke trên trace XP của tích hợp đã đối chiếu 6 thẻ và 6 lần dọn thẻ. Đã bổ sung phép đo tới callback ghi thẻ trong [bàn giao terminal](set19-suggestion-display.md#đo-tới-lúc-ghi-thẻ).

## Capture trên desktop ảo

Phát clip roll miễn phí bằng FFplay 1× qua Xorg dummy 1920×1080, offset 6 giây. Mỗi lượt capture 25 giây ở 15 Hz, OCR stride 2. Lượt tải thêm một tiến trình CPU bận, trong Cloud giới hạn bốn CPU. Mỗi lượt có 1 gợi ý XP và 3 roll, 0 gợi ý ngoài ngữ cảnh và 0 gợi ý sau khi capture kết thúc.

| Đo | Chạy bình thường | Thêm tải |
| --- | ---: | ---: |
| Slot có ảnh / dự kiến | 363/375 | 358/375 |
| Mẫu OCR nhận được | 177 | 173 |
| Chụp p50/p95 (ms) | 10,24/30,33 | 10,67/33,74 |
| Từ nhận ảnh đến detector p50/p95 (ms) | 1,53/4,90 | 1,79/7,67 |
| OCR p50/p95 (ms) | 34,98/92,29 | 38,89/117,63 |
| Engine p50/p95 (ms) | 0/2, n = 12 | 0/2, n = 8 |
| Chụp đến phát p50/p95 (ms) | 71,39/87,84, n = 4 | 107,38/124,20, n = 4 |

Đồng hồ engine có độ phân giải 1 ms. Hai lượt thử sớm ở 20 Hz khi các worktree khác còn chạy có 141/500 và 323/500 slot ảnh; có lần chỉ phát một gợi ý XP, có lần không phát. Tải của hai lượt 20 Hz không tương đương nhau. Các số trên đo tới lúc phát sự kiện, chưa đo tới terminal hay dùng cho kết luận về Windows. Kiểm schema đạt trên 508 bản ghi HUD từ bốn lượt replay kinh tế và hai lượt capture 15 Hz.

## Chạy lại kinh tế và capture

Dùng ba video khớp checksum trong [bàn giao shop](set19-shop-freshness.md), đặt tên `buy.mp4`, `free.mp4`, `paid.mp4` ngoài Git. Hai ca XP có profile và mốc trong [bàn giao replay](set19-replay-integration.md). Với clip shop và XP, dùng Rust release, FFmpeg, Tesseract, Node và Python. Với capture cần môi trường X11 có display dành riêng và kích thước khớp profile.

```bash
set -e
cargo build --locked --release --manifest-path rust/shop-change/Cargo.toml
export OMP_THREAD_LIMIT=1
python3 scripts/benchmark-set19-shop-freshness.py run \
  --media-dir "$run/media" --output-dir "$run/economy" buy free paid
node scripts/replay-set19-hud.js --video "$run/media/free.mp4" \
  --profile scripts/hud-campaign/un33d-2946880569-game2-1080p.json \
  --config src/data/fixtures/set19-live-xp/hud-config.json --planning-clip \
  --xp-pilot --stride 6 --rust-shop-guard > "$run/xp-1.jsonl"
printf '%s\n' '{"xp":{"video":"free.mp4","profile":"un33d-2946880569-game2-1080p.json","fixture":"set19-live-game2","config":"hud-config.json","config_fixture":"set19-live-xp","actions":["buy_xp"]}}' > "$run/xp-manifest.json"
python3 scripts/benchmark-set19-shop-freshness.py summarize \
  --manifest "$run/xp-manifest.json" "$run/xp-1.jsonl"
```

[Capture X11 và bộ chấm theo từng tầng](set19-replay-readiness.md#capture-màn-hình-x11). Lượt kiểm thử dùng clip đã khóa phát trên Xorg dummy để đo đường chụp màn hình Linux. Đo trên máy chơi cần một phiên capture từ client thực, bằng profile đúng patch, độ phân giải và HUD. Mỗi ca ghi ảnh/trace của giao dịch và mốc người chơi thực hiện. Hiệu năng render của client và đường capture trên Windows vẫn cần kiểm tại máy đích. [Chế độ màn hình chính và lệnh Windows](set19-primary-screen-capture.md)

## Tiến độ backlog

| Task | Đã làm và phần còn cần nghiệm thu |
| --- | --- |
| 1–3 | Tích hợp replay, chấm lại shop/XP, thêm observation chung và kiểm chuỗi thu hồi khi shop đổi. |
| 4–6 | Có giao diện terminal và một lệnh tạo trace capture, log terminal và báo cáo độ trễ. Đã chạy trọn lệnh trên desktop ảo Linux. Cần profile đúng máy và một lượt Windows trong trận thật. [Lệnh chạy thử](set19-primary-screen-capture.md) |
| 7–11 | Có gói scout chạy lại, báo từng ô thiếu và kiểm transfer. Profile round 4-5 không nhận ra 5 mốc danh tính ở sân portal round 2-6, guard giữ đóng. Ca dương vẫn cần bản quay đủ hai bàn 28 ô và ô đích rõ sau khi về nhà. [Kiểm định scout và cách quay](../validation/set19-scout-holdout/offline-acceptance.md) |
| 12–14 | Tách dữ liệu quyết định khỏi nhãn hành động, tạo dataset pilot theo nhóm VOD và job CPU tái tạo được. Các ca tổng hợp giữ riêng. Bộ xuất ban đầu có 5 train, 3 validation, 1 test và 4 synthetic. Sau khi đối chiếu ảnh gốc, tập test có thêm 6 XP và 1 roll. Hai job chạy lại cho kết quả trùng từng byte. [Dữ liệu và job CPU](../training-data.md) |
| 15–16 | Có baseline, ranker offline và thống kê từng điều kiện đầu vào. Train có 1/4 mẫu đủ dữ kiện với mục tiêu roll cố định và 0 mẫu được engine đề xuất cả hai hành động. Test xác nhận patch và shop trên 7/7 mẫu. Với mục tiêu roll cố định, baseline khớp thao tác đã ghi ở 7/7 mẫu, mỗi mẫu chỉ có một ứng viên. Pilot chưa fit được model. [Đánh giá ranker](set19-offline-ranker.md) |
| 17 | Có bộ kiểm offline cho bán quân, đưa quân lên bàn và hai thao tác đồ trên Vayne. VOD xác nhận ca Bard chuyển ô, gắn B.F. Sword và ghép Deathblade. Fixture dựng cung cấp dữ kiện để kiểm ca dương cho các bộ kiểm. Luồng replay và capture có nhận diện lõi thử nghiệm, còn bộ ứng viên lõi được chấm offline. [Bảng độ phủ hành động](set19-action-backlog.md) |

Nhánh tích hợp chạy đạt 291 Node, 69 Python và 10 Rust. Benchmark engine hoàn thành 200.000 quyết định. Benchmark engine đo vòng lặp tổng hợp, còn số đo capture ở trên gồm chi phí nhận dạng và đồng bộ.
