# Bàn giao lát 3 Set 19

- Nhánh `codex/set19-xp-freshness`, trạng thái xong mốc #47 trong kế hoạch #17.
- Base là head của #45 trên `cursor/set19-shop-hud-roll-8967` tại `71ad8eb6102dd1ecd443caaef089337ef2c78362`.
- Commit mã `93937b7b62b516fcda5818fbffb39bb72307d747`. Node là bản đối chứng cho quyết định. Oracle tích hợp là `64af37199ddce6e07b6d2dba0e2464a7d234e464`.

## Phạm vi

- `f4ec013d`, `0a1220df`, `dedf3ac4` và `63da7189` đưa nhận diện ô trống, bench còn chỗ và offer có giá vào đường mua. Ô bị che hoặc chưa đọc được giữ giá trị `null`.
- `487185c5`, `6c63667c` và `844752c5` thêm tiến độ theo PTS và giữ OCR khi detector chưa theo kịp hoặc còn nghi ngờ shop thay đổi. Bằng chứng bench hoặc kinh tế đổi có thể thu hồi gợi ý trước TTL. Wrapper Python suy ra bit pending của binary #45 từ crop khi shop đang hiện, theo ngưỡng và ngoại lệ nhấc thẻ của detector. Binary tiếp tục xác nhận version, che và mở shop.
- `d08505b0` và `14549df3` đưa XP reserve và replay mua, roll, XP theo thứ tự cấu hình vào Node. TTL mặc định là 250 ms tính từ ảnh nguồn. Planning window cấu hình có thể rút ngắn TTL.
- Chế độ mua qua CLI tự bật đồng bộ detector để kiểm tra bench theo frame, giống phần mua trong replay kết hợp. Roll mặc định tiếp tục chạy OCR Python và nhận cờ `--rust-shop-guard` như #45.
- Đối chiếu từng patch với commit nguồn. `src/replay/realtimeReplay.js` trùng oracle. Giữ các blob schema #32, fixture có sẵn và mã native. Dùng profile và clip tổng hợp cho hồi quy mới. Các merge `4a6bdf9a`, `b7e2c324` và phần causal, observation, renderer, holdout, media và VOD riêng thuộc các lát khác.

## Cấu hình replay

Dùng `scripts/replay-set19-hud.js` với `--video`, `--profile`, `--config` và xác nhận `--planning-clip` cho đoạn self-view trong pha chuẩn bị.

- Mua cần `purchaseMode: "visible_bench"`, một ưu tiên mua, crop `bench_empty` và một offer quan sát được cả tướng lẫn giá.
- Dùng `--xp-pilot` với config không có target mua hoặc roll và profile có crop `xp`. Dùng `--level-up-reserve-gold 20` hoặc đặt `levelUpReserveGold` trong config khi cần giữ 20 vàng sau khi đủ XP lên cấp.
- Dùng `--combined-pilot` với config chứa `actionOrder` gồm `buy`, `roll`, `xp` mỗi mục một lần và ba config cùng patch. Mỗi config con có thể là object hoặc một đường dẫn tương đối với file config kết hợp. Có thể xác nhận planning bằng `planningWindows` chứa các khoảng PTS dạng `{ "startPts": ..., "endPts": ... }` với đầu khoảng bao gồm và cuối khoảng loại trừ. Các chế độ này dùng detector đã build bằng lệnh Cargo bên dưới.

## Kiểm thử

Node v24.22.3, Python 3.12.14, Pillow 13.0.0, FFmpeg 7.1.5, Tesseract 5.5.0 và Rust 1.83.0. Cài Node bằng `npm ci --ignore-scripts --cache /workspace/work/npm-cache`.

| Phiên bản | Lệnh | Kết quả |
| --- | --- | --- |
| Base `71ad8eb6` | `npm test` | 221 đạt |
| `93937b7b` | `npm test` | 239 đạt |
| `93937b7b` | `npm run bench` | 200.000 quyết định trong 23,27 ms |
| `93937b7b` | `cargo build --release --locked --manifest-path rust/shop-change/Cargo.toml` | Build detector sẵn có thành công |
| `93937b7b` | `cargo test --locked --manifest-path rust/shop-change/Cargo.toml` | 10 đạt |
| `93937b7b` | `PYTHONPATH=scripts python3 -m unittest -v test_set19_replay_sync test_set19_hud test_hud_ocr` | 24 đạt, 5 bỏ qua vì thiếu `TFT_SET18_ART_ZIP` |

Ca tổng hợp Node xác minh mua → XP → roll cùng bộ đồng bộ và quỹ dự phòng. Smoke test CLI qua FFmpeg, OCR và detector trên clip tổng hợp có PTS bắt đầu ở 2000, 25 frame. Lệnh `node scripts/replay-set19-hud.js --video shop.mkv --profile profile.json --config combined.json --combined-pilot --level-up-reserve-gold 20 --stride 5` cho 5 bản ghi HUD, 5 abstain vì ảnh tổng hợp thiếu số liệu HUD, 1 thay đổi kinh tế và 3 thay đổi bench. Chưa chấm nhãn tay.

## Phụ thuộc #23

Cả 5 ca trong `eff092d8a81c60511b30b20318c851ad5e9eeede` vẫn mắc điều kiện chung thiếu `scripts/show-set19-suggestions.js` (`4954e9e3`). Hàm nạp test còn import `src/replay/runtimeObservation.js` (`f4a5e5e5`). Số ca lấy từ điều kiện trong file của #23.

1. Refresh cùng PTS còn cần `suggestionRefresh` và TTL renderer (`6bb80d63`).
2. Scout còn cần `autoContext` và kiểm tra trước khi mở lại từ lát causal đến `e8ffc387`.
3. Replay đã loại OCR chờ trước khi thu hồi gợi ý lúc kết thúc luồng. Nửa sau kiểm renderer.
4. Replay đã giữ PTS ảnh và ghi `freshnessWaitMs`. Ca tích hợp còn cần observation tách ảnh khỏi context và refresh cùng revision.
5. Thân ca replay tổng hợp đã có đường chạy Node. Ca #23 vẫn cần hai điều kiện chung.
