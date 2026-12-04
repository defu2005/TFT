# TFT Replay Preview

Cần Node.js 24 và checkout mã nguồn của bản preview. Mở terminal ở gốc checkout và chạy:

```sh
node scripts/replay-preview.mjs
```

Sau khoảng hai giây, terminal ghi ba thẻ theo thứ tự mua tướng, roll một lần và mua XP. Sau mỗi thẻ có dòng `No active suggestion`. Thẻ mua được thu hồi tại mốc sự kiện mua tổng hợp. Hai thẻ còn lại hết hạn theo đồng hồ replay. Terminal giữ lại bản ghi để xem lại.

Demo chỉ đọc fixture JSON tổng hợp có sẵn trong checkout. Chạy được offline ngay sau khi lấy mã nguồn, không cần `npm ci`, client TFT, tài khoản, clip, OCR, FFmpeg hoặc Rust. Các mốc và bảng odds minh họa vòng đời của thẻ. Phạm vi thử là replay tổng hợp, không bao gồm nhận thao tác người chơi hay đánh giá chiến thuật.

## Kiểm tra

```sh
node --test scripts/replay-preview.test.mjs
```

Để chạy suite của stack, cài dependency bằng `npm ci --ignore-scripts`, rồi chạy `npm test` và `node --test src/replay/set19OrderingRegression.test.js`. Bằng chứng theo SHA và OS nằm trong draft PR bàn giao.
