# RAM Snapshot Lab

Công cụ cục bộ để kiểm kê tiến trình Android, chụp RAM của ứng dụng debug được cấp phép, ghi counter Perfetto và phân tích evidence ELF/DWARF hoặc LLDB. Dashboard dùng cùng bộ chọn USB, bộ lập lịch, Inspector, Hex Viewer, Diff và Archive V2.

## Chạy

Từ thư mục gốc của repo, dùng Python 3.11 trở lên.

```powershell
python -B tools/mobile-capture/ram-workbench/backend/server.py
```

Mở <http://127.0.0.1:8765/> và chọn thiết bị Android USB đã cấp quyền gỡ lỗi. Dùng `--adb` để chỉ đường dẫn ADB, `--model` để giới hạn theo mã thiết bị hoặc `--port` nếu cổng mặc định đang dùng. Snapshot và báo cáo mặc định nằm trong `%LOCALAPPDATA%/tft-capture-evidence/ram-workbench`. Có thể truyền `--output` tới một thư mục ngoài repo. Xem [ma trận nghiệm thu và số đo](../../../docs/RAM_LAB_REMAINING.md).

## Chọn và kiểm tra vùng

- **Mã mẫu** gồm 8 byte đầu. **Dữ liệu tổng hợp** bắt đầu ở byte 8. **Toàn bộ bộ đệm** dài 65.536 byte.
- **Vùng tùy chỉnh** dùng offset tính từ đầu đệm và độ dài tính bằng byte. Ví dụ offset 4096, độ dài 1024 lưu 1 KiB từ mỗi mẫu.
- Mỗi lần chạy ghi tuần tự từ 1 đến 120 mẫu. Kết quả gồm thời gian tạo và ghi toàn lô, thời gian kéo ADB, số mẫu khớp và SHA-256. Bảng hiển thị tối đa 32 byte đầu mỗi mẫu.
- Lịch sử hiển thị 30 lượt gần nhất. Mỗi lượt có thể tải báo cáo JSON và snapshot nhị phân gồm các mẫu nối tiếp nhau.

## Mã nguồn

`backend/pilot.sh` chạy trên Android. `backend/mobile_pilot.py` điều phối ADB và xác minh dữ liệu. `backend/server.py` phục vụ giao diện và API cục bộ. `frontend/` chứa HTML, CSS và JavaScript. Bộ snapshot tổng hợp trên laptop nằm trong `backend/memory_lab.py` và có thể gọi qua đường dẫn CLI cũ `tools/mobile-capture/memory_lab.py`.

## Vùng nhớ theo process

Tìm process theo tên hoặc PID rồi bấm **Xem vùng nhớ**. Có thể kết hợp các bộ lọc đọc, ghi và thực thi. Chọn số thứ tự trong bảng để xem kích thước, loại ánh xạ và cờ truy cập của vùng đó. Các cờ mô tả quyền của process trên vùng nhớ.

Endpoint đọc metadata từ `/proc/<pid>/maps` với UID ADB hiện tại. Khi Android từ chối, Lab hiển thị lỗi quyền.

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

Bấm **Kết nối điện thoại** để mở cửa sổ scrcpy **RAM Snapshot Lab — Android** trên màn hình Windows. Nút tái sử dụng cửa sổ do phiên server hiện tại đã mở. Với K40 tháo màn, Lab tắt đầu ra panel, dùng hiển thị phần mềm và giới hạn luồng ở 1.280 pixel theo cạnh dài.

Lab tìm scrcpy trong bộ portable đã cài hoặc trong PATH. Có thể chỉ định executable bằng `--scrcpy`. Nhật ký scrcpy nằm cạnh các báo cáo trong thư mục dữ liệu cục bộ.

## Kết quả kiểm chứng trên K40

| Phép thử | Kết quả |
| --- | --- |
| Toàn bộ bộ đệm pilot và vùng tùy chỉnh | Hai lượt 60/60 mẫu khớp, SHA-256 đúng |
| Ba vùng do tiến trình mẫu tự cấp phát, quyền shell và root | Cả hai lượt đọc 8.192/12.288 byte. Vùng PROT_NONE thiếu 4.096 byte với EFAULT. Hai file có cùng SHA-256 |
| Metadata vùng nhớ | Kết quả lịch sử có trước khi Lab chuyển sang chỉ dùng UID ADB hiện tại |
| Kết nối điện thoại | Endpoint mở cửa sổ scrcpy có hình. Yêu cầu lặp dùng lại tiến trình. Yêu cầu không có Origin cục bộ bị từ chối |
# Snapshot V2 cho tiến trình mẫu

Dashboard `http://127.0.0.1:8765/` có mục **Phiên snapshot Android**. Chọn **Một snapshot** để đặt thời gian tối đa cho worker, hoặc **Chụp lặp** để đặt thêm thời lượng phiên và khoảng cách giữa các lần bắt đầu. Inspector cho phép lọc quyền/kết quả/địa chỉ, xem hex có phân trang và tải từng archive. Phiên giữ lại những snapshot đã hoàn tất khi bấm Dừng.

Worker chụp byte thật từ các trang do chính nó cấp phát. Giá trị trong trang là dữ liệu tổng hợp, có nhãn để đối chiếu. Worker kiểm kê `/proc/self/maps` của nó. Hai vùng thử nghiệm có cờ đọc đủ điều kiện capture. Vùng `PROT_NONE` và các ánh xạ khác vẫn có metadata. Tên process và định danh lần chạy nằm trong manifest. Dashboard dùng thiết bị USB khớp `--model` và yêu cầu ADB shell UID 2000.

## Build và chạy V2

Trên Linux/WSL với `aarch64-linux-gnu-gcc`, chạy ở gốc repo:

```sh
aarch64-linux-gnu-gcc -static -O2 -Wall -Wextra -Werror \
  tools/mobile-capture/ram-workbench/backend/permission_probe.c -o /tmp/permission-probe-arm64
```

Chép file build vào thư mục chứa công cụ ngoài repo. Mặc định trên Windows là `%LOCALAPPDATA%/tft-capture-evidence/ram-workbench-tools/permission-probe-arm64`. Có thể chọn file khác bằng `--permission-probe`.

```powershell
python -B tools/mobile-capture/ram-workbench/backend/server.py
```

Server lưu archive và `session.json` trong thư mục con `v2/` của `--output`. Thiết bị ngắt giữa phiên sẽ kết thúc capture hiện tại và giữ các frame đầy đủ đã đến laptop. Có thể bắt đầu lại sau khi kết nối USB. Khi kết nối mất trong lúc dọn, file executable của fixture có thể còn lại trên thiết bị ở `/data/local/tmp/tft-owned-v2-<session-id>`.

## API V2

| Method | Đường dẫn | Kết quả |
|---|---|---|
| GET | `/api/owned` | Phiên hiện tại hoặc gần nhất bọc trong `{"job": ...}` |
| GET | `/api/owned/devices` | Thiết bị USB tương thích và tiến trình thử nghiệm có thể chọn. Trả mã transport ADB tạm thời và model |
| POST | `/api/owned` | Bắt đầu job, trả HTTP 202. Job trùng trả HTTP 409 |
| GET | `/api/owned/{job_id}` | Trạng thái và danh sách snapshot của phiên |
| POST | `/api/owned/{job_id}/cancel` | Body `{}`, yêu cầu dừng |
| GET | `/api/owned/{job_id}/session` | Tải manifest của phiên đã kết thúc |
| GET | `/api/owned/{job_id}/snapshots/{snapshot_id}` | Inspector, metadata, khoảng thiếu và trạng thái hash |
| GET | `/api/owned/{job_id}/snapshots/{snapshot_id}?address=2000&offset=0` | Đọc tối đa 256 byte đã thu thập trong vùng bắt đầu tại địa chỉ hex đã cho |
| GET | `/api/owned/{job_id}/snapshots/{snapshot_id}/download` | Tải archive `.tftsnap` |
| GET | `/api/owned/{job_id}/diff/{left_id}/{right_id}` | So sánh hai snapshot V2 trong phiên |
| GET | `/api/owned/{job_id}/diff/{left_id}/{right_id}/download` | Tải diff dưới dạng JSON |

POST dùng `Content-Type: application/json` và Origin của dashboard localhost. Ví dụ body cho chụp một lần là `{"mode":"single","max_capture_seconds":5}`. Với `mode:"continuous"`, thêm `duration_seconds` và `interval_seconds`. Giới hạn capture là 0,01–60 giây, thời lượng và nhịp phiên là 0,1–3.600 giây. Có tối đa 120 nhịp mỗi phiên. Worker nối tiếp và ghi lại các nhịp bị trễ. Thời gian chụp giới hạn worker đọc và nhận stream. Chuẩn bị ADB và kiểm tra/ghi ZIP có giới hạn riêng. Job kiểm tra dung lượng trống và giới hạn archive mới theo phiên.

Dashboard gửi thêm `device_id` từ endpoint thiết bị và `target: "permission_probe"`. Khi ADB cấp transport mới, bấm **Dò thiết bị USB** để chọn lại. Các tệp tạm chưa xóa được vì ngắt kết nối được dọn khi Lab chạy lần kế tiếp trên cùng máy, trong cùng phiên server. Trạng thái job gồm `progress` khi backend đã nhận frame hợp lệ của lần capture đang chạy. Các bộ đếm bao gồm byte đã đọc, byte và vùng còn lại, tốc độ nhận, độ phủ và mức đầy đủ của inventory.

## Định dạng `.tftsnap` V2

Archive ZIP gồm `manifest.json`, `memory.bin`, `maps.txt`, `regions.json`, `missing_ranges.json`, `capture_stats.json` và `integrity.json`. Manifest ghi phiên bản, thời gian, định danh, phạm vi và lý do dừng. Địa chỉ là chuỗi hex và đầu mút cuối của vùng nằm ngoài khoảng. `memory.bin` chứa các byte đã thu thập xếp liên tiếp. `payload_offset` và `captured_bytes` liên kết từng vùng với payload. `missing_ranges.json` khai báo các phần chưa thu được của vùng đủ điều kiện. Vùng ngoài phạm vi capture được đánh dấu trong `regions.json`. Archive có SHA-256 cho từng thành phần trừ chính `integrity.json`.

Inspector offline hỗ trợ V2 và archive V1 dạng `process_full` từ nhánh tham chiếu. Với V1, công cụ kiểm tra SHA-256 của `memory.bin` theo manifest. Với V2, công cụ kiểm tra hash của toàn bộ thành phần được khai báo.

```powershell
python -B tools/mobile-capture/ram-workbench/backend/owned_archive.py <snapshot.tftsnap>
python -B -m unittest discover -s tools/mobile-capture/ram-workbench/backend -p test_owned_snapshot.py
```

Đặt `TFT_TEST_PROBE` bằng đường dẫn tới bản native biên dịch cho máy đang chạy test để kiểm chứng byte thật. Số liệu và phạm vi kiểm thử ở [RAM Snapshot Audit](../../../docs/RAM_SNAPSHOT_AUDIT.md).

## So sánh snapshot

Khi phiên có ít nhất hai snapshot, chọn **So sánh snapshot trong phiên** ở Inspector. Công cụ ghép hai bộ đệm thử nghiệm theo vai trò để so sánh được cả khi địa chỉ thay đổi giữa hai lần chạy. Các ánh xạ có tên được ghép theo tên và offset file khi có đủ thông tin. Ánh xạ mơ hồ được đếm là chưa ghép. Byte chỉ xuất hiện ở một phía được báo là chưa đối chiếu.

Dùng CLI để so sánh archive V2 từ các phiên khác nhau hoặc xuất báo cáo cho nhiều mốc. CLI so sánh từng cặp kế tiếp theo thứ tự tham số.

```powershell
python -B tools/mobile-capture/ram-workbench/backend/owned_diff.py before.tftsnap after.tftsnap
```

## Lỗi riêng từng vùng trong fixture V2

Worker chỉ đọc hai trang do chính nó cấp phát. Nếu kernel không sao chép được một phần của trang, worker gửi frame `E <offset> <permission_denied|read_failed>` rồi chuyển sang trang tiếp theo. Offset thuộc không gian hai trang ban đầu, còn `payload_offset` trong archive thuộc payload đã đóng gói, không chứa byte giả. Phiên chụp lặp không dừng chỉ vì một trang lỗi; snapshot ghi `region_read_errors` và trạng thái incomplete. Lỗi transport hoặc frame không hợp lệ vẫn được xử lý theo luồng cũ.

Test Linux biên dịch riêng với `TFT_OWNED_TEST_REVOKE_FIRST` để thu hồi quyền đọc của trang đầu thuộc chính fixture sau khi gửi inventory. Không bật macro này khi build bản sử dụng thông thường. Test kiểm tra lỗi kernel thật trong fixture, dữ liệu trang thứ hai, offset đóng gói, missing range, archive và tiếp tục phiên. Cần chạy suite và kiểm chứng ARM64/K40 trước khi cập nhật báo cáo nghiệm thu phần cứng.

## RAM Snapshot Lab — giao diện hợp nhất

Một form chính dùng chung USB transport. Chọn **Tiến trình mẫu — snapshot byte** để dùng single/continuous capture, deadline, cancel, Inspector, SHA-256, Diff và archive V2 như cũ. Chọn **Ứng dụng — thống kê RAM** để chọn package, đo các process do Android báo cáo và lọc theo PID. Chọn một PID rồi bấm **Xem vùng nhớ process** để xem metadata nếu ADB shell có quyền; không đổi UID hoặc nâng quyền. Báo cáo JSON gồm thống kê và metadata đã xem. Không phải snapshot byte của app. Công cụ pilot và permission probe cũ được thu gọn dưới mục kiểm thử nâng cao; API cũ giữ tương thích.

- POST /api/app-memory/packages: device_id.
- POST /api/app-memory/profile: device_id, package.
- POST /api/app-memory/maps: device_id, package, pid, name (process từ báo cáo mới).
- API dùng khóa thiết bị hiện có, JSON và Origin localhost; metadata kiểm tra PID/tên vẫn tồn tại, không bypass quyền.
- PSS tổng hợp chỉ từ process có số đo Android báo cáo, RSS không cộng vì có thể trùng trang chia sẻ. Process biệt lập có thể không xuất hiện.

Không cần build lại ARM64. Chạy suite backend bằng `python -B -m unittest discover -s tools/mobile-capture/ram-workbench/backend -v`. Kiểm tra thêm giao diện thực tế và K40 trước khi merge.

### Quyền ADB và phân tích độ phủ

App diagnostics chấp nhận ADB đang chạy UID 2000 hoặc UID 0; hiển thị UID, SELinux (nếu truy vấn được) và quyền thực tế. Không tự bật root, không đổi SELinux, không đọc byte bộ nhớ ứng dụng. Chọn tất cả process để kiểm kê metadata từng PID Android báo cáo trong ngân sách khoảng 30 giây; giữ kết quả thành công và đánh dấu process thiếu. Không cộng byte ánh xạ ảo thành RAM vật lý. Cờ r không phải xác nhận đọc byte từ ngoài process.

Native fixture V2 vẫn chỉ chạy UID 2000 và đọc các trang do chính fixture cấp phát. Archive mới bổ sung byte ánh xạ, byte cờ r, byte ngoài phạm vi và tỷ lệ byte thu trên tổng ánh xạ chỉ khi danh sách inventory hoàn tất; không thay đổi format V2, archive cũ vẫn xem được. Độ phủ phần đủ điều kiện được giữ riêng. Chưa kiểm thử thiết bị root hoặc K40 với bản này.

## Thử telemetry RAM và log của fixture trên Android

Phiên bản telemetry ghi vàng, HP, cấp, stage, round và XP tổng hợp vào vùng fixture tự cấp phát. Khi build bằng Android NDK, fixture phát cùng mẫu vào tag `TFTCoachFixture`. Chạy snapshot single/continuous trong Lab với binary dưới đây. Bộ đọc log chỉ lấy tag riêng trên USB đã chọn và chỉ lưu các dòng có mã snapshot thuộc phiên đó. Dữ liệu được gắn nhãn `synthetic`.

Build cho K40 ARM64 từ PowerShell. `ANDROID_NDK_HOME` trỏ đến Android NDK đã cài.

```powershell
$lab = "tools/mobile-capture/ram-workbench/backend"
$fixture = Join-Path $env:TEMP "tft-owned-telemetry-arm64"
$compiler = Join-Path $env:ANDROID_NDK_HOME "toolchains/llvm/prebuilt/windows-x86_64/bin/clang.exe"
& $compiler --target=aarch64-linux-android24 -fPIE -pie -DTFT_OWNED_TELEMETRY -O2 -Wall -Wextra -Werror "$lab/permission_probe.c" -o $fixture -llog
python -B "$lab/server.py" --permission-probe $fixture
```

Sau khi Lab hoàn tất phiên, đặt `$session` thành thư mục `v2/<id>` dưới thư mục output. Thu log khi cùng thiết bị vẫn kết nối USB. Thêm `--adb <đường-dẫn-adb>` vào `collect-log` nếu ADB nằm ngoài PATH. Nếu nhiều thiết bị cùng model, dùng `--device-id` với transport hiện tại.

```powershell
python -B "$lab/owned_telemetry.py" collect-log $session "$session/fixture.log"
python -B "$lab/owned_telemetry.py" replay $session "$session/fixture.log" --report "$session/telemetry-report.json" |
  Set-Content -Encoding ascii "$session/observations.jsonl"
node scripts/audit-observations.js "$session/observations.jsonl"
```

Hai stream dùng mã snapshot và sequence để ghép mẫu. Mốc UTC do host lấy khi bắt đầu chụp, dùng để đối soát. Replay kiểm SHA-256 của archive và báo `fieldCoverage` gồm số lần quan sát qua RAM, số lần quan sát qua logcat, số cặp và số cặp lệch cho từng trường. Với trường được hỗ trợ, lấy `samples` trừ số lần quan sát của mỗi nguồn để tính số mẫu thiếu trong các archive đã lưu. Đối chiếu số nhịp bỏ lỡ bằng `skipped` trong `session.json`. Nếu log đã rời bộ đệm hoặc vùng RAM chưa thu được, các trường nguồn đó là `unknown`. Shop là `unsupported` trong fixture. Bộ xuất log và báo cáo tạo tệp mới để bảo toàn phiên cũ.

Đợt Linux native ghép đủ 120/120 snapshot với log qua stderr. Đợt K40 qua USB ghép đủ 60/60 snapshot với logcat ở nhịp 500 ms. Nhịp 250 ms ghép đủ 59/59 snapshot đã thu và bỏ một trong 60 nhịp. [Kết quả benchmark trên K40](../../../docs/handoffs/codex-mobile-ram-pilot.md)

## Import ảnh bộ nhớ có sẵn

Chạy từ gốc repo và truyền tệp snapshot cục bộ mà bạn có quyền sử dụng. Dùng cùng đường dẫn bằng chứng ngoài Git cho import và server.

~~~powershell
$lab = 'tools/mobile-capture/ram-workbench/backend'
$out = Join-Path $env:LOCALAPPDATA 'tft-capture-evidence/ram-workbench'
$session = python -B "$lab/import_snapshot.py" --output $out before.core after.core
python -B "$lab/server.py" --output $out
~~~

Mở **http://127.0.0.1:8765/?session=$session** với mã phiên được in ở bước import. Inspector, tải archive, hex và Diff dùng cùng API V2. Import hai tệp cùng định dạng trong một lượt để so sánh. Khi hai tệp thuộc cùng một tiến trình, cùng địa chỉ ảo và thuộc tính vùng giúp đối chiếu byte. Sau restart, địa chỉ có thể thay đổi hoặc được cấp lại, nên cần xác nhận danh tính phiên từ nguồn thu trước khi diễn giải Diff.

- pmdump phải có header. Định dạng gốc chỉ lưu địa chỉ 32 bit và thiếu thông tin xác thực kết quả đọc theo trang.
- ELF64 core little-endian hỗ trợ AArch64 và x86-64. Import đọc các segment **PT_LOAD**. Byte bị thiếu do tệp cắt hoặc do nguồn bỏ qua được giữ như khoảng thiếu. ELF core không cung cấp tên hay kiểu chia sẻ vùng trong **PT_LOAD**.
- Mỗi tệp có tối đa 8 MiB payload import và 8.192 vùng. Mỗi phiên nhận tối đa tám tệp và 64 MiB archive. SHA-256 liên kết tệp đầu vào và kiểm tra archive sau khi chuẩn hóa. Độ phủ tính theo các vùng xuất hiện trong tệp.

Xem [đánh giá upstream và kiểm thử](../../../docs/handoffs/codex-ram-snapshot-import.md).

## Đọc trực tiếp nhiều PID trong package debug được cấp phép

Trong dashboard, chọn **Debug Reader — snapshot**, sau đó chọn package và các PID. Lab kiểm tra **run-as** khi chọn package, hiển thị UID của reader và gửi cùng job single/continuous hiện có. Hai mục **Shell Reader — kiểm tra quyền** và **Root Reader — kiểm tra quyền** hiển thị quyền đã quan sát được trên USB. Chức năng thống kê PSS/RSS và mapping vẫn nằm ở mục **Ứng dụng — thống kê RAM**.

Cột tình trạng root ghi nhận UID mà ADB trả về. ADB UID 2000 là quyền shell. UID 0 xác nhận danh tính thực thi. **ro.debuggable** mô tả bản Android. Root App Reader kiểm quyền đọc theo từng package và PID. Quyền đọc byte của app debug được kiểm riêng qua `run-as` và kết quả capture.

Chế độ này dùng Android **run-as** và đọc từ tiến trình nằm trong cùng UID của package debug. Danh sách package được cấu hình trên máy chạy Lab. Chỉ chọn package và PID mà bạn được cấp quyền kiểm thử. Worker kiểm UID, tên tiến trình và thời điểm khởi chạy trước khi phát byte.

Build từ gốc repo trên WSL có Android NDK. Chép binary vào thư mục công cụ cục bộ ngoài Git.

~~~sh
"$ANDROID_NDK_HOME/toolchains/llvm/prebuilt/linux-x86_64/bin/aarch64-linux-android24-clang" \
  -std=c11 -O2 -Wall -Wextra -Werror \
  tools/mobile-capture/ram-workbench/backend/debug_reader.c -o /tmp/tft-debug-reader-arm64
~~~

Khởi động server với binary vừa build và tên package được cấp quyền.

~~~powershell
$lab = 'tools/mobile-capture/ram-workbench/backend'
python -B "$lab/server.py" --debug-reader '<binary ARM64 trên Windows>' --debug-package '<package debug>'
~~~

Trên Android hạn chế thực thi từ thư mục dữ liệu của app, đóng gói chính binary này vào **bản debug do bạn kiểm soát** tại `lib/arm64-v8a/libram_lab_reader.so` và bật trích xuất thư viện native trong bản build debug. Sau khi cài APK, Lab dùng `run-as` để kiểm SHA-256 và phiên bản helper do package manager cài. Chỉ dùng đường triển khai tạm vào sandbox khi helper đóng gói vắng mặt. Helper cài trong APK được quản lý qua cài đặt/gỡ APK. Helper tạm được dọn cuối phiên hoặc khi cùng thiết bị/package kết nối lại trong cùng tiến trình Lab.

Lấy transport ID từ **GET /api/owned/devices**. Chọn các PID thuộc package debug đang chạy. Dùng cùng endpoint Lab đã có.

~~~powershell
$base = 'http://127.0.0.1:8765'
$request = @{
  target = 'debug_process'
  device_id = 6
  package = 'org.example.authorized'
  pids = @(1234, 1235)
  mode = 'continuous'
  duration_seconds = 10
  interval_seconds = 2
  max_capture_seconds = 1.5
} | ConvertTo-Json -Compress
$session = (Invoke-RestMethod "$base/api/owned" -Method Post -Headers @{Origin=$base} -ContentType 'application/json' -Body $request).job.id
"$base/?session=$session"
~~~

Dùng một PID trong **pids** và **mode = single** cho capture đơn, bỏ **duration_seconds** và **interval_seconds**. Mỗi nhịp chụp tối đa tám PID trong một package. Chọn **Giới hạn mỗi PID** trong dashboard hoặc truyền `byte_budget` theo byte từ 262.144 đến 4.194.304. Mặc định 256 KiB tương thích helper v1. Dùng helper v2 cho dung lượng lớn hơn và Lab bản này để mở archive lớn. Reader vẫn đi theo địa chỉ tăng dần của vùng có cờ đọc và giữ kiểm tra UID, PID và thời điểm khởi chạy.

Archive V2 lưu byte đã đọc, SHA-256, vùng chưa thử hoặc chỉ đọc một phần, cùng lý do dừng. Khi hết byte budget mà vùng đủ điều kiện còn thiếu byte, snapshot hiển thị chưa đầy đủ. Inspector hiển thị riêng độ phủ byte và tỷ lệ mapping đọc trọn. Diff cho tiến trình debug yêu cầu cùng phiên, package, PID và thời điểm khởi chạy.

Khi tiến trình được khởi động lại, chọn PID mới và tạo phiên mới. Khi mất USB, các archive đã hoàn tất vẫn xem được. Kết nối lại và lấy transport ID mới trước khi tạo phiên khác. Các archive của phiên dùng ngân sách 64 MiB.

Lab so ngân sách với dung lượng ZIP, gồm payload, metadata và SHA-256. Khi hết chỗ, job dừng với `storage_limit` và giữ archive đã công bố. Inspector hiển thị riêng số vùng chưa thử, hết hạn, bị từ chối hoặc dùng cơ chế thiết bị không hỗ trợ. Trạng thái đầy đủ áp dụng cho phạm vi đủ điều kiện đã báo cáo, còn tổng độ phủ toàn tiến trình là một chỉ số riêng.

[Trạng thái kiểm thử và giới hạn](../../../docs/handoffs/codex-ram-debug-reader.md)

### Xác minh UID root của thiết bị (chẩn đoán)

ADB shell UID 2000 không loại trừ việc điện thoại có trình quản lý root. Chọn chế độ Root rồi bấm **Kiểm tra UID root**. Đây là thao tác chủ động, chỉ yêu cầu lệnh kiểm tra UID cố định qua su trong tối đa 8 giây; nếu thiết bị hỏi cấp quyền, kiểm tra trực tiếp trên điện thoại. Không tự yêu cầu su khi dò USB. ADB UID 0 được xác minh mà không gọi su. Kết quả tách riêng UID ADB, nguồn xác minh UID 0, SELinux và khả năng đọc byte. Không xác minh được không có nghĩa thiết bị chưa root.

API `POST /api/owned/access` giữ request cũ và nhận tùy chọn boolean `probe_root`. API này chỉ chẩn đoán quyền đang có. Người vận hành có thể dùng `adb root` trên ROM hỗ trợ sau khi chọn đúng thiết bị, rồi dùng `adb unroot` khi xong. Lab chụp root qua chế độ tiến trình con bên dưới.

### Root App Reader — snapshot ứng dụng được cấp phép

Root App Reader dùng chung bộ chọn thiết bị, bộ lập lịch, Archive, Hex và Diff. Danh mục hiển thị các package Package Manager trả cho Android user 0. Chọn một ứng dụng để xem UID, phiên bản, đường dẫn, kích thước và SHA-256 của từng APK base và split. Dashboard lấy metadata trực tiếp từ thiết bị. Tên package là nhãn dự phòng.

Xác nhận quyền kiểm thử rồi bấm **Lưu đăng ký kiểm thử**. Dashboard kiểm lại bộ APK và lưu xác nhận, UID, phiên bản và SHA-256 vào `root-app-registry.json` trong thư mục output. Có thể đăng ký nhiều ứng dụng trên cùng phiên server với cấu hình mặc định. Dùng lại thư mục output sau restart. **Xác minh APK** kiểm lại bản đang cài và **Hủy đăng ký** xóa bản ghi kiểm thử.

`REGISTERED` là xác nhận được lưu; `VERIFIED` là bộ APK đang review khớp bản ghi; `NOT_AUTHORIZED` là chưa cấp quyền thử riêng trong Lab; `NOT_PROBED` là đã cấp quyền thử và có thể kiểm tra PID; `UNSUPPORTED` là UID/danh tính ngoài phạm vi. Bộ lọc **Probe byte mẫu thành công** chỉ thể hiện kết quả probe một byte, không phải điều kiện bắt buộc để capture. PID đúng UID và còn cùng start ticks vẫn được chọn khi probe trả `permission_denied`, `read_failed` hoặc `unsupported`; trạng thái đó chỉ là gợi ý, capture thật mới xác định quyền đọc từng mapping. Có thể dùng Debug Reader cho app hỗ trợ `run-as` hoặc dùng profiling được cấp phép để xem số liệu bộ nhớ.

Build target `root-app-reader-arm64` bằng CMake và NDK. Với cơ chế root đã cấp, người vận hành triển khai vào `/data/local/tft-lab/root-app-reader`. Thư mục cần thuộc UID 0 với quyền 0700. Helper cần thuộc UID 0, quyền 0500 hoặc 0700. Đối chiếu SHA-256 với file build cục bộ và xác minh `--check` trả `root-app-reader-v3`. V3 là bắt buộc vì thay đổi cách thử mapping; helper V1/V2 cũ phải được build, cài và ghim SHA-256 lại.

~~~powershell
python -B tools/mobile-capture/ram-workbench/backend/server.py --root-app-sha256 '<SHA-256 của helper ARM64>'
~~~

Metadata và đăng ký package trong Dashboard không cần cấu hình riêng. Để cho phép đọc raw, người vận hành xác nhận phạm vi bằng hồ sơ của chủ sở hữu hoặc đơn vị có thẩm quyền. Quản trị viên ghi bộ digest đã đối chiếu vào cấu hình backend qua --root-app-package hoặc --root-app-approvals với tệp ngoài repo. Base và từng split phải khớp toàn bộ. SHA-256 gắn phê duyệt với bản APK đang cài. Sau đó người vận hành chọn **Cho phép Lab thử đọc RAM** trên Dashboard. Backend yêu cầu cả phê duyệt máy chủ và xác nhận riêng trong registry. Nút **Thu hồi quyền thử đọc** dừng job tương ứng. Kernel tiếp tục quyết định quyền đọc thực tế.

Khi quyền thử trong Lab đã được lưu, Root App Reader xác minh lại UID, APK SHA-256 và process identity. Probe một byte chỉ có tính gợi ý khi kết quả chưa kết luận được, ví dụ `read_failed`, `mapping_changed` hoặc `timeout` và danh tính PID vẫn được xác minh. Nếu probe trả `permission_denied` hoặc `unsupported`, không cho chọn PID để capture. Scheduler cũng từ chối các trạng thái này ngay cả khi có start ticks và không thử lại trong phiên. Native reader thử từng mapping, kể cả mapping không có cờ `r`. Nếu một mapping trả lỗi vùng như `EFAULT`, ghi `read_failed`/partial cho mapping đó rồi tiếp tục mapping kế tiếp. Nếu syscall trả `EPERM` hoặc `EACCES` ở cấp truy cập process, dừng PID ngay và ghi `permission_denied`; trong continuous capture không thử lại PID đó ở các nhịp sau, nhưng các PID khác vẫn tiếp tục. Không thử vượt kernel hoặc SELinux. Xác nhận quyền chụp riêng trước mỗi job single hoặc continuous, tối đa tám PID mỗi nhịp. Shared UID, isolated UID và package ngoài phạm vi hỗ trợ vẫn bị từ chối. Sau khi process khởi động lại hoặc USB đổi transport, quét lại và chọn PID mới.

**Xác minh helper sau triển khai.** Dùng ADB đã được cấp quyền root để đối chiếu SHA-256 của binary trên K40 với file ARM64 vừa build. Chạy helper với `--check` và xác minh đầu ra `root-app-reader-v3`. Cập nhật `--root-app-sha256` và khởi động lại backend đang phục vụ Dashboard. Backend hiển thị lỗi khi helper khác V3 hoặc không khớp SHA-256 đã cấu hình.

**Thu hồi quyền thử trong phiên.** Nút **Thu hồi quyền thử đọc** khả dụng trong job Root App cùng package. Backend yêu cầu dừng job và lưu thay đổi quyền trước khi chấp nhận một yêu cầu bắt đầu khác. Snapshot đã công bố vẫn mở được sau khi thu hồi. Khi server khởi động, staging Full Capture riêng tư được dọn nếu thư mục và các mục bên trong đã ngừng cập nhật ít nhất một giờ. Archive đã công bố được giữ lại.

Inspector đếm các mapping mà helper đã bắt đầu thử đọc. Một mapping trả EFAULT được ghi riêng, kể cả mapping không có cờ đọc. Nếu kernel trả EPERM hoặc EACCES, helper dừng PID, giữ prefix đã nhận và ghi quyền bị từ chối. Các mapping phía sau được đánh dấu chưa thử. EINTR được thử lại tối đa ba lần sau khi đối chiếu danh tính tiến trình. Short read tiếp tục từ byte kế tiếp trong cùng mapping.

Native helper xuất Archive V3, mỗi mapping có một prefix liên tục và phần đuôi thiếu. Short read có byte dương tiếp tục từ offset kế tiếp. EFAULT dừng mapping hiện tại và chuyển sang mapping khác. Archive V4 hỗ trợ fixture có nhiều đoạn trong cùng mapping bằng captured_ranges chứa offset ảo, offset payload và số byte. Inspector mở Hex theo từng đoạn. Diff chỉ so phần địa chỉ có byte ở cả hai archive. Lab tiếp tục mở V1/V2/V3. Native reader hiện vẫn xuất V3.

**Quick Capture** giữ cap 4 MiB/PID và 64 MiB ZIP/phiên. **Full Readable Capture** lưu Archive V3, mặc định 64 MiB/PID và 256 MiB ZIP/phiên, với trần tương ứng 1 GiB và 2 GiB. Dashboard cho cấu hình thời gian, metadata và dung lượng đĩa dự phòng. Số byte có cờ đọc là inventory tại lúc kiểm, quyền đọc được quyết định trong từng lần đọc.

Full Readable giữ các frame hex có offset và CRC32 trong spool tạm, rồi giải mã từng dòng hoàn chỉnh sang payload trên đĩa. Ghi ZIP, SHA-256, tải tệp và Diff dùng từng khối. Hex hỗ trợ offset; Lab xác minh archive trước khi hiển thị. Mỗi PID có snapshot riêng. Diff ghép cùng package, UID, bộ APK, PID và start ticks trong một phiên.

`FULL_READABLE` yêu cầu đủ byte trong toàn bộ mapping được kiểm kê, kể cả mapping không có cờ `r`, cùng kiểm danh tính và inventory trước/sau thành công. Mapping lỗi vùng được ghi là thiếu và không ngăn thử mapping kế tiếp. `EPERM`/`EACCES` dừng PID; thiếu do budget, timeout, hủy, transport hoặc thay đổi mapping cũng giữ trạng thái `PARTIAL` nếu còn payload hợp lệ. `FAILED` áp dụng khi không thu được payload. Capture diễn ra trên một khoảng thời gian trong khi tiến trình vẫn chạy. [Báo cáo Full Readable](../../../docs/RAM_LAB_REMAINING.md#full-readable-và-archive-v3)

### Root — kiểm thử chéo tiến trình con do Lab tạo

Chế độ thử nghiệm này dùng chung Job Manager, Inspector, Diff và Archive V2. Native helper chạy UID 0, tạo từ một đến bốn tiến trình con thật, giữ PID ổn định suốt phiên và chỉ đọc buffer 4096 byte mà chính helper cấp phát cho từng con. Không có tham số package, PID hoặc địa chỉ tùy ý. Đây là phép kiểm tra kỹ thuật có dữ liệu kiểm chứng tổng hợp, không phải reader cho toàn bộ process bên ngoài, không phải dữ liệu TFT. Kiểm kê chỉ gồm buffer đăng ký; coverage toàn process luôn là null.

Build backend/root_child_probe.c bằng Android NDK ARM64 API 24 hoặc mới hơn. Chế độ mặc định tắt. Người vận hành cài helper đã kiểm tra từ bản build tin cậy vào đường dẫn cố định /data/local/tft-lab/root-child-probe bằng quy trình quản lý root của thiết bị. Thư mục phải thuộc root UID 0, quyền 0700, không phải symlink; binary thuộc root, quyền 0500 hoặc 0700, có SHA-256 khớp với bản build cục bộ. Không tự cài hoặc chạy binary chưa xác minh. Không chỉnh SELinux hoặc policy của ứng dụng.

Khởi động Lab với tùy chọn --root-child-sha256 <64 ký tự hex thường của SHA-256 bản build tin cậy>. Chọn Root — kiểm thử tiến trình con của Lab, xác minh UID root, chọn số tiến trình con và thời lượng. Phiên chụp lặp tối đa 60 giây và 120 nhịp; helper có giới hạn sống 90 giây. Từng snapshot có PID riêng. Chỉ diff cùng PID và cùng phiên. Nếu helper không chạy, syscall không được hỗ trợ, lỗi quyền, timeout hoặc USB mất kết nối, giữ nguyên lỗi và các archive đã hoàn tất. Không tăng quyền hay thử phương thức đọc khác để vượt lỗi.

Xác minh phiên bản bằng `root-child-probe --check` trong ngữ cảnh root đã cấp. Helper chờ ACK tối đa 1 giây cho mỗi child. Child hết hạn được loại khỏi các lần đọc sau, giữ PID đến khi đóng phiên. Archive ghi số byte thực nhận, trạng thái của buffer và kết quả đối chiếu prefix. Khi có, manifest ghi context SELinux và đường thực thi ADB hoặc `su`.

K40 đã qua single, nhiều child và continuous, kiểm Archive V2, Hex, Diff, timeout, short read, child thoát và khôi phục kết nối sau khi rút cáp USB. Xem [evidence R02](../../../docs/RAM_LAB_REMAINING.md#nghiệm-thu-cuối).

Lab lưu danh sách Root Child snapshot đã kiểm SHA-256 trước khi công bố từng snapshot. Sau khi Python backend bị dừng đột ngột, khởi động lại với cùng thư mục evidence để mở các snapshot này qua phiên `PARTIAL/host_interrupted`. Dashboard LLDB dọn ADB forward theo serial và mã phiên sau khi hết hạn watchdog, khi mở lại danh sách phiên. Báo cáo stop đã lưu vẫn tải được. Chi tiết phép đo và các ca còn chờ ở [nghiệm thu cuối](../../../docs/RAM_LAB_REMAINING.md#nghiệm-thu-cuối).

## Phân tích evidence offline bằng công cụ upstream

Không vendor bốn repository hoặc tự tải/chạy binary. Cài phiên bản công cụ tin cậy cục bộ và ghi phiên bản vào báo cáo. Các adapter chỉ phân tích file đã có quyền sử dụng, không attach hoặc chạy ứng dụng. Perfetto cung cấp thống kê bộ nhớ chứ không phải raw RAM. Kết quả hiển thị ngay trong RAM Snapshot Lab qua mục **Phân tích offline — Perfetto / ELF / LLDB**.

Từ thư mục gốc repo, dùng Python 3.11+:

~~~powershell
$lab = 'tools/mobile-capture/ram-workbench/backend'
$out = Join-Path $env:LOCALAPPDATA 'tft-capture-evidence/ram-workbench'
New-Item -ItemType Directory -Force $out | Out-Null
# Optional dependency; record the installed version in acceptance report.
python -m pip install pyelftools==0.33
python -B "$lab/offline_evidence.py" elf C:\evidence\owned-binary.so --address 0x1020 --output "$out/elf-analysis.json"
python -B "$lab/offline_evidence.py" lldb C:\evidence\owned-binary.so --tool C:\tools\lldb.exe --output "$out/lldb-analysis.json"
python -B "$lab/offline_evidence.py" perfetto C:\evidence\authorized-trace.pftrace --tool C:\tools\trace_processor_shell.exe --package org.example.app --output "$out/perfetto-analysis.json"
~~~

Thay đường dẫn mẫu bằng file local được cấp phép và chọn tên báo cáo mới mỗi lần. Trace Processor cần hỗ trợ subcommand `query` và module `linux.memory.process`. Báo cáo Perfetto giữ timestamp nano giây dưới dạng chuỗi số chính xác, tách các vòng đời theo UPID, ghi RSS anon/file/shmem và swap theo byte, giữ null khi thiếu mẫu. Báo cáo giới hạn 1.000 dòng và đánh dấu `truncated` nếu còn dữ liệu. File nguồn tối đa 512 MiB, báo cáo tối đa 1 MiB. SHA-256 kiểm tra file trước và sau phân tích. Dùng importer Core ELF64 hiện có khi cần xem byte trong core đã được cấp phép.

### Build NDK tập trung

CMakeLists.txt dùng toolchain Android NDK có sẵn, ARM64 API 24+. Không thêm quyền root hoặc đổi phạm vi các reader hiện có. Ví dụ WSL, đặt NDK và BUILD_DIR thành đường dẫn NDK và thư mục build ngoài repo:

~~~sh
cmake -S tools/mobile-capture/ram-workbench -B "$BUILD_DIR" \
  -DCMAKE_TOOLCHAIN_FILE="$NDK/build/cmake/android.toolchain.cmake" \
  -DANDROID_ABI=arm64-v8a -DANDROID_PLATFORM=android-24 -DCMAKE_BUILD_TYPE=Release
cmake --build "$BUILD_DIR" --parallel
file "$BUILD_DIR"/*-arm64
readelf -n "$BUILD_DIR"/debug-reader-arm64
sha256sum "$BUILD_DIR"/*-arm64
~~~

CMake build `permission-probe-arm64`, `debug-reader-arm64`, `root-child-probe-arm64` và `root-app-reader-arm64`. Bản nghiệm thu dùng NDK r27d (27.3.13750724), Clang 18.0.4 và API 24. Tùy chọn `TFT_OWNED_TELEMETRY=ON` giữ tương thích telemetry fixture cũ. Lab tự dọn file tạm do phiên tạo. Gỡ helper đã cài qua package bằng quy trình triển khai của ứng dụng. Hash các binary nghiệm thu nằm trong [báo cáo](../../../docs/RAM_LAB_REMAINING.md).

Upstream: https://github.com/eliben/pyelftools · https://github.com/llvm/llvm-project/tree/main/lldb · https://github.com/google/perfetto · https://github.com/android/ndk-samples . API/docs: https://perfetto.dev/docs/reference/trace-processor-cli , https://perfetto.dev/docs/analysis/stdlib-docs , https://lldb.llvm.org/man/lldb.html , https://developer.android.com/ndk/guides/cmake . Không sao chép source upstream.

## Video màn hình trong Full Readable Capture

Full Readable Capture tự mở một phiên scrcpy chỉ quay màn hình, với cấu hình `--scrcpy` của máy chủ. Video `screen.mkv`, log `screen-recording.log` và `session.json` nằm cùng thư mục `v2/<session-id>` bên dưới `--output`. Video không có âm thanh. Mục `screen_recording` trong `session.json` lưu tên tệp, số byte, trạng thái và mốc `started_at` / `finished_at` theo giờ máy chủ có múi giờ. Các mốc được lấy khi máy chủ nhận log mở và đóng video từ scrcpy, nên có thể lệch so với timestamp khung hình. Khi dừng hoặc hủy phiên, Lab đóng trình quay để scrcpy hoàn tất tệp. Khi video đã hoàn tất, bấm **Tải video màn hình** trên dashboard để lưu bản MKV. Lỗi quay được ghi riêng trong báo cáo phiên.

## Perfetto memory profiling trực tiếp trong Lab

Khởi động `server.py` với `--trace-processor` trỏ tới native Trace Processor. Trên Android 10+ với ADB shell UID 2000, chọn Perfetto, package, thời lượng 1–60 giây và chu kỳ lấy mẫu 0,2–5 giây. Xác nhận việc thu tạm counter toàn thiết bị rồi bấm **Ghi profile Perfetto**. TraceConfig dùng `linux.process_stats`. Lab xóa trace tạm sau khi xử lý và chỉ giữ `profile.json` lọc theo tên process package và hậu tố tiến trình, SHA-256 nguồn và `session.json`. Khởi động lại Lab dọn staging cũ hơn năm phút sau khi host bị tắt đột ngột.

Mở Phân tích evidence để xem timeline RSS và swap cho từng PID/UPID hoặc tải JSON. RSS bằng tổng anon, file và shmem khi đủ cả ba counter. Bảng giữ từng mẫu cùng timestamp, kể cả counter thiếu. Trace dùng buffer 8 MiB, giới hạn 16 MiB khi giải mã Base64 để bảo toàn byte qua ADB và giới hạn 1 MiB/1.000 dòng cho báo cáo. Lab đánh dấu `PARTIAL` khi thiếu mẫu, cắt báo cáo hoặc phát hiện tín hiệu mất trace/lỗi từ bảng `stats`. Hủy hoặc hết thời lượng gửi trigger dừng riêng cho phiên đã đặt tên. Lab kiểm `perfetto --query` và ghi kết quả xác minh vào báo cáo hoặc manifest phiên. Khi host hoặc USB mất, deadline Android tự dọn session sau thời lượng yêu cầu cộng tối đa tám giây hoạt động của thiết bị. [Counter bộ nhớ](https://perfetto.dev/docs/data-sources/memory-counters) · [Tín hiệu mất trace](https://perfetto.dev/docs/concepts/buffers) · [Stop trigger](https://perfetto.dev/docs/reference/trace-config-proto#traceconfigtriggerconfig)

## ELF/DWARF Inspector mở rộng

Cùng lệnh `offline_evidence.py elf` và Inspector hiện tại, xem header, tối đa 128 segment, 256 section, 256 symbol, GNU Build ID, 128 compilation unit, 128 DIE và 160 dòng. Lặp `--address` tối đa 32 lần với địa chỉ ảo ELF đã trừ load bias để tìm symbol và file:dòng trong metadata đã quét. Inspector báo thiếu debug info khi phân tích binary stripped, trả metadata header/segment cho core và báo lỗi rõ khi ELF hỏng. DWARF nhúng được phân tích trong binary đã link. DWARF ngoài file, DWARF nén, relocatable và dữ liệu quá giới hạn được bỏ qua.

## LLDB — xuất metadata phiên native debug đang mở

### Attach và theo dõi phiên trong dashboard

Dùng LLDB host có Python nhúng và `lldb-server` ARM64 tương thích. Đóng gói hai executable đã xác minh vào **APK debug do bạn kiểm soát**, tại `lib/arm64-v8a/libram_lab_reader.so` và `lib/arm64-v8a/libram_lab_lldb_server.so`. Bản debug cần trích xuất thư viện native để `run-as` có thể chạy file do package manager cài đặt.

```powershell
$lab = 'tools/mobile-capture/ram-workbench/backend'
$serverHash = (Get-FileHash $arm64LldbServer -Algorithm SHA256).Hash.ToLowerInvariant()
python -B "$lab/server.py" --adb $adb --output $evidence --debug-reader $arm64Reader `
  --debug-package org.example.app --lldb $lldbExe --lldb-server-sha256 $serverHash
```

Đặt `$lldbExe` thành đường dẫn tới executable. Trên Windows với NDK r27d, giữ nguyên cấu trúc `bin`, `lib` và `python3` của toolchain để Lab nạp Python nhúng. Dùng `--debug-package` nhiều lần nếu có nhiều ứng dụng được cấp quyền.

Chọn **Debug Reader — snapshot**, package và một PID. Trong **Phiên LLDB qua USB**, đặt hạn attach từ 0,25–30 giây, hạn giữ phiên từ 5–240 giây, xác nhận quyền và bấm **Attach PID đã chọn**. Attach tạm dừng ứng dụng. Lab theo dõi tối đa bốn phiên và từ chối attach trùng PID trên cùng USB transport. Chọn **Detach** ở hàng của phiên cần kết thúc. Chọn **Xem evidence** để xem PID, số thread, module, UUID và symbol tại stop trong Inspector, hoặc tải JSON.

Lab kiểm SHA-256 các helper và kiểm UID, package, PID, start ticks qua `run-as` trước khi xuất evidence. Mỗi phiên dùng ADB forward loopback và socket abstract riêng. Khi timeout, hủy hoặc mất USB, Lab đóng worker cục bộ, gỡ forward và xác minh helper đã thoát khi thiết bị còn truy cập được. Watchdog Android giới hạn thời gian sống của helper khi USB còn mất. Sau khi quét lại USB, chọn PID và xác nhận lại để tạo phiên mới. Manifest và JSON điểm dừng nằm trong `<output>/v2/lldb/<session>`. [Nghiệm thu L04](../../../docs/RAM_LAB_REMAINING.md#lldb-dashboard-l04)

### Phiên do LLDB hoặc Android Studio mở

Dùng Android Studio hoặc LLDB có Python API với bản debug của ứng dụng mà bạn có quyền kiểm thử. Chọn target và PID rồi dừng tại breakpoint trong debugger. [Android Studio Native Debugging](https://developer.android.com/studio/debug)

Trong console LLDB của phiên đang dừng, import script tin cậy từ checkout Lab rồi xuất metadata (thay đường dẫn, package và PID ví dụ bằng phiên debug của chính bạn; dùng đường dẫn có dấu slash để tránh lỗi escape trên Windows):

~~~text
command script import "C:/Projects/tft-coach/tools/mobile-capture/ram-workbench/backend/lldb_session_export.py"
lab-export-live --authorized --package org.example.app --pid 42 --output "C:/evidence/lldb-session-01.json"
~~~

Script xuất metadata của phiên stopped và kiểm tra PID, LLDB session ID và stop ID giữ nguyên trong lúc đọc. Báo cáo gồm tối đa 128 thread, 256 module, UUID, stop reason và symbol frame đầu khi LLDB có thể phân giải. Mở JSON trong Inspector. Mỗi stop xuất một file mới. Để detach từ console Lab sau khi xác minh phiên, dùng `lab-detach-live --authorized --package org.example.app --pid 42 --session 1`. Lấy `--session` từ `lldb_process_id` trong báo cáo. Console đã chạy với LLDB 18.1.3 trên WSL và lldb-server 18.0.4 trên K40.

Python tests: python -B -m unittest discover -s tools/mobile-capture/ram-workbench/backend -p test_lldb_session_export.py -v

Node schema regression: node tools/mobile-capture/ram-workbench/frontend/test_live_report.cjs

**Danh sách phần chưa hoàn thành và tiêu chí nghiệm thu:** [RAM_LAB_REMAINING.md](../../../docs/RAM_LAB_REMAINING.md). LLDB API tham khảo https://lldb.llvm.org/python_api/lldb.SBProcess.html và https://lldb.llvm.org/python_api/lldb.SBModule.html .

## Kho snapshot incremental

Chọn thư mục riêng trên máy chạy Lab bằng tùy chọn --snapshot-store. Thư mục và đường dẫn --output phải nằm ngoài Git. Linux/WSL yêu cầu thư mục kho do tài khoản chạy Lab sở hữu với quyền 0700. Trên Windows dùng thư mục trong hồ sơ riêng với ACL chỉ cấp quyền cho người vận hành. Python 3.14+ có Zstandard. Với Python 3.11–3.13, cài zstandard vào môi trường Python chạy Lab. Cài cryptography nếu dùng mã hóa.

Để mã hóa dữ liệu và manifest trong kho, tạo khóa ngẫu nhiên 32 byte, cất riêng và thêm --snapshot-store-key trỏ tới tệp khóa. Dùng thư mục kho mới để bật mã hóa. Tạo bản sao khóa an toàn để còn khôi phục. Kho vẫn lộ số khối, fingerprint, lịch sử kích thước và thời điểm ghi cho người có quyền đọc cơ sở dữ liệu. File staging của reader, báo cáo phiên, archive tải xuống và tệp xuất sang ổ đĩa thuộc phạm vi bảo vệ của hệ điều hành. Dùng ổ mã hóa cho cả --output và thư mục lưu bản tải xuống nếu cần bảo vệ các tệp đó.

Trong Dashboard, giữ **Full Snapshot** để lưu ZIP độc lập như trước hoặc chọn **Incremental Snapshot** trước khi bắt đầu capture. Lịch sử incremental và bộ chọn snapshot cho biết byte logic, byte lưu thêm và số khối mới/tái sử dụng. Inspector mở Hex và Diff từ kho. Nút tải xuống dựng ZIP qua tệp tạm trong thư mục kho và cần đủ chỗ cho dữ liệu đã khôi phục.

Có thể đặt trần kích thước file SQLite bằng `--snapshot-store-limit-mib`. Hạn mức áp dụng cho từng giao dịch lưu snapshot, bao gồm page dữ liệu, metadata, index và page trống của database. Khi vượt hạn mức, giao dịch bị rollback, job báo `storage_limit` và snapshot đã công bố được giữ nguyên. Kho không tự xóa lịch sử. Nếu giảm trần xuống dưới kích thước file hiện có, việc lưu mới bị chặn nhưng vẫn đọc, xuất và dọn lịch sử được. Hạn mức không bao gồm rollback journal, staging capture, ZIP xuất ra, hoặc tệp khác trên ổ đĩa; vẫn cần dự phòng dung lượng. Truyền lại tùy chọn này mỗi lần khởi động server.

Kho lưu khối 1 MiB định danh SHA-256, nén Zstandard, và ghi danh sách tham chiếu cùng manifest trong một giao dịch SQLite với rollback journal. Mỗi manifest đã commit là một checkpoint độc lập. Mỗi thời điểm giữ riêng danh sách mapping, quyền truy cập, khoảng thiếu và đoạn đã nhận. Các khối từ snapshot khác chỉ được tham chiếu khi SHA-256 và nội dung khớp với byte vừa thu. Thay đổi cách đóng gói vùng có thể làm lệch ranh giới khối và giảm dedup. Giới hạn capture và việc truyền USB giữ nguyên. Định dạng ZIP V1–V4 vẫn đọc được với các giới hạn import trước đây.

Để dọn lịch sử, dừng Lab rồi gọi snapshot_store.py với đường dẫn kho và --keep-last N để xem trước danh sách snapshot cũ. Thêm --apply khi đã chọn chính sách. Tùy chọn --compact trả dung lượng file đã giải phóng về hệ điều hành và cần đủ dung lượng đĩa tạm. Với kho mã hóa, truyền --key-file cùng khóa. Snapshot được giữ lại có đủ tham chiếu độc lập. Sau host crash, khởi động với cùng thư mục kho và --output. SQLite phục hồi giao dịch, còn Lab đọc checkpoint đã commit để mở lại timeline.

## Regression checklist

From repository root with Python 3.11+ and Node installed:

~~~powershell
$lab = 'tools/mobile-capture/ram-workbench'
python -B -m unittest discover -s "$lab/backend" -v
node --check "$lab/frontend/owned.js"
node "$lab/frontend/test_live_report.cjs"
~~~

On Linux/WSL, to include the existing self-owned native fixture regression:

~~~sh
lab=tools/mobile-capture/ram-workbench
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
cc -O2 -Wall -Wextra -Werror "$lab/backend/permission_probe.c" -o "$scratch/permission-probe"
TFT_TEST_PROBE="$scratch/permission-probe" python3 -B -m unittest discover -s "$lab/backend" -v
~~~

Record the commit SHA and skipped tests. This does not replace the Android NDK build and authorized K40 device acceptance. The offline tool runner limits stdout to 1 MiB, stderr to 64 KiB and execution to 60 seconds; over-limit tool output is an explicit error, not a truncated successful report.


## Kiểm chứng short read của kernel trên Android

Build target CMake short-read-test-arm64 từ cùng thư mục build NDK. Đẩy binary vào thư mục tạm riêng dưới /data/local/tmp và chạy trong chính thư mục đó. Fixture dùng duy nhất bộ nhớ của tiến trình kiểm thử. K40 trả requested_bytes 8192, matched_prefix_bytes 4096, missing_bytes 4096 và tail_error EFAULT. Xóa binary cùng thư mục test sau khi chạy.

Fixture chủ động gửi một yêu cầu qua ranh giới hai trang của một VMA. Root App Reader V3 giữ yêu cầu trong từng trang. Unit test riêng kiểm các frame prefix và archive V4 có đoạn rời.

## Nghiệm thu tùy chọn khi rút USB vật lý trong Full Capture

Ca này nằm ngoài phạm vi chốt Root App Reader theo yêu cầu người vận hành. Chỉ chạy khi cần nghiệm thu khả năng phục hồi với USB vật lý.

1. Mở Lab với helper V3 đã đối chiếu SHA-256 và một APK fixture đã được chủ sở hữu cho phép. Đăng ký, xác minh và cấp quyền thử. Ghi transport ID và PID/start ticks hiện tại.
2. Chọn Full Readable → Continuous, đặt khoảng cách 20 giây và đủ ngân sách cho ít nhất ba nhịp. Để nhịp đầu công bố archive. Tải archive và ghi SHA-256 bằng Get-FileHash.
3. Đến nhịp thứ hai, nhìn trạng thái CAPTURING rồi rút cáp USB trong khi helper đang đọc. Chờ job terminal. Ghi lý do transport_lost, trạng thái PARTIAL và snapshot đã công bố.
4. Cắm lại. Quét thiết bị, xác minh registry và lấy transport ID, PID/start ticks mới trước khi chạy job tiếp theo. Kiểm adb forward --list và helper trên điện thoại. Tải lại archive cũ và đối chiếu SHA-256.
5. Kiểm thư mục staging Full Capture. Lượt gián đoạn do host crash sẽ được dọn khi server khởi động sau khi staging đã ngừng cập nhật ít nhất một giờ. Lưu bằng chứng và log ngoài Git.

## Kiến trúc và bàn giao tích hợp

Xem API, định dạng, quota ZIP bằng --archive-history-limit-mib, phục hồi và cách chạy fixture dynamic. [Tài liệu tích hợp](../../../docs/RAM_LAB_INTEGRATION.md)
