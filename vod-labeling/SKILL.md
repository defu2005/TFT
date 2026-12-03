---
name: tft-set19-vod-labeling
description: Label visible Teamfight Tactics Set 19 match frames and events from MP4 or a frame and PTS image pack. Use for offline TFT Coach data. Preserve region ownership, visibility, native source PTS and temporal evidence.
---

# Gán nhãn VOD TFT Set 19

## Xác nhận đầu vào

1. Mở clip hoặc ảnh. Với MP4, thử đọc nội dung hình ảnh ở đầu, giữa và cuối đoạn. Nếu chỉ thấy tên file hay metadata, báo chưa đọc được pixel và yêu cầu ảnh có PTS. Với gói ảnh, liệt kê frame thực sự mở được.
2. Giữ SHA-256, ID nguồn, frame đếm từ 0 và PTS gốc theo bảng `frame-map.json`. Ghi khung và khoảng cách bằng PTS thật. Nếu chỉ định vị được theo thời gian phát gần đúng, ghi rõ và để cặp frame–PTS chưa xác định.
3. Kê khai mỗi trường và mỗi khoảng trong core. Mỗi đoạn nửa mở phải có trạng thái. Frame đã decode, ảnh đã mở và trường đã rà là ba số khác nhau.

## Mỗi mốc quan sát

- Xác định POV, đích camera, chủ sân, pha, hai bên đang đánh, rồi chủ thể riêng của shop, HUD vàng/XP, bench, tộc, leaderboard, tooltip và recap.
- Ghi `observed` khi ảnh ở đúng mốc cho thấy giá trị và chủ thể. Khi không rõ, dùng `ambiguous`, `obscured` hoặc trạng thái thích hợp cùng lý do. Khi scout làm mất HUD vàng, giá trị trong đoạn mất HUD là `null`. HP còn nhìn thấy trên leaderboard chỉ gắn với đúng hàng.
- Với `self.gold`, `self.level`, `self.xp` và `self.reroll_price` đã đọc được, xuất đúng một nhãn trong vùng `economy` ở cùng frame với chủ thể POV, cùng tên trường và giá trị. Cấp trên bảng tên linh thú lưu ở vùng riêng.
- Ở planning, ghi từng ô đã rà theo hướng chủ bàn. `empty` là thấy trống, `occupied` là thấy có quân, còn ô chưa đủ ảnh dùng giá trị `null`. Tên, sao và đồ là các chứng cứ riêng.
- Ở combat, dùng track riêng cho từng quân, kể cả bản sao. Ghi phe, trạng thái sống/chết và vị trí theo thời gian. Tách ô xếp ban đầu khỏi tọa độ sau khi di chuyển. Tách cast, impact, sát thương hiện trên ảnh, khiên, hồi máu và kết quả. Để nguồn hoặc đích chưa rõ nếu ảnh không xác nhận.
- Khi có lớp UI cũ trên cảnh mới, giữ những trường vẫn được chứng minh. Chủ sân có thể đổi trước nhãn UI. Màu sân, linh thú hoặc nút quay về chỉ là từng dấu hiệu, cần đối chiếu với tên và HUD.

## Sự kiện và chứng cứ

- Lưu ảnh trước, khoảng thay đổi nhìn thấy và ảnh sau ổn định. Không quy thời điểm nhìn thấy về thời điểm click hay server. Khi chỉ có hai ảnh biên, ghi khoảng và bỏ trống thứ tự chưa biết.
- Đối chiếu shop, vàng, XP, bench và hiệu ứng để phân biệt mua, bán, roll miễn phí/trả tiền, refresh tự nhiên, khóa shop, kéo trả thẻ, merge, XP tự tăng và mua XP. Giá nhìn thấy, bậc tướng, chênh lệch vàng và nguồn nhận là các trường riêng.
- Xác nhận lời mời, preview và lúc nhận thật khi có unlock, loot, encounter hay lõi. Planner ghi đội dự kiến, recap ghi thống kê quá khứ.
- Giữ bằng chứng của feature ra quyết định ở trước hành động. Ghi ảnh tương lai ở nhãn hành động hoặc kết quả. Khi ghép đoạn, dùng PTS gốc để tháo trùng ở vùng chồng biên và giữ nguyên các khoảng chưa quan sát.

## Trả tệp

Trả `input.json` theo schema Coach v1 được cung cấp, cùng `labels.json` và `coverage.json` theo hợp đồng đi kèm. Nếu phiên không tạo được file tải xuống, dán từng JSON hợp lệ trong một code block có tên file ở ngay trên. Trả trạng thái đầu vào, danh sách ảnh đã rà, khoảng chưa rõ và lý do. Không đưa kết quả thí nghiệm độ chính xác nếu chưa có bộ chấm độc lập.

Xem [hợp đồng và ma trận](README.md).
