# Bàn giao pilot RAM mobile trên K40

- Ngày 2026-11-30. Nhánh: `codex/mobile-ram-pilot`. Mã chạy benchmark: `57dd11bb`.
- Nền: `98614281` từ `origin/codex/mobile-fixture-telemetry`, gồm RAM App Profiler và Observation V1. Worktree riêng giữ các chỉnh sửa cục bộ ở worktree gốc.
- Fixture ARM64 build qua WSL với Android NDK r27d, target API 24, `TFT_OWNED_TELEMETRY` và `liblog`. SHA-1 bộ NDK khớp giá trị công bố. [Bản phát hành NDK](https://github.com/android/ndk/wiki/Unsupported-Downloads#r27d)

## Cách đo

Redmi K40 Gaming (`ares`), ADB USB với UID 2000, RAM Snapshot Lab chạy trên Windows. Dùng `POST /api/owned` ở chế độ continuous, giới hạn worker 250 ms, 60 nhịp mỗi phiên. Kiểm tra trước khi chạy gồm 60 mẫu đủ, 60 cặp RAM/logcat khớp ở sáu trường và toàn bộ Observation V1 qua audit. Log chỉ lấy tag `TFTCoachFixture` và giữ ID thuộc phiên.

Các phân vị dùng nearest rank trên thời gian từ khi host bắt đầu capture đến khi giải mã xong stream. Thời gian này bao gồm USB/ADB và khởi chạy fixture. Ghi ZIP, thu cả lô logcat và replay offline là các bước sau.

| Nhịp | Capture đủ / lịch | Cặp khớp ở cả sáu trường | p50 / p95 / p99 capture (ms) | Thu log / replay cả lô (ms) | Dung lượng ZIP |
| --- | --- | --- | --- | --- | --- |
| 250 ms | 59/60 | 59/59 | 111,18 / 157,87 / 198,13 | 469,57 / 138,38 | 4.026.556 byte |
| 500 ms | 60/60 | 60/60 | 111,57 / 143,40 / 159,53 | 563,84 / 157,58 | 4.095.121 byte |

Ở nhịp 250 ms, lịch bỏ sequence 54 vì lượt trước quá nhịp. Pipeline chụp nối tiếp, nên quyết định lịch còn phụ thuộc thời gian ghi ZIP và khả năng lập lịch của host. Lượt 500 ms giữ đủ 60 nhịp trong lần đo này. Observation V1 audit nhận lần lượt 118 và 120 bản ghi tổng hợp. Replay lại phiên 250 ms cho kết quả giống lần đầu sau khi chuẩn hóa xuống dòng.

## Độ phủ nguồn trên K40

| Trường | Bằng chứng RAM và logcat | Kiểm chứng |
| --- | --- | --- |
| Gold, HP, level, stage, round, XP | Có hai stream và dấu vết SHA-256 tới archive hoặc log xuất | Ghép bằng ID và sequence, kiểm byte RAM theo giá trị dự kiến của fixture |
| Shop, gồm giá và các ô | Fixture gắn `unsupported` | Kiểm qua Observation V1 và báo cáo từng trường |
| Kinh tế mở rộng, board, bench, đối thủ và combat | Chưa có nguồn trong pilot | Chưa kiểm thử |

Hai stream xuất phát từ cùng fixture. Phép đo kiểm chứng độ nhất quán và độ phủ của dữ liệu tổng hợp. G0 đạt cho lát cắt replay fixture. G1 cần nguồn trận được phép và nhãn độc lập. Luồng này chưa đủ trường để cấp dữ liệu cho Decision Engine.

## Chạy lại

1. Build fixture và chạy Lab theo [hướng dẫn telemetry](../../tools/mobile-capture/ram-workbench/README.md#thử-telemetry-ram-và-log-của-fixture-trên-android). Chọn K40 đã cấp quyền ADB.
2. Chạy 15 giây ở nhịp 0,25 giây hoặc 30 giây ở nhịp 0,5 giây, giữ thời gian capture tối đa 0,25 giây. Dùng `collect-log` sau khi phiên hoàn tất rồi `replay` và `node scripts/audit-observations.js`.
3. Xem `session.json` để đối chiếu nhịp bị bỏ và thời gian capture. Dùng `fieldCoverage` của replay để đối chiếu sáu trường. Bằng chứng gốc và runner benchmark cục bộ nằm dưới `%LOCALAPPDATA%/tft-capture-evidence/mobile-ram-pilot-20261130/`.

Kiểm thử hồi quy gồm `npm test` (194 đạt) và `python3 -B -m unittest discover -s tools/mobile-capture/ram-workbench/backend` trong WSL (43 đạt). Suite WSL dùng `TFT_TEST_PROBE` và `TFT_TEST_TELEMETRY_PROBE` trỏ tới hai binary GCC native, lần lượt build mặc định và với `-DTFT_OWNED_TELEMETRY`.
