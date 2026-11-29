# RAM Snapshot Lab

Công cụ cục bộ để chụp vùng nhớ của process Android đã chọn, kiểm tra quyền đọc và đối chiếu bộ đệm tổng hợp. Backend điều phối USB ADB, lưu snapshot cùng báo cáo trên laptop.

## Chạy

Từ thư mục gốc của repo, dùng Python 3.11 trở lên.

```powershell
python -B tools/mobile-capture/ram-workbench/backend/server.py
```

Mở <http://127.0.0.1:8765/>. Kết nối một K40 Gaming (`ares`) qua USB đã cấp quyền gỡ lỗi. Dùng `--adb` nếu ADB ở vị trí khác, `--model` để đặt mã thiết bị Android, hoặc `--port` nếu cổng mặc định đang dùng. Snapshot và báo cáo mặc định nằm trong `%LOCALAPPDATA%/tft-capture-evidence/ram-workbench`. Có thể truyền `--output` tới một thư mục ngoài repo.

## Chọn và kiểm tra bộ đệm tổng hợp

- **Mã mẫu** gồm 8 byte đầu. **Dữ liệu tổng hợp** bắt đầu ở byte 8. **Toàn bộ bộ đệm** dài 65.536 byte.
- **Vùng tùy chỉnh** dùng offset tính từ đầu đệm và độ dài tính bằng byte. Ví dụ offset 4096, độ dài 1024 lưu 1 KiB từ mỗi mẫu.
- Mỗi lần chạy ghi tuần tự từ 1 đến 120 mẫu. Kết quả gồm thời gian tạo và ghi toàn lô, thời gian kéo ADB, số mẫu khớp và SHA-256. Bảng hiển thị tối đa 32 byte đầu mỗi mẫu.
- Lịch sử hiển thị 30 lượt gần nhất. Mỗi lượt có thể tải báo cáo JSON và snapshot nhị phân gồm các mẫu nối tiếp nhau.

## Mã nguồn

`backend/pilot.sh` chạy trên Android. `backend/mobile_pilot.py` điều phối ADB và xác minh dữ liệu. `backend/server.py` phục vụ giao diện và API cục bộ. `frontend/` chứa HTML, CSS và JavaScript. Bộ snapshot tổng hợp trên laptop nằm trong `backend/memory_lab.py` và có thể gọi qua đường dẫn CLI cũ `tools/mobile-capture/memory_lab.py`.

## Vùng nhớ theo process

Chọn TFT hoặc tìm process theo tên/PID, rồi bấm **Xem vùng nhớ**. Có thể kết hợp các bộ lọc đọc, ghi và thực thi. Chọn số thứ tự trong bảng để xem kích thước, loại ánh xạ và cờ truy cập của vùng đó. Các cờ mô tả quyền của process trên vùng nhớ.

Endpoint trả metadata từ `/proc/<pid>/maps`, gồm địa chỉ đầu/cuối dạng chuỗi hex, kích thước và mã nhận dạng mapping. Khi quyền shell bị từ chối, backend dùng Rooted debugging đã bật sẵn để đọc bản đồ rồi trả ADB về UID ban đầu. Chuyển quyền ADB có thể làm scrcpy ngắt.

## Snapshot RAM của process đã chọn

1. Chọn TFT hoặc process cần xem, rồi bấm **Xem vùng nhớ**.
2. Chọn một vùng có cờ đọc `r`. Form **Snapshot process** giữ đúng PID, phiên chạy và vùng đã chọn.
3. Đặt offset tính từ đầu vùng và số byte cần chụp. Mỗi lượt tối đa **64 MiB**, nằm hoàn toàn trong một mapping. Với vùng lớn hơn giới hạn, form hiển thị rõ phần sẽ chụp; tăng offset để lấy phần tiếp theo.
4. Chọn **Dùng Rooted debugging** khi cần quyền này. Nếu Lab đổi ADB từ UID 2000 sang root cho lượt chụp, nó trả ADB về UID 2000 khi kết thúc. Một phiên vốn ở UID 0 được giữ nguyên.
5. Bấm **Chụp vùng đã chọn**. Kết quả có số byte yêu cầu, đã đọc, còn thiếu, trạng thái từng đoạn và liên kết tải JSON/binary. Lịch sử lưu riêng các lượt chụp process.

Reader dùng `process_vm_readv` để đọc nội dung process qua quyền hệ điều hành hiện có. Quyền đọc metadata trong `maps` không bảo đảm đọc được byte RAM. Nếu hệ điều hành từ chối, báo cáo ghi lỗi thực tế; không thay bằng fixture hoặc giá trị mặc định. Reader không dừng process, vì vậy đây là lần đọc theo các trang liên tiếp, không phải ảnh nguyên tử của toàn bộ trạng thái game.

Trước khi đọc, backend kiểm tra lại PID, tên, thời điểm tạo process và mapping. Đổi process, phiên chạy hoặc vùng nhớ làm lựa chọn cũ hết hiệu lực. Nếu phát hiện thay đổi sau khi đã đọc, báo cáo được giữ lại với trạng thái thất bại thay vì được công nhận là snapshot hợp lệ.

### Build reader ARM64

Reader mới cần binary `process-snapshot-arm64` bên cạnh `permission-probe-arm64`. Từ gốc repo, với Windows/WSL và `aarch64-linux-gnu-gcc`:

```powershell
$out = "$env:LOCALAPPDATA/tft-capture-evidence/ram-workbench-tools"
New-Item -ItemType Directory -Force $out | Out-Null
$source = (Resolve-Path tools/mobile-capture/ram-workbench/backend/process_snapshot.c).Path.Replace('\', '/')
$sourceWsl = (wsl -- wslpath -a $source).Trim()
$binaryWsl = (wsl -- wslpath -a "$out/process-snapshot-arm64").Trim()
wsl -- aarch64-linux-gnu-gcc -static -O2 -Wall -Wextra -Werror $sourceWsl -o $binaryWsl
```

Server tự tìm binary ở vị trí trên. Có thể đổi bằng `--process-snapshot <path>`. Nếu thiếu binary, thao tác chụp báo rõ cách cung cấp; các chức năng xem maps và pilot tổng hợp vẫn dùng được.

### Định dạng snapshot process

- Báo cáo có `kind: "process"`, định danh `process`, `mapping`, địa chỉ bắt đầu, số byte yêu cầu và đã đọc, UID, thời gian đọc/kéo, checksum và `segments`.
- File `snapshot.bin` chỉ nối **các byte thực sự đọc được**, không chèn số 0 vào đoạn bị thiếu. Mỗi segment có `address`, `requested_bytes`, `bytes`, `file_offset` và `error` để ánh xạ byte trong file về địa chỉ process.
- `status` là `complete`, `partial` hoặc `failed`. Lỗi quyền, process đã thoát hoặc vùng không còn truy cập được được giữ trong báo cáo.
- `verified_file` chỉ xác nhận kích thước và SHA-256 khớp giữa thiết bị và laptop, không xác nhận dữ liệu game đúng hay snapshot đồng thời.
- Snapshot và báo cáo nằm ngoài repo. Chức năng này chưa giải mã byte thành vàng, máu, cấp hoặc shop của TFT Coach.

Tham chiếu API: [process_vm_readv(2)](https://man7.org/linux/man-pages/man2/process_vm_readv.2.html), [proc_pid_stat(5)](https://man7.org/linux/man-pages/man5/proc_pid_stat.5.html).

## Snapshot theo quyền vùng nhớ

Trên K40, tiến trình mẫu ARM64 cấp phát ba trang cùng lúc, ghi fixture riêng vào từng trang và đặt quyền bằng `mprotect`. Nó ghi từng trang vào snapshot bằng `write` từ chính tiến trình mẫu. Báo cáo giữ số byte thực tế và lỗi của từng vùng. Bản tải xuống chứa các byte đọc được theo thứ tự bảng.

Để build lại trên Windows có WSL và `aarch64-linux-gnu-gcc`, chạy từ gốc repo:

```powershell
$out = "$env:LOCALAPPDATA/tft-capture-evidence/ram-workbench-tools"
New-Item -ItemType Directory -Force $out | Out-Null
$source = (Resolve-Path tools/mobile-capture/ram-workbench/backend/permission_probe.c).Path.Replace('\', '/')
$sourceWsl = (wsl -- wslpath -a $source).Trim()
$binaryWsl = (wsl -- wslpath -a "$out/permission-probe-arm64").Trim()
wsl -- aarch64-linux-gnu-gcc -static -O2 -Wall -Wextra -Werror $sourceWsl -o $binaryWsl
```

Máy chạy server có thể chỉ định một binary đã build bằng `--permission-probe`. Trong Lab, bấm **Chạy tiến trình mẫu**. Kết quả xuất hiện ngay trong phần **Snapshot theo quyền vùng nhớ** và được lưu vào lịch sử.

So sánh shell và root dựa trên UID trong khối kết quả hoặc lịch sử. Hai lượt dùng cùng tiến trình mẫu và cùng đường ghi snapshot. Khi Lab được gọi qua ADB đang chạy dưới quyền root, báo cáo ghi UID 0. Trình duyệt dùng nút chạy mẫu với quyền hiện tại của ADB.

## Điều khiển K40 từ laptop

Bấm **Kết nối điện thoại** để mở cửa sổ scrcpy **K40-Home** trên màn hình Windows. Bấm chuột trái để chạm, kéo để vuốt và gõ trong ô nhập bằng bàn phím laptop. Nút tái sử dụng cửa sổ do phiên server hiện tại đã mở. Với K40 tháo màn, Lab dùng cấu hình đã kiểm chứng gồm tắt đầu ra panel, hiển thị phần mềm và giới hạn luồng ở 1.280 pixel theo cạnh dài.

Lab tìm scrcpy trong bộ portable đã cài hoặc trong PATH. Có thể chỉ định executable bằng `--scrcpy`. Nhật ký scrcpy nằm cạnh các báo cáo trong thư mục dữ liệu cục bộ.

## Kết quả kiểm chứng trên K40

Các kết quả dưới đây thuộc pilot tổng hợp, tiến trình mẫu và phần xem maps. Snapshot byte của process được kiểm tra riêng theo mục tiếp theo.

| Phép thử | Kết quả |
| --- | --- |
| Toàn bộ bộ đệm pilot và vùng tùy chỉnh | Hai lượt 60/60 mẫu khớp, SHA-256 đúng |
| Ba vùng do tiến trình mẫu tự cấp phát, quyền shell và root | Cả hai lượt đọc 8.192/12.288 byte. Vùng PROT_NONE thiếu 4.096 byte với EFAULT. Hai file có cùng SHA-256 |
| Metadata vùng nhớ | Đã trả ánh xạ TFT, surfaceflinger và init. ADB tự về UID 2000 sau lượt cần root |
| Kết nối điện thoại | Endpoint mở cửa sổ scrcpy có hình. Yêu cầu lặp dùng lại tiến trình. Yêu cầu không có Origin cục bộ bị từ chối |

## Kiểm thử snapshot process

Từ gốc repo:

```bash
python3 -B -m unittest discover -s tools/mobile-capture/ram-workbench/backend -p 'test_*.py'
node --check tools/mobile-capture/ram-workbench/frontend/app.js
node --check tools/mobile-capture/ram-workbench/frontend/processes.js
```

Bộ test dùng process thử nghiệm, buffer tổng hợp và ADB giả lập; không kết nối điện thoại. Trên Linux có `cc`, test biên dịch reader với cảnh báo thành lỗi, kiểm tra quyền bị từ chối, range/overflow và đường đọc bằng syscall giả lập. Hai test đọc thành công qua syscall thật được giữ lại nhưng bỏ qua nếu phép dò độc lập đọc bộ nhớ của chính process bị host từ chối; kết quả ghi rõ lý do. Không coi các test giả lập là kiểm chứng đọc RAM TFT.

Trên máy có K40, build reader ARM64, chạy server, chọn một vùng nhỏ và đối chiếu báo cáo cùng file tải về. Kiểm tra riêng quyền shell/root và tình huống process khởi động lại. Xem bàn giao trong `docs/handoffs/codex-ram-process-snapshot.md` để biết phạm vi đã chạy của bản triển khai.
