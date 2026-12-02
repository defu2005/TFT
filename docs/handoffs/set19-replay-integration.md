# Tích hợp replay Set 19

Nhánh tích hợp ghép benchmark `0c249f2`, đường mua XP `d08505b` và kiểm định VOD `17326dd`. Ba nhánh dùng chung mốc freshness `487185c`.

## Kiểm định mua XP từ ảnh

Chạy ở 1×, stride 6, dùng clip trận hai Un33d 1:00:30–1:00:50. File MP4 có SHA-256 `fb337f947c1fc988a475f897b92f42a8ec6728355b92a99cdcc05caabe62b3e3`, khớp fixture. Dùng profile trận hai có vùng HP hiệu chỉnh và mức dự trữ 20 vàng từ config XP.

```sh
cargo build --release --locked --manifest-path rust/shop-change/Cargo.toml
OMP_THREAD_LIMIT=1 node scripts/replay-set19-hud.js \
  --video "$UN33D_GAME2_CLIP" \
  --profile scripts/hud-campaign/un33d-2946880569-game2-1080p.json \
  --config src/data/fixtures/set19-live-xp/hud-config.json \
  --planning-clip --xp-pilot --stride 6 --rust-shop-guard > xp-1.jsonl
```

Để chấm trace, truyền `--manifest` cho lệnh `summarize` của benchmark và khai báo ca `xp` với `fixture` là `set19-live-game2`, `actions` là `["buy_xp"]`. Nhãn chỉ dùng sau khi phát xong replay. Xem cú pháp trong [bàn giao benchmark](set19-replay-benchmark.md).

Ở một lượt chạy, cả 7 giao dịch mua XP đều có gợi ý đúng giá 4 vàng còn hiệu lực khi người chơi mua. p95 ảnh đến gợi ý là 64 ms. Bộ chấm vẫn đánh dấu hồi quy vì hai gợi ý lấy từ ảnh trước giao dịch phát tại hoặc sau mốc giao dịch.

| Frame giao dịch | PTS gốc | Frame OCR cũ | Gợi ý đến so với giao dịch |
| --- | ---: | ---: | ---: |
| 536 | 3702966000 | 534 | +15 ms |
| 567 | 3703483000 | 564 | Cùng mili giây theo đồng hồ log |

Detector hiện kiểm tra thay đổi shop. Giao dịch XP có thể giữ nguyên shop, nên kết quả OCR ảnh cũ vẫn lọt trước khi mẫu HUD mới báo thay đổi. Cần xử lý trước khi duyệt đường XP về độ mới của gợi ý. Phép đo trên ảnh xác minh trận hai. Trận một vẫn cần kiểm tra trực tiếp từ video.

## Kiểm định dữ liệu và hồi quy

Hai fixture Setsuko và k3soju qua kiểm tra Draft 2020-12 trên nhánh tích hợp. Số liệu OCR của agent dữ liệu nằm trong [bàn giao holdout](set19-vod-holdout.md). Ca khẩn cần theo dõi là thẻ Kai’Sa bị nhấc ở k3soju frame 396 khiến ô có quân được đọc thành trống.

Kiểm thử trên nhánh tích hợp đạt 229 Node và 34 Python. Năm test Python Set 18 bỏ qua vì thiếu bộ ảnh. Bản Rust release build thành công.

Benchmark bốn ca cũ đều đạt trên nhánh tích hợp: mua Varus, roll 2 vàng, roll 0 vàng và detector Scarra. Báo cáo chuẩn nằm ở `/workspace/scratch/set19-integration-check/classic/`, cùng trace và tóm tắt XP ở thư mục cha.
