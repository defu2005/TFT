# RAM Snapshot Lab

Công cụ cục bộ cho bộ đệm tổng hợp do pilot tự cấp phát trên Android. Backend chạy `awk` qua USB ADB, lấy danh sách vùng do pilot công bố và đối chiếu snapshot trên laptop.

## Chạy

Từ thư mục gốc của repo, dùng Python 3.11 trở lên.

```powershell
python -B tools/mobile-capture/ram-workbench/backend/server.py
```

Mở <http://127.0.0.1:8765/>. Kết nối một K40 Gaming (`ares`) qua USB đã cấp quyền gỡ lỗi. Dùng `--adb` nếu ADB ở vị trí khác, `--model` để đặt mã thiết bị Android, hoặc `--port` nếu cổng mặc định đang dùng. Snapshot và báo cáo mặc định nằm trong `%LOCALAPPDATA%/tft-capture-evidence/ram-workbench`. Có thể truyền `--output` tới một thư mục ngoài repo.

## Chọn và kiểm tra vùng

- **Mã mẫu** gồm 8 byte đầu. **Dữ liệu tổng hợp** bắt đầu ở byte 8. **Toàn bộ bộ đệm** dài 65.536 byte.
- **Vùng tùy chỉnh** dùng offset tính từ đầu đệm và độ dài tính bằng byte. Ví dụ offset 4096, độ dài 1024 lưu 1 KiB từ mỗi mẫu.
- Mỗi lần chạy ghi tuần tự từ 1 đến 120 mẫu. Kết quả gồm thời gian tạo và ghi toàn lô, thời gian kéo ADB, số mẫu khớp và SHA-256. Bảng hiển thị tối đa 32 byte đầu mỗi mẫu.
- Lịch sử hiển thị 30 lượt gần nhất. Mỗi lượt có thể tải báo cáo JSON và snapshot nhị phân gồm các mẫu nối tiếp nhau.

## Mã nguồn

`backend/pilot.sh` chạy trên Android. `backend/mobile_pilot.py` điều phối ADB và xác minh dữ liệu. `backend/server.py` phục vụ giao diện và API cục bộ. `frontend/` chứa HTML, CSS và JavaScript. Bộ snapshot tổng hợp trên laptop nằm trong `backend/memory_lab.py` và có thể gọi qua đường dẫn CLI cũ `tools/mobile-capture/memory_lab.py`.

## Vùng nhớ theo process

Chọn TFT hoặc tìm process theo tên/PID, rồi bấm **Xem vùng nhớ**. Có thể kết hợp các bộ lọc đọc, ghi và thực thi. Chọn số thứ tự trong bảng để xem kích thước, loại ánh xạ và cờ truy cập của vùng đó. Các cờ mô tả quyền của process trên vùng nhớ.

Endpoint trả metadata được rút gọn từ `/proc/<pid>/maps`. Khi quyền shell bị từ chối, backend dùng Rooted debugging đã bật sẵn để đọc bản đồ rồi trả ADB về UID ban đầu. Chuyển quyền ADB có thể làm scrcpy ngắt. Snapshot nhị phân nằm ở phần pilot tổng hợp.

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

| Phép thử | Kết quả |
| --- | --- |
| Toàn bộ bộ đệm pilot và vùng tùy chỉnh | Hai lượt 60/60 mẫu khớp, SHA-256 đúng |
| Ba vùng do tiến trình mẫu tự cấp phát, quyền shell và root | Cả hai lượt đọc 8.192/12.288 byte. Vùng PROT_NONE thiếu 4.096 byte với EFAULT. Hai file có cùng SHA-256 |
| Metadata vùng nhớ | Đã trả ánh xạ TFT, surfaceflinger và init. ADB tự về UID 2000 sau lượt cần root |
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


### Bảo vệ dung lượng snapshot mẫu

Phiên V2 giữ giới hạn mặc định 64 MiB cho tổng kích thước archive đã ghi, với 2 MiB dung lượng đĩa dự phòng. Bộ ghi kiểm tra dung lượng trước khi tạo ZIP tạm, đối chiếu kích thước ZIP thực tế và dung lượng còn lại trước khi công bố archive. Nếu hết ngân sách hoặc hệ điều hành trả lỗi hết chỗ, phiên dừng với `storage_limit`, giữ các archive hợp lệ đã công bố và dọn file tạm do lượt ghi đó tạo. Snapshot bị từ chối không xuất hiện trong danh sách. Giới hạn này không bao gồm các session cũ hay file ngoài Lab; hoạt động ghi đồng thời của ứng dụng khác vẫn có thể gây lỗi I/O. Không tự động xóa dữ liệu cũ và không thay đổi phạm vi quyền đọc của tiến trình mẫu.


## Lưu delta offline cho fixture V2

`backend/fixture_delta.py` lưu chênh lệch giữa hai archive synthetic V2 có `kind: owned_fixture`. Dữ liệu payload được chia block 4096 byte, so sánh theo offset trong `memory.bin`, không theo địa chỉ ảo của process. Mỗi delta giữ metadata đầy đủ của snapshot đích, kích thước payload đích, các block mới/thay đổi và SHA-256 của integrity manifest baseline. Baseline phải được giữ lại.

Từ gốc repo:

```powershell
python -B tools/mobile-capture/ram-workbench/backend/fixture_delta.py pack base.tftsnap current.tftsnap current.delta
python -B tools/mobile-capture/ram-workbench/backend/fixture_delta.py restore base.tftsnap current.delta restored.tftsnap
python -B -m unittest discover -s tools/mobile-capture/ram-workbench/backend -p test_fixture_delta.py -v
```

Pack báo số byte payload lưu mới/tái sử dụng và kích thước archive thực tế. Restore đối chiếu hash SHA-256 của toàn bộ member theo integrity manifest đích trước khi xuất file V2. Hai ZIP có thể khác metadata của ZIP, nhưng nội dung các member phải giống nhau. Giữ nguyên bản gốc; không ghi đè output; cần filesystem hỗ trợ hard link trong thư mục đích (ví dụ NTFS hoặc ext4). SHA-256 chỉ kiểm tra tính toàn vẹn với manifest đã có, không chứng minh nguồn gốc hoặc quyền truy cập dữ liệu.

Phạm vi: offline, synthetic fixture, payload tối đa 128 KiB theo V2 hiện tại. Khi kích thước đích tăng, các block ngoài baseline được lưu mới; khi giảm, phục hồi đúng kích thước đích, không bổ sung byte thiếu. Nếu offset payload thay đổi, có thể phải lưu lại nhiều block; delta không bảo đảm nhỏ hơn archive đầy đủ. Chưa tự động dùng trong continuous capture hay Dashboard; không thay đổi quyền truy cập hoặc cơ chế đọc bộ nhớ.

Kiểm thử ngày 2026-12-01: 8/8 test offline synthetic chạy thành công trên Linux với hai file `fixture_delta.py` và `test_fixture_delta.py` có Git blob SHA lần lượt `05f269ebc94fcf4fe1d15c44bbba5f99fdcdf970` và `201309061a837b9bb22a50b93237d804a28973e8`. Các trường hợp: payload tăng/giảm/rỗng, khoảng thiếu, baseline sai, delta bị sửa, output đã tồn tại, inventory block sai và từ chối archive ngoài fixture. Chưa chạy Android/K40 hoặc toàn bộ suite repo.


### Hạn mức lịch sử fixture V2

Server mặc định giới hạn tổng các archive .tftsnap đã công bố trong các thư mục session V2 ở mức 1024 MiB, ngoài giới hạn mỗi phiên 64 MiB và dung lượng đĩa dự phòng 2 MiB. Có thể đặt hạn mức lịch sử khi chạy server, ví dụ `--fixture-history-limit-mib 2048`; đặt 0 để không áp dụng riêng hạn mức lịch sử. Server kiểm tra archive ở các phiên cũ và hiện tại trước mỗi lượt ghi, tính ngân sách còn lại cho archive tiếp theo. API job và session manifest ghi trường `storage` gồm `history_archive_bytes`, `history_limit_bytes` (null nếu tắt) và `remaining_archive_bytes`. Khi hết quota, phiên dừng an toàn với storage_limit, không tự động xóa file cũ. Chỉ tính file .tftsnap thường trong thư mục session có ID hợp lệ; không tính manifest, file tạm, delta offline hoặc file bên ngoài. Không phối hợp nhiều server ghi đồng thời vào cùng output, không thay thế quota filesystem.

Kiểm thử Linux: 5/5 test riêng của fixture_history.py (tổng dung lượng, quota phiên, quota lịch sử, tham số sai, không theo symlink); Git blob SHA module `15891e2a409d701ec7a8ba49bb4c933d0ce06067` và test `8316dadec7a3de3f202c7fd06475720c418a74d1`. Test tích hợp mới trong test_owned_snapshot.py chưa chạy cùng toàn bộ backend.


### Incremental cho phiên chụp lặp fixture V2

Chọn **Chụp lặp** rồi bật **Lưu delta cho snapshot mẫu**. API tương đương: thêm `"storage_mode":"incremental"` vào POST /api/owned ở chế độ continuous. Mặc định vẫn lưu archive đầy đủ. Snapshot đầu tiên là baseline đầy đủ. Mỗi snapshot sau được tạo đầy đủ trong thư mục staging rồi thử lưu delta theo baseline đầy đủ gần nhất. Chỉ giữ delta nếu nhỏ hơn archive đầy đủ và phù hợp ngân sách; nếu không thì lưu đầy đủ và dùng nó làm baseline tiếp theo. Không tạo chuỗi delta phụ thuộc delta.

Session manifest ghi `storage_mode` (full/delta), `archive_bytes` (dung lượng lưu thật), `full_archive_bytes` và `baseline_id` nếu là delta. Quota lịch sử tính cả file delta có tên hợp lệ. Inspector, hex view, diff và tải .tftsnap dùng cùng API cũ; delta được phục hồi vào thư mục tạm và kiểm tra SHA-256 trước khi sử dụng. Phải giữ baseline cùng phiên; không tự động xóa baseline hoặc snapshot. Không có snapshot giả khi baseline bị thiếu. Dữ liệu chỉ từ hai bộ đệm tự cấp phát của fixture hiện tại. Đây là tối ưu dung lượng lưu, không giảm byte đọc từ Android hoặc băng thông USB. Trong quá trình lưu cần đủ chỗ cho archive đầy đủ tạm và delta tạm; quota tính archive đã công bố, không tính staging, có kiểm tra free-space reserve. Cần filesystem hỗ trợ hard link để ghi delta; nếu không hỗ trợ thì ưu tiên full archive khi phù hợp quota.

Kiểm thử Linux độc lập: `python -B -m unittest -v test_fixture_session` (6/6 PASS trong thư mục backend với fixture_delta.py và owned_archive.py đúng Git blob SHA). Test HTTP, cấu hình và quota delta đã được bổ sung; cần chạy toàn bộ backend, frontend và nghiệm thu Android/K40 trước khi merge.


Kết quả chạy lại độc lập trên Linux ngày 2026-12-01: 20/20 test PASS (8 fixture_delta, 6 fixture_history, 6 fixture_session). Đã đối chiếu blob SHA với file GitHub. Test scheduler continuous và HTTP delta đã được commit trong test_owned_snapshot.py nhưng chưa chạy toàn bộ suite. Lưu ý fixture native mặc định thay đổi toàn bộ dữ liệu giữa các nhịp theo sequence nên chế độ incremental có thể không tiết kiệm dung lượng ở mỗi nhịp; test dùng dữ liệu tổng hợp ổn định để kiểm chứng lựa chọn delta. Không suy diễn tỷ lệ tiết kiệm cho ứng dụng thực tế.
