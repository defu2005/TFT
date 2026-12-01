# TFT VOD Frame Worker

[Tải ZIP gốc](dist/tft-vod-frame-worker.zip) do người điều phối cung cấp. SHA-256 của ZIP là `dc3c74a7748d8a65fc6134e87935159e60755c604c201d2fdb43c47a0fbf0769`.

Gói bổ trợ dùng PyAV quét một lượt trên video YUV420 8-bit, lưu PTS nguyên theo time base của luồng và chấm độ thay đổi luma/chroma theo vùng. Điểm ảnh giúp chọn frame để xem. Với định dạng pixel khác, scanner dự phòng dùng FFmpeg và chấm theo sai khác BGR. Hiệu chuẩn vùng và ngưỡng theo từng clip và scanner.

## Dùng cho một job được giao

Giải nén ZIP và mở `SKILL.md`. Dùng Python 3.11+, FFmpeg và FFprobe, rồi cài các gói trong `requirements.txt` vào môi trường Python riêng. Nhận MP4 và manifest từ người điều phối. Kiểm SHA-256 và số frame với manifest trước khi dùng kết quả. Xem các frame đầu, giữa và cuối để hiệu chuẩn vùng theo HUD thật. Ví dụ chạy từ thư mục đã giải nén, với `roi.json` đã hiệu chuẩn:

```sh
python scripts/scan_native.py clip.mp4 --roi-config roi.json --out run/scan
python scripts/verify_scan.py run/scan --video clip.mp4
```

Nếu định dạng pixel cần scanner dự phòng, chạy `python scripts/vod_scan.py scan clip.mp4 --roi-config roi.json --out run/scan-fallback` rồi kiểm thư mục đó bằng `verify_scan.py`. Giữ scan, media và ảnh bằng chứng ngoài Git theo [chuẩn dữ liệu Factory](../docs/DATA-STANDARD.md).

`verify_scan.py` kiểm checksum của video và tính nhất quán của sổ frame. Khi kiểm nghiệm thu, đối chiếu PTS với stream clip bằng FFprobe và dùng time map gốc của manifest để tính thời gian VOD. Hai scanner có cách chọn anchor khác nhau. Với audit RC1, chọn lại anchor theo giây VOD và biên core trong manifest.

Khi bàn giao, dùng định dạng và skill pin của job. Job audit RC1 dùng [runbook RC1](../docs/RC1-RUNBOOK.md). Gói scan cung cấp PTS, ứng viên thay đổi và ảnh cho lượt đọc Vision. Các định dạng kết quả riêng của gói cần chuyển đổi trước khi nạp vào Vision v1 hoặc `tft.vod.input.v1`. Việc quét toàn bộ frame chỉ đo độ phủ giải mã. Độ phủ nhãn và chất lượng cần lượt đọc, bằng chứng và nghiệm thu riêng.

## Kết quả chạy thử

Trên một clip tổng hợp 1080p có 300 frame và khoảng PTS thay đổi, cả hai scanner khớp toàn bộ PTS với FFprobe. Trên cùng clip, thời gian quét được báo cáo là 0,54 giây cho PyAV và 3,64 giây cho lượt dự phòng gồm cả probe. Lượt dự phòng cũng khớp đủ 24 PTS trên một clip tổng hợp YUV444. Đây là số đo của một lượt thử trên mỗi cấu hình. Chất lượng nhận diện và tốc độ trên VOD TFT thật chưa được đo.
