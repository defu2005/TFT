# TFT Chat Worker

Chạy trên máy có Python 3.11+ và Google Chrome. Mỗi job mở một chat mới
trong profile Chrome riêng. Tool đính kèm nguyên MP4, gửi prompt qua giao diện
ChatGPT, đợi câu trả lời và lưu văn bản cùng URL chat. Giới hạn hiện tại của
tài khoản vẫn áp dụng. Nếu gặp giới hạn hoặc lỗi giao diện, tool dừng giao job mới.

## Cài và thử một clip

Chạy tại thư mục chứa `chat_worker.py`. Trên Windows, có thể thay `python`
bằng `py -3`.

```sh
python -m pip install -r requirements.txt
python chat_worker.py login
python chat_worker.py run --clip "roll-down.mp4" --out runs/pilot
```

Đăng nhập trong cửa sổ Chrome do lệnh `login` mở, rồi bấm Enter tại terminal.
Các lần sau dùng lại profile đó. Đóng Chrome của tool trước khi mở một tiến trình
khác với cùng profile. Nếu Chrome không được phát hiện, đặt
`--browser "đường-dẫn-tới-Chrome"` trước tên lệnh.

Để thử mở chat, gửi prompt và lấy kết quả trước khi upload video, tạo file
`prompt.txt` bằng UTF-8 rồi chạy:

```sh
python chat_worker.py run --text-only --prompt prompt.txt --out runs/text-test
```

Xem `response.txt` và URL hội thoại trong `state.json` ở thư mục kết quả.

## Xuất theo hợp đồng TFT Coach

Dùng chế độ này để yêu cầu một đối tượng `tft.vod.input.v1` cho từng clip:

```sh
python chat_worker.py run --clip roll-down.mp4 --vod-input-v1 --out runs/coach
python check_vod_input.py path/to/response.json --media roll-down.mp4
```

`--cuts` cũng nhận `--vod-input-v1` và gửi manifest cùng clip. Giữ JSON theo
từng job. `stitch` của pilot dùng một định dạng khác. Nếu có file JSON Schema
chính thức, truyền `--output-schema tft.vod.input.v1.schema.json` khi gửi
và `--schema tft.vod.input.v1.schema.json` khi kiểm. Chế độ mặc định kiểm
các quy tắc được mô tả trong tài liệu Markdown. `--manifest` kiểm PTS nguồn,
và `--evidence-root` kiểm hash ảnh bằng chứng đã lưu. Tool chat lưu phản hồi
văn bản và JSON, nên tải ảnh bằng chứng được chat xuất về trước khi kiểm hash.
Đạt kiểm cấu trúc cần được đối chiếu với pixel video trước khi nạp dataset.

## Chia một đoạn trận cho nhiều chat

Dùng cutter của VOD Factory để giữ nguyên frame và PTS. Ví dụ sau chạy từ thư mục
`vod-factory`, lấy giây 600 đến 720 của một VOD đầy đủ đã xác minh PTS 0 trùng
với giây 0 trên Twitch. Thay ID, file nguồn và mốc thời gian theo bản ghi thật.

```sh
python tools/clip.py source.mp4 twitch/2945289666 0 600 720 cuts --core-seconds 30 --anchor-note "verified VOD time at PTS zero"
python tools/chat-worker/chat_worker.py run --cuts cuts --parallel 3 --out runs/match
python tools/chat-worker/chat_worker.py stitch --cuts cuts --out runs/match
```

Ba tab cùng xử lý các đoạn chính riêng, theo thứ tự core. Mỗi chat được xem
thêm tối đa ba giây ở mỗi phía do cutter đính kèm. Core nửa mở `[start,end)`
giao sự kiện thấy đúng mốc biên cho đoạn sau. Tool kiểm SHA-256 từng clip,
cùng bản ghi nguồn và core liền nhau trước khi gửi. Manifest đi kèm MP4.
Giao việc là hàng đợi cục bộ trong một tiến trình.

Mỗi thư mục job có `state.json`, `response.txt` và `response.json` nếu đọc được
đối tượng JSON. Khi chạy lại cùng lệnh và thư mục kết quả, tool bỏ qua job đã xong
và mở lại URL đã lưu để lấy phản hồi dang dở. Nếu lỗi xảy ra đúng lúc gửi và
chưa lưu được URL, tool giữ trạng thái để anh kiểm tra lịch sử trước khi gửi lại.
Dùng `--prompt path.txt` để thay prompt mặc định và truyền cùng prompt khi ghép.

`stitched-draft.json` quy đổi frame sang VOD ns từ bảng PTS, sắp xếp theo thời
gian và liệt kê job thiếu, các biên cần rà và sự kiện chưa đặt được vào core.
Khi có sự kiện sát biên, đối chiếu hai clip tại cùng PTS để chốt thứ tự, chủ sân
và việc sự kiện nghi trùng có phải cùng một thao tác. Khoảng khuất vẫn để trống.
Bản ghép là dữ liệu nháp; dùng video gốc để kiểm chứng trước khi nhập dataset.
Tool lưu phản hồi cục bộ, không cập nhật ledger hay gửi kết quả lên GitHub.
