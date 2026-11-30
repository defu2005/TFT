# RAM Snapshot Lab — việc chưa hoàn thành

Cập nhật 2026-11-30, base dec8aca, nhánh codex/lab-lldb-session. Không đồng nhất code, unit test/mock, build thật và nghiệm thu thiết bị. Scope là Lab độc lập, không phụ thuộc TFT. Không tự tăng quyền hoặc vượt chính sách của ứng dụng.

## Bảng trạng thái

| ID | Hạng mục | Đã có | Chưa xong / blocker |
|---|---|---|---|
| R01 | Root identity | ADB UID 0 hoặc su kiểm tra UID theo yêu cầu | Xác minh trên K40 có trình quản lý root; UID 0 không chứng minh quyền đọc app |
| R02 | Root child reader | Native helper, tối đa 4 con, 4096 byte/buffer, single/repeat V2 | NDK build và K40; host thử 6 lần trả ENOSYS, 0 byte; chưa có nghiệm thu byte |
| R03 | Root Reader ứng dụng tổng quát | Không triển khai | Không có nguồn truy cập bộ nhớ app bên ngoài được cấp phép bằng root đã được xác minh; không thay thế bằng fixture/import/profiling; không triển khai vượt quyền |
| D01 | Debug reader | run-as package allowlist, 1–8 PID, single/repeat, giới hạn 256 KiB/PID, WSL native test theo handoff | K40 có target debug được phép; nghiệm thu thực nhận, PID đổi, partial/cancel/USB recovery; không tự fallback root |
| L01 | LLDB offline | Adapter module file local | Binary LLDB thật và version tương thích; host thiếu libpython3.11.so.1.0 |
| L02 | LLDB live-session export | Python SB API exporter + viewer, PID/stop/thread/module UUID, unit tests | Chạy thật từ Android Studio/NDK LLDB trên app debug được phép; kiểm API version, core/running/reused PID, đối chiếu với console |
| L03 | LLDB live session orchestration | Không có tự động attach/detach trong Lab | Chưa hỗ trợ lifecycle debugger từ UI, đồng bộ nhiều phiên/stop; ưu tiên workflow debug chuẩn được nền tảng cấp quyền; không có raw reader qua LLDB |
| P01 | Perfetto continuous | Standard linux.process_stats, UI package, 1–60s/200–5000ms, profile report | Trace Processor thật + K40; xác minh query/schema/đơn vị/trace loss, thời gian thực, giới hạn dung lượng, lỗi thiết bị |
| P02 | Perfetto cancellation | Hủy ADB worker, deadline hữu hạn | Remote có thể còn chạy đến deadline, phân tích có thể chờ timeout; test cleanup khi kill host; không coi hủy cục bộ là xác nhận remote đã dừng |
| E01 | ELF/DWARF | Header, 128 segment, 256 section, 256 symbol, 128 CU, không theo external debug links | pyelftools thật, ARM64/stripped/malformed/core; build ID và đối chiếu readelf; DWARF line table, DIE, symbolization offline chưa triển khai đầy đủ |
| B01 | NDK build | CMake toolchain ARM64 API24+ | Cài/pin NDK, cross-build cả 3 helper, hash + file architecture, kiểm trên thiết bị; không commit binary |
| Q01 | Regression toàn Lab | Unit test theo từng nhánh, kiểm tra schema | Chạy backend suite, Node suite, Chromium, device smoke từ đúng commit cuối; chưa có kết quả toàn suite mới |

## Thứ tự triển khai và nghiệm thu

P0 — B01/Q01: build native ARM64, chạy toàn suite; ghi version, command, commit, kết quả, test bị skip. Nghiệm thu root child chỉ khi thực sự nhận byte đúng mẫu trên thiết bị; không nâng giới hạn/phạm vi để che lỗi.

P1 — D01/L02: sử dụng ứng dụng debug được cấp phép, kiểm chứng PID/lifecycle, đúng UID, quyền debug của nền tảng. Đối chiếu report module/thread UUID với console LLDB. Test sai PID, core, phiên đang chạy, thiếu API, nhiều thread/module, mất USB. Không gọi export metadata là raw capture.

P1 — P01/P02: kiểm Perfetto trên Android thật bằng trace được phép; đối chiếu counter và timestamp, phân biệt null/0, nhiều UPID, trace loss, không có mẫu; test giới hạn và cancel. Không lưu trace toàn thiết bị ngoài thời gian xử lý nếu không có yêu cầu/chấp thuận riêng.

P2 — E01/L01: kiểm file local tin cậy, so sánh ELF/DWARF/UUID với readelf và LLDB; nâng symbolization offline với giới hạn và provenance; báo rõ thiếu debug info. Kiểm file độc hại/cắt ngắn với công cụ cập nhật và môi trường giới hạn.

R03: ngoài phạm vi nhánh này. Không có nghiệm thu raw reader tổng quát; chỉ tiếp tục nguồn bộ nhớ được cấp phép thực sự. Root child, metadata, fixture, file import không thay thế tiêu chí đó.

## Kết quả của nhánh mới

6 test LLDB Python mới đạt trong môi trường local với SB API mock. 9 kiểm tra schema JavaScript trực tiếp đạt. Chưa chạy LLDB thật, K40, full suite hoặc browser end-to-end. NDK, pyelftools, Trace Processor và adb không có trong runtime kiểm tra hiện tại. Không đánh dấu R03, L03 hoàn thành. Không merge master.

Handoff liên quan: docs/handoffs/codex-ram-debug-reader.md, codex-root-access-verification.md, codex-root-child-acceptance.md, codex-lab-upstream-analysis.md, codex-lab-perfetto-elf.md.

## Regression update — 2026-11-30

Offline tool runner now drains stdout and stderr concurrently with bounded buffers (1 MiB / 64 KiB). If either limit is exceeded, terminate the local subprocess rather than wait for it to finish writing an unbounded temporary file. A 60-second timeout remains. No new capture mechanism or privilege changes.

Local run on exact updated offline_evidence.py plus existing Perfetto/ELF/LLDB test sources: 25/25 passed (18 existing tests, 7 new real subprocess transport tests). The new tests exercise both output limits, exact cap, timeout, invalid UTF-8, and nonzero exit. This is a subset, not the full backend suite. Real llvm-symbolizer and readelf version calls also passed through the runner; LLDB version call still fails with missing libpython3.11.so.1.0. No real Trace Processor/pyelftools or K40/NDK acceptance. GitHub checkout via local git is blocked by DNS in this environment.

Q01 remains open. R01/R02/R03/D01/L01/L02/L03/P01/P02/E01/B01 remain at their previous device/tool acceptance status. No arbitrary-process root reader added.

From a full checkout, run the backend and UI checks listed in the Lab README and record failures/skips rather than marking a device acceptance gate complete.
