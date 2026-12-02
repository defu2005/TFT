# Bàn giao: đọc RAM (probe-ram / find-offsets / ramSource)

- Nhánh: `master` (chưa commit; thay đổi nằm trong working tree; không commit trên master)
- Commit gần nhất: `013450a`
- Agent / người: Claude (phiên tiếp tục sau khi nén ngữ cảnh)
- Ngày: 2026-11-26
- Trạng thái: đang chạy, chưa xong. Chưa thử trên game thật. Vòng này (2026-11-26, phiên sau) đã làm thêm: float32 theo trường, `--interactive` thoát 1 khi PID sai, `ramSource` coi giá trị không phải số hữu hạn là chưa biết và coi `ts` ở tương lai là cũ, `--check` thành preflight (đếm vùng nhớ, đọc thử, trạng thái offset từng trường). Bộ kiểm thử đã mở rộng (xem bảng đo).

## Mục tiêu

Đọc gold, hp, level, stage từ `TFTClient-Win64-Shipping.exe` bằng đọc bộ nhớ chỉ đọc, ghi `captures/ram-state.json` cho `src/ingest/ramSource.js`. Trường không đọc được, ngoài khoảng, hoặc số liệu cũ là `null`, không phải số mặc định.

## Đã xong (chưa commit)

- `scripts/probe-ram.py`:
  - Kiểu ctypes tường minh; quét chunk chồng lấn, căn 4 byte theo địa chỉ tuyệt đối; lọc theo trang 4 KB; kết quả quét đầy đủ là `array('Q')`.
  - Trần 50 000 ứng viên **cho mỗi trường**; trường vượt trần không ghi file nhưng vẫn giữ trong phiên.
  - Từ chối giá trị 0 ở lượt quét đầu; bác bỏ địa chỉ khi lọc ra 0 và xóa khóa tương ứng khỏi file offset.
  - Lọc còn 1 địa chỉ: lưu `<trường>_addr`. Lọc còn 2–8 địa chỉ: lưu `<trường>_addrs`; `build_state` chỉ dùng giá trị khi mọi địa chỉ đọc được và cùng một số.
  - `build_state` trả `no-offsets` khi không có khóa offset nào, `offsets-stale` khi PID hoặc `process_create_time` không khớp.
  - `--live` khi lỗi mở tiến trình ghi `open-failed: ...` và tiếp tục vòng lặp (không thoát); `find-offsets.py` in một dòng và thoát 1 khi `PermissionError`/`psutil.Error`; `--interactive` in một dòng và thoát 1 khi PID không đọc được (đã sửa ở vòng sau, xem bên dưới).
- `scripts/find-offsets.py`: gọi lại `record_reading`; bắt lỗi quyền/tiến trình và thoát 1; cảnh báo khi vượt trần.
- `scripts/test_probe_ram.py` (mới; vòng sau lên 19 test): chạy bằng `python scripts/test_probe_ram.py -v`. Không cần game; dùng ô `c_int32` trong chính tiến trình test. Trên hệ không phải Windows bộ test bị bỏ qua.
- `src/ingest/ramSource.js`: `ts` cũ hơn 5 s hoặc thiếu thì báo `ram-state-stale` và đặt các trường về `null`; lỗi từ probe được báo là `ram-<error>` (`ram-no-offsets`, `ram-offsets-stale`, ...).
- `src/ingest/ramSource.test.js`: test stale, test coach `hold`, test `ram-no-offsets`.
- Vòng sau (2026-11-26):
  - `probe-ram.py` / `find-offsets.py`: `--float-fields hp,level` chọn float32 cho trường; ghi `<trường>_enc`; `build_state` giải mã theo kiểu đó (float32 chỉ nhận số nguyên). Đổi kiểu giữa chừng thì quét lại trường đó. Ứng viên lưu dạng `{"enc", "addrs"}`.
  - `--interactive` khi PID không mở/đọc được: in đúng một dòng (stderr), thoát 1 (khớp `find-offsets.py`). `find-offsets.py` thoát 1 khi chưa có game. Tham số sai (`--float-fields`) thoát 2.
  - `ramSource.js`: giá trị không phải số hữu hạn (chuỗi, `true`, mảng, NaN) là `null`; `ts` lệch quá 5 s về phía tương lai cũng là `ram-state-stale`. Lưu ý: số trong file dạng chuỗi (`"48"`) nay không còn được chấp nhận; probe luôn ghi số.
  - `scripts/test_probe_ram.py`: 25 test (thêm float32 trên ô thật, đổi kiểu, `--float-fields`, thoát 1 khi sai PID, `--check`).
  - `--check` (preflight, chỉ đọc): đếm vùng quét được và tổng MB (`is_scan_region`, dùng chung với `scan_value`), đọc thử tối đa 8 vùng đầu (chỉ báo "bị chặn" khi tất cả đều lỗi), rồi in trạng thái từng trường (chưa khóa / khóa n địa chỉ, kiểu, giá trị hiện đọc). Thoát 0 khi sẵn sàng (kể cả chưa có offset, khi đó in "Sẵn sàng để quét"); thoát 1 khi không mở được tiến trình, không có vùng RW, không đọc được, offset cũ, hoặc trường đã khóa sẽ là null (không đọc được / không đồng ý / ngoài khoảng). Quy tắc null giống `build_state`.
  - Chưa làm: ghi loại vùng nhớ (`VirtualQueryEx`) cho từng địa chỉ; quét đường con trỏ (pointer path).
- `docs/network-and-ram-layer.md`: mục 3 đã cập nhật cho `_addrs`, `no-offsets`, và bước `scripts/test_probe_ram.py`.

## Kết quả đo

Đã đo lại trên code hiện tại trừ khi ghi chú nói khác.

| Thứ đo | Phiên bản | Lệnh | Số mẫu | Kết quả | Ghi chú |
|---|---|---|---|---|---|
| Node test | `013450a` + thay đổi chưa commit | `npm test` | 185 test | 185 đạt, 0 lỗi | Dữ liệu tổng hợp |
| Python test | như trên | `python scripts/test_probe_ram.py -v` | 12 test | 12 đạt | Gồm đồng ý/không đồng ý với 2 ô trong tiến trình test, cap theo trường |
| Cú pháp | như trên | `python -m py_compile scripts/probe-ram.py scripts/find-offsets.py` | 2 file | Đạt | |
| Interactive, tiến trình giả | như trên | `dummy3.py` + `probe-ram.py --interactive --pid <dummy>`, giá trị 37→41→52 | 1 trường | 85 → 2 địa chỉ; lưu `gold_addrs` | Dummy cho 2 địa chỉ cùng theo giá trị; trường hợp "chưa chốt" |
| Live, tiến trình giả | như trên | `--live` với `gold_addrs`, giá trị 13 rồi 88 | 2 mẫu | Đọc đúng 13 và 88 | Hai địa chỉ đồng ý |
| Live, sai PID | như trên | `--live --pid 1` | 1 | `open-failed`, trường null | |
| Live, thiếu offset | như trên | `--live` không có file offset | 1 | `no-offsets`, trường null | |
| Find-offsets, exit code | như trên | `find-offsets.py --gold 52 --pid <dummy>` | 1 | Thoát 0; quét 109 địa chỉ | |
| Find-offsets, PID sai | như trên | `find-offsets.py --gold 5 --pid 999999` | 1 | Một dòng, thoát 1 | |
| Interactive, PID sai | `013450a` + vòng sau | `probe-ram.py --interactive --pid 999999` | 1 | Một dòng, thoát 1 | Đã sửa; kiểm thử `InteractiveExitCodeTests` |
| Python test, vòng sau | như trên | `python scripts/test_probe_ram.py -v` | 25 test | 25 đạt | Thêm float32 (ô thật, scan và lọc), đổi kiểu, `--float-fields`, thoát 1, `--check` (sẵn sàng, ngoài khoảng, không đồng ý, sai PID) |
| Python test, vòng xác nhận | như trên | `python scripts/test_probe_ram.py -v` | 29 test | 29 đạt | Thêm: cổng 2 giá trị khác nhau, lý do `reasons` (ngoài khoảng, không đồng ý, chưa khóa) |
| Node test, vòng xác nhận | như trên | `npm test` | 188 test | 188 đạt | Thêm: `reasons` trong file trạng thái không lọt vào đầu ra `ramSource` |
| Preflight, không có game | như trên | `python scripts/probe-ram.py --check` | 1 | Thoát 1, một dòng "chưa chạy" | Game không chạy trên máy đo, không phải kết quả đọc RAM thật |
| Preflight, sai PID, cp1252 | như trên | `PYTHONIOENCODING=cp1252 python scripts/probe-ram.py --check --pid 999999` | 1 | Thoát 1, không có traceback | Kiểm tra lỗi mã hoá console |
| Node test, vòng sau | như trên | `npm test` | 187 test | 187 đạt, 0 lỗi | Thêm: giá trị kiểu sai là null; ts tương lai là stale |
| Out-of-range | như trên | `build_state` trên ô `c_int32` của chính tiến trình | 3 giá trị | 5000 → null; 50 → 50; 1500 → null | Đo lại |
| Stress thưa | cũ (trước `array('Q')`) | quét 50M int32, 50 ô có giá trị | 66 khớp | 0.08 s | Đo trên phiên bản trước; chưa đo lại |
| Stress dày | hiện tại | `dense2.py`: 4M int32 đều bằng 7, qua `record_reading` | 4 196 899 khớp; lọc 4 196 884 | Quét 1.16 s; lọc 0.74 s; không ghi file | Dữ liệu tổng hợp; cap theo trường đúng |

Chưa làm: quét trên `TFTClient-Win64-Shipping.exe` thật. Chưa đối chiếu với nhãn tay.

## Đang chạy

- Không có tiến trình Python nào. Dummy PID 31572 đã tắt (`taskkill`). Dummy nằm trong scratchpad, không thuộc repo.

## Yêu cầu dữ liệu

- Không có.

## Chưa xong / bị chặn

1. Trong trận: `python scripts/probe-ram.py --check`, rồi `--interactive` (nhập gold, đổi vàng, nhập lại, lặp). Nếu dừng ở 2 địa chỉ đồng ý nhưng sai, cần cách phân biệt mới (ví dụ giá trị hiếm, hoặc kiểm tra vùng nhớ từng địa chỉ).
2. Chạy `--live` và so `captures/ram-state.json` với màn hình.
3. Offset gắn với một lần chạy game. Muốn bền qua các lần chạy thì cần module base + đường dẫn con trỏ; chưa làm.
4. Mã hoá int32 hoặc float32 với game thật chưa kiểm chứng. Đã có `--float-fields` để thử float32 khi cần; cần một lần trong trận để xác định kiểu nào đúng.
5. Shop đọc từ RAM chưa thử.
6. Đã thống nhất: `--interactive` và `find-offsets.py` đều thoát 1 khi không đọc được tiến trình.
7. Ghi loại vùng nhớ và quyền (`VirtualQueryEx`) cho địa chỉ đã khóa để phân biệt "hai địa chỉ đồng ý nhưng sai": chưa làm.
8. Diễn tập hai tiến trình (ô `c_int32` trong tiến trình giả): đã làm bằng `rehearsal.py` trong scratchpad, đọc offset đã ghi sẵn (không quét). Kết quả: 1 giá trị → `unconfirmed`; 2 giá trị khác nhau → phát 200; `ramSource` đọc cùng 200 và không có khoá `reasons`; PID mới với offset cũ → `offsets-stale`; không để lại tiến trình hay `captures/ram-candidates.json`. Chưa làm: diễn tập quét thật (`--interactive` trên tiến trình giả) và `c_float`; `--candidates` và `--once` không có trong CLI.

## Quyết định đã chốt

- Không đoán giá trị mặc định cho trường không đọc được (`null`).
- Offset gắn `pid` và `process_create_time`; khác thì báo stale.
- Số liệu có `ts` cũ hơn 5 s, hoặc không có `ts`, bị coi là chưa biết.
- Không commit lên `master`. Nếu cần commit, tạo nhánh trước (xem `docs/agents/branching.md`).

## Rủi ro và giả định

- Đọc bộ nhớ tiến trình client Riot có thể trái điều khoản dịch vụ. Giấy phép trong bộ nhớ người dùng ghi là chưa xác minh.
- Giả định int32 hoặc float32 little-endian và giá trị hiển thị trùng giá trị trong bộ nhớ. Float32 chỉ nhận số nguyên; nếu game lưu số thập phân hoặc mã hoá khác thì trường đó sẽ là `null`, không phải số sai.
- Hai địa chỉ đồng ý vẫn có thể cùng sai (đã thấy trên dummy: hai địa chỉ cùng theo dõi một ô).

## Cách tiếp tục

1. `git status` và `git log -1`; kiểm tra không có tiến trình Python nào còn sống; xác nhận `captures/ram-candidates.json` không tồn tại.
2. `npm test` (188) và `python scripts/test_probe_ram.py -v` (29).
3. Đọc trước `scripts/probe-ram.py` (hàm `record_reading`, `build_state`) và `docs/network-and-ram-layer.md` mục 3.
4. Với game thật: `python scripts/probe-ram.py --check`, rồi `--interactive` theo mục 1.
