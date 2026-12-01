# Pilot Kiyoon

Nguồn: [Twitch VOD 2940354550](https://www.twitch.tv/videos/2940354550), đoạn được yêu cầu 10:00–10:40; capture MP4 có 2.402 frame 1280x720 (~60 fps). Mốc tuyệt đối 10:00 lấy theo lệnh tải section, chưa đối chiếu frame độc lập với player. Không suy rộng ra toàn VOD. Không commit video.

Hai core 20 giây để kiểm mép 10:20; mỗi bên có 3 giây context ở mép trong (mép ngoài bị giới hạn bởi capture). Cutter đối chiếu toàn bộ hash từng decoded frame và PTS của hai đầu ra, 1.380 + 1.382 frame gồm ngữ cảnh trùng. Hai worker ID là hai vai mô phỏng trên cùng máy, không phải hai Dot/phiên ChatGPT độc lập.

Phạm vi Vision: stage/vàng/cấp/XP ở 40 mốc giây và frame liền trước/sau các thay đổi kinh tế đã ghi. Stage đọc được 40/40; ba trường kinh tế đều 34/40, sáu mốc HUD bị ẩn là 10:03–10:07 và 10:13. Ba lượt mua Qiyana, Lux, Katarina và một lượt mua XP lên cấp 5. Không có reroll được xác nhận trong phần đã xem; không đo recall. Không nghiệm thu toàn bộ bàn, sao, trang bị hay cast. Các score ROI quét mọi frame không phải gán nhãn ngữ nghĩa mọi frame. Kết quả xem từ `results/`; phép đo accuracy độc lập chưa chạy.

Giây decode + ROI scan / tổng máy gồm extraction: 8,533 / 10,676 (job A); 7,259 / 9,325 (job B). Chạy song song, không cộng thành thời gian chạy thực; semantic review chưa đo. PNG đặt ngoài Git; tái tạo bằng `tools/pilot_frames.py` hoặc truy cập evidence bundle được gửi riêng. Chỉ hash khớp mới dùng làm bằng chứng; hash PNG có thể khác nếu dùng build ffmpeg khác.

Remote Git bare: test tạo source trùng, claim trùng, SHA cũ, lease reclaim, biên clip và submit nguyên tử. Kiểm đối kháng qua GitHub connector trên nhánh thử nghiệm riêng: [đăng ký trùng](https://github.com/defu2005/TFT/commit/f3b38677ab9264e88abac2f4acd64c9d611bb706) và [claim cạnh tranh](https://github.com/defu2005/TFT/commit/00360b5b20d901eb743fa9e86cb9f1decffb8cfa) mỗi bước có một ref update thắng. Không bật chạy hàng loạt và chưa phát hành Skill.
