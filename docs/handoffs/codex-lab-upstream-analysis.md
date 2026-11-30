# Bàn giao tích hợp công cụ phân tích upstream

Base 565fb6e. Nhánh codex/lab-upstream-analysis. Tích hợp một CLI offline chung và viewer trong dashboard hiện có; không thêm server endpoint chạy công cụ, không thêm đường đọc RAM process bên ngoài.

## Đã triển khai

- pyelftools: adapter ELF header/section + hiện diện DWARF; optional import, chưa chạy thư viện thật.
- LLDB: module metadata file local, batch command cố định, không lldbinit, không auto script/external symbol lookup; chưa chạy thật vì binary host thiếu libpython3.11.so.1.0.
- Perfetto: fixed SQL theo package/process name, UPID, các counter memory timeline, giữ null, timestamp dạng chuỗi, 1000 dòng và cờ truncated. Trace Processor chưa cài ở host.
- NDK/CMake: cấu hình build chung các native helper hiện có (arm64-v8a/API >=24). Không sao chép code sample. Chưa cross-build vì thiếu NDK.
- Viewer đọc JSON local trong browser; không upload evidence. SHA-256 của nguồn ghi trong report, không đồng nhất với chứng minh nguồn hợp lệ.

## Kiểm thử và giới hạn

5 unit test Python offline_evidence chạy local đạt (SQL kiểm bằng SQLite trên schema giả lập; LLDB mock; không phải trace/device acceptance). 6 kiểm tra schema UI trực tiếp bằng Node đạt và node --check cho đoạn viewer. Chưa chạy toàn bộ suite repo hoặc Chromium. Host không DNS được github.com; thao tác Git qua connector. pyelftools/Trace Processor chưa có, LLDB không chạy được do shared library, NDK chưa có. Không có K40 USB trong runtime. Không cam kết tương thích phiên bản tool chưa nghiệm thu. Không thay đổi capture engine/root reader.

## Công việc tách riêng cho agent có môi trường thiết bị

A. Perfetto: cài/pin native Trace Processor; kiểm thử file trace thực được cấp phép, đối chiếu RSS/swap và timestamp với Perfetto UI, xác nhận unit và CSV null, benchmark, thêm record UI thông qua API profiling chuẩn Android và kiểm timeout/cancel. Không chuyển profile thành raw memory.

B. ELF/LLDB: cài/pin pyelftools và LLDB phù hợp; test ELF ARM64, stripped, có debug info, malformed, core local hợp lệ. Kiểm header/section với readelf và metadata với LLDB. Tích hợp DWARF/symbolization offline nếu cần. Chỉ debug app có quyền do nền tảng cấp; từ chối khi không được phép, không thay đổi chính sách truy cập.

C. NDK: build CMake trên WSL với NDK đã cài; lưu binary ngoài Git, kiểm ELF architecture/hash, chạy regression của các helper trên K40 với tiến trình được phép. Không gọi fixture là nghiệm thu app ngoài.

D. QA: chạy backend suite, Node tests, Chromium smoke viewer; malformed/truncated reports, null, USB không kết nối, schema backward compatibility. Đo và bàn giao bằng evidence thực. Root reader ứng dụng tổng quát không nằm trong nhánh này.
