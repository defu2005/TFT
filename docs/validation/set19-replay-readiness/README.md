# Nhãn guard và HP Set 19

Un33d giữ nguyên media 190 giây và khoảng fade nửa mở theo bộ nhãn trước. Crop gốc cho thấy viền thẻ lõi vẫn còn ở frame 6425–6426. Frame 6424 đã có đủ ba dấu hiệu dương của detector cũ. Guard bắt đầu đếm từ mốc này và mở ở frame 6425.

Ở Un33d, frame 9623 còn hàng tự thân thứ 7. Frame 9624 đang đảo hàng và badge tự thân nghiêng cạnh. Từ frame 9625, chân dung tự thân và bảng HP lớn xuất hiện ở hàng 6. Hai người chơi cùng có 33 ở biên đổi hàng, nên chấm cả số và hàng tự thân. Nhãn có thêm frame round 4-3 khi bảng xếp hạng đã ổn định.

Setsuko là đoạn kế tiếp đoạn XP đã dùng ở chiến dịch trước. Đoạn HLS mới dài 121,7 giây có các hàng đối thủ đổi thứ tự, còn Setsuko đứng hàng 2 với 82 HP ở các mốc chấm. Bỏ frame 4200 khỏi bảng HP vì cảnh đang tối. Nguồn này kiểm khả năng nhận diện trên chân dung và arena khác. Biên swap tự thân có kiểm trực tiếp ở Un33d. [Setsuko](https://www.twitch.tv/videos/2947013412?t=18m02s) · [Nhãn PTS và hash](labels.json)

Các mục `calibration` và `grade` tách riêng. Điểm fade và HP được chấm sau dự đoán. Đoạn Setsuko tải từ Twitch 1080p60 gồm các segment HLS nguyên gốc trong khoảng liệt kê. Trích ảnh bằng FFmpeg `-copyts` và `showinfo`, kiểm PTS theo FFprobe. Ảnh và video lớn được lưu ngoài Git.
