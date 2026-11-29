# RAM Snapshot Lab

Công cụ cục bộ để chụp toàn bộ các vùng có thể đọc của process Android đã chọn vào **một file `.tftsnap`**, giữ địa chỉ và metadata để phân tích offline. Có thể chụp riêng một vùng, kiểm tra quyền đọc hoặc đối chiếu bộ đệm tổng hợp. Backend điều phối USB ADB và lưu bằng chứng trên laptop.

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

## Chụp toàn bộ RAM process vào một file

1. Mở TFT trên điện thoại, chọn đúng process TFT trong Lab và bấm **Xem vùng nhớ**.
2. Xem số vùng có cờ đọc và dung lượng dự kiến. Chọn **Dùng Rooted debugging** nếu cần quyền root đã bật trên thiết bị.
3. Bấm **Chụp toàn bộ RAM process**. Lab tự duyệt mọi mapping có cờ `r` tại lúc bắt đầu, gồm heap, stack, vùng ẩn danh, thư viện và các tệp được ánh xạ trong process. Bộ lọc của bảng và vùng đang chọn không thu hẹp lượt chụp toàn process.
4. Theo dõi tiến độ. Có thể tải lại trang để theo dõi tiếp, hoặc bấm dừng để kết thúc sau phần đang xử lý và đóng gói dữ liệu đã lấy được.
5. Tải **một file `.tftsnap`** từ kết quả hoặc Lịch sử. File chứa byte RAM, địa chỉ gốc, tên mapping và báo cáo đầy đủ; không cần giữ một file JSON rời để phân tích sau.

Chế độ này **không giới hạn tổng snapshot ở 64 MiB**. Reader chia công việc thành các phần tối đa 16 MiB, truyền từng phần rồi ghi tuần tự vào archive ZIP64. Bộ nhớ của chương trình và file tạm không tăng theo toàn bộ dung lượng RAM. Máy chủ kiểm tra dung lượng trống dự kiến trước khi đọc; không tự cắt bớt snapshot để vừa một giới hạn tổng cố định. Vẫn cần đủ dung lượng trên laptop và trên thiết bị cho phần tạm.

Phạm vi là **các vùng trong không gian địa chỉ của process đang chọn**, theo bản đồ lúc bắt đầu. Không lọc chỉ những tên tệp có chữ TFT, vì dữ liệu game có thể nằm trong vùng ẩn danh. Những process khác không được tự động gom vào file. Vùng không có cờ đọc vẫn được ghi trong metadata với trạng thái `excluded`; vùng dự kiến đọc nhưng bị từ chối, thay đổi hoặc chưa kịp đọc có lý do riêng trong `segments`.

Root không bảo đảm mọi lượt đọc thành công: [SELinux trên Android áp dụng cả với process root](https://source.android.com/docs/security/features/selinux), còn mapping có thể thay đổi khi game đang chạy. Reader sử dụng quyền hệ điều hành hiện có và giữ mã lỗi thật. Không dừng game trong lúc chụp, nên dữ liệu ở đầu và cuối file có thể được lấy tại những thời điểm khác nhau.

### Nội dung file `.tftsnap`

Đây là một archive ZIP64 không nén, có thể mở bằng công cụ ZIP thông thường. Nó chứa:

| Thành phần | Nội dung |
| --- | --- |
| `memory.bin` | Các byte đọc được và đã xác minh khi truyền, nối tiếp theo thứ tự chụp |
| `manifest.json` | Phiên bản định dạng, process, thời gian, quyền, thống kê, mapping, segment và checksum |
| `maps-before.txt` | Bản đồ `/proc/<pid>/maps` dùng lập kế hoạch chụp |
| `maps-after.txt` | Bản đồ cuối lượt chụp nếu còn truy cập được; lỗi được ghi trong manifest |

Manifest dùng `format: "tft-ram-snapshot"`, `format_version: 1`, `kind: "process_full"` và `memory_sha256` cho payload. Địa chỉ luôn là chuỗi hex. `regions` giữ mọi mapping ban đầu, gồm đường dẫn, quyền, offset trong tệp, số byte dự kiến/thực tế và trạng thái. `segments` ánh xạ `file_offset` trong `memory.bin` về `address` của process; `chunks` ghi đối chiếu từng phần truyền từ thiết bị.

**Không chèn byte 0 vào lỗ hổng.** Một segment có `requested_bytes` lớn hơn `bytes` nghĩa là phần sau các byte đã đọc bị thiếu. Không được coi hai đoạn liền nhau trong file là liền nhau trong địa chỉ RAM nếu manifest cho biết có khoảng trống. Các công cụ phân tích cần dùng bảng segment, không suy địa chỉ từ offset file đơn thuần.

Trạng thái `complete` đòi hỏi đủ toàn bộ byte đã lên kế hoạch cùng các đối chiếu thành công. `partial` giữ những phần hợp lệ khi còn thiếu hoặc có mapping thay đổi; `failed` thể hiện không có dữ liệu đọc được, không xác nhận được phiên process hoặc không xác nhận được khôi phục quyền ADB (`access_restored: false`). `cancelled` vẫn là một archive mở được nếu việc đóng gói thành công. `verified_file` ghi nhận đối chiếu những phần truyền từ thiết bị; `memory_sha256` kiểm tra payload đã đóng gói. Khi một chunk truyền hỏng bị loại, `verified_file` có thể là false trong khi payload gồm các chunk tốt trước đó vẫn kiểm được hash. Các cờ này không đồng nghĩa đã lấy đủ RAM hoặc giải mã được trạng thái game.

Metadata có ngân sách 32 MiB, riêng với dung lượng RAM. Nếu số đoạn lỗi hoặc metadata tăng quá mức, reader dừng với `METADATA_LIMIT` và ghi phần chưa đọc thành khoảng thiếu khi còn đủ ngân sách để hoàn tất manifest. Bản đồ ban đầu đã quá lớn sẽ bị từ chối trước khi chụp.

### API lượt chụp dài

`POST /api/runs` với `kind: "process_full"`, `pid`, `name`, `start_time_ticks` và boolean `use_root` trả HTTP 202 cùng `id` của job. `GET /api/jobs` phục hồi trạng thái sau khi tải lại trang; `GET /api/jobs/<id>` trả tiến độ hoặc báo cáo kết quả. `POST /api/jobs/<id>/cancel` với `{}` yêu cầu dừng và không phải chờ khóa thiết bị. Các POST vẫn yêu cầu Origin của giao diện loopback và `Content-Type: application/json`.

Job chỉ công bố kết quả sau khi archive và báo cáo đã được ghi hoàn chỉnh. `GET /api/runs/<id>/snapshot` trả file `.tftsnap` cho lượt chụp toàn process, còn lượt chụp riêng vùng vẫn trả `.bin`. Lịch sử tồn tại trên đĩa; trạng thái job đang chạy nằm trong phiên server. Khi tắt server bình thường, các worker được yêu cầu dừng và hoàn tất dọn quyền/kết nối; đóng cưỡng bức ứng dụng hoặc mất điện không bảo đảm giữ được file đang ghi.

Nếu archive đã hoàn tất nhưng ghi báo cáo Lịch sử hoặc đổi tên thư mục thất bại, server giữ nguyên file trong thư mục tạm của lượt đó và báo đường dẫn trong lỗi. File `.tftsnap` vẫn tự đủ dữ liệu để sao chép và phân tích offline; lượt này chưa xuất hiện trong Lịch sử. Các job đã kết thúc chỉ giữ tham chiếu trong bộ nhớ; metadata chi tiết được đọc từ đĩa khi mở kết quả.

### Phân tích offline

`backend/snapshot_inspect.py` chỉ cần Python, không cần điện thoại, ADB hay server đang chạy. Các lệnh xuất JSON để có thể đưa tiếp vào script phân tích. Thay `capture.tftsnap` bằng đường dẫn file đã tải.

```powershell
# Xem thống kê và kiểm SHA-256 của toàn bộ memory.bin bằng cách đọc tuần tự.
python -B tools/mobile-capture/ram-workbench/backend/snapshot_inspect.py capture.tftsnap summary --verify

# Tìm chuỗi UTF-8 hoặc mẫu byte hex, trả địa chỉ gốc trong process.
python -B tools/mobile-capture/ram-workbench/backend/snapshot_inspect.py capture.tftsnap find --text "TFT" --limit 20
python -B tools/mobile-capture/ram-workbench/backend/snapshot_inspect.py capture.tftsnap find --hex "54 46 54" --limit 20

# Đọc lại 64 byte tại địa chỉ đã có trong báo cáo hoặc kết quả tìm kiếm.
python -B tools/mobile-capture/ram-workbench/backend/snapshot_inspect.py capture.tftsnap read --address 0x12340000 --length 64
```

Tìm kiếm đọc tuần tự với bộ đệm giới hạn và không ghép mẫu qua lỗ hổng địa chỉ. Lệnh `read` tối đa 1 MiB mỗi lần và báo rõ nếu địa chỉ yêu cầu chứa phần không có trong snapshot; nó không lấy dữ liệu từ máy đang chạy để bù vào. Công cụ kiểm định định dạng, các offset và độ dài trước khi diễn giải archive, không giải nén tệp tới một đường dẫn do archive chỉ định.

Các lệnh này giúp khảo sát byte và địa chỉ. Chúng chưa biết cấu trúc dữ liệu TFT để tự suy ra vàng, máu, cấp hoặc shop; việc giải mã và đối chiếu giữa nhiều lượt chụp là bước phân tích tiếp theo.

## Chụp riêng một vùng RAM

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
