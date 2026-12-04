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
- Với HUD chung của round, đặt `owner: "match"` cho `round.stage`, `round.round`, `round.phase` và `round.timer_s`. Với skin sân thấy rõ nhưng chưa biết chủ sân, ghi `camera.arena_skin` với `owner: "scene"` và ghi danh tính chủ sân ở một nhãn riêng. Khi chủ thể của một trường thuộc người chơi chưa rõ, giữ giá trị chính thức là `null`, ghi `ambiguous` cùng dấu hiệu nhìn thấy trong `reason`.
- Với `self.gold`, `self.level`, `self.xp` và `self.reroll_price` đã đọc được, xuất đúng một nhãn trong vùng `economy` ở cùng frame với chủ thể POV, cùng tên trường và giá trị. Cấp trên bảng tên linh thú lưu ở vùng riêng.
- Ở planning, ghi từng ô đã rà theo hướng chủ bàn. `empty` là thấy trống, `occupied` là thấy có quân, còn ô chưa đủ ảnh dùng giá trị `null`. Tên, sao và đồ là các chứng cứ riêng.
- Chủ động đọc hoặc suy ra tên và số sao riêng cho từng quân trên sân và bench. Tên đọc trên thẻ/thông tin gắn với đúng quân hoặc số sao đọc từ huy hiệu là `observed`. Nếu không hiện trực tiếp, đối chiếu mô hình, chân dung, hoạt ảnh, tộc hệ quy được cho quân và các frame cùng track để suy ra tên. Suy ra sao từ huy hiệu đã xác nhận ở frame trước hoặc từ giao dịch/merge có hạng sao xác định và theo dõi liên tục. Ghi `inferred` kèm lý do và bằng chứng. Thiếu huy hiệu không mặc định 1 sao. Nếu đã rà mà chưa phân biệt được, trả `null` với trạng thái phù hợp cho riêng trường đó.
- Với HUD có huy hiệu kim loại ở mép trái thanh máu tướng, **đồng = 1 sao, bạc = 2 sao, vàng = 3 sao**. Crop cả huy hiệu, thanh máu và quân để xác định đúng chủ thể. Khi giao tranh, theo dõi huy hiệu đi cùng thanh máu của quân nào. Đọc riêng phần tô của thanh máu, khung cấp cạnh tên linh thú, hiệu ứng đứng yên trên ô và bậc tướng trong shop. Xem [bảng dấu hiệu HUD](../.agents/skills/tft-set19-vod-labeling/references/contract.md#hud-cues-for-unit-reads).
- Ở combat, dùng track riêng cho từng quân, kể cả bản sao. Ghi phe, trạng thái sống/chết và vị trí theo thời gian. Tách ô xếp ban đầu khỏi tọa độ sau khi di chuyển. Tách cast, impact, sát thương hiện trên ảnh, khiên, hồi máu và kết quả. Để nguồn hoặc đích chưa rõ nếu ảnh không xác nhận.
- Khi có lớp UI cũ trên cảnh mới, giữ những trường vẫn được chứng minh. Chủ sân có thể đổi trước nhãn UI. Màu sân, linh thú hoặc nút quay về chỉ là từng dấu hiệu, cần đối chiếu với tên và HUD.

Ghi thêm `visibility` cho trường `obscured` khi biết nguyên nhân. Phân biệt `external_overlay` (lớp ngoài game che), `off_game` (cảnh quay đã rời game), `in_game_overlay` (giao diện game che), `not_displayed` (chế độ không hiển thị trường) và `outside_capture` (ngoài khung). Giữ pha độc lập. Đi chợ chưa mở bàn thì bench/vàng là `not_displayed`, còn pha vẫn là `carousel` nếu HUD xác nhận. Xem [quy tắc visibility](../.agents/skills/tft-set19-vod-labeling/references/contract.md#visibility-when-the-game-or-a-panel-is-missing).

## Sự kiện và chứng cứ

- Nếu cần mốc đòn đánh đầu tiên, ghi `first_confirmed_hit` ở frame đầu thấy đòn chạm mục tiêu, dựa vào va chạm, số sát thương hay thay đổi máu/khiên quy được cho đòn. Động tác vung đòn và đạn đang bay là bằng chứng trước mốc. Nếu hai frame liền kề xác định được điểm chạm, đặt hai đầu cùng frame và PTS. Nếu mất hình hoặc bị che có thể giấu một cú chạm sớm hơn, ghi khoảng `ambiguous` cùng lý do. Giữ `combat_start` cho lúc bắt đầu giao tranh.
- Chuẩn hóa pha chuẩn bị thành `planning`, đoạn chuyển pha nhìn thấy trước khi đánh thành `other`, và giao tranh đang diễn ra thành `combat`. Điểm bắt đầu banner Combat là frame đầu tiên nhận ra được chi tiết đặc trưng của banner, kể cả khi chưa đọc được chữ. Bỏ qua ánh sáng chung chưa đủ nhận diện. Tách banner, reset đồng hồ và đòn đánh đầu tiên.
- Lưu ảnh trước, khoảng thay đổi nhìn thấy và ảnh sau ổn định. Không quy thời điểm nhìn thấy về thời điểm click hay server. Khi chỉ có hai ảnh biên, ghi khoảng và bỏ trống thứ tự chưa biết.
- `timing.from` của `bounded` là frame sớm nhất sự kiện có thể đã xảy ra. Nếu frame 40 còn trạng thái cũ và frame 41 bắt đầu thấy đổi, snapshot trước ở 40, khoảng sự kiện là `[41, 41]` hoặc `first_visible.at = 41`. Nếu chỉ biết trạng thái cũ ở 40 và mới ở 47, dùng `[41, 47]`. Chép PTS của mỗi frame từ bảng nguồn. Nếu không tìm được snapshot trước hợp lệ, để ID trước là `null`; không sửa thời gian để giữ ID.
- Đối chiếu shop, vàng, XP, bench và hiệu ứng để phân biệt mua, bán, roll miễn phí/trả tiền, refresh tự nhiên, khóa shop, kéo trả thẻ, merge, XP tự tăng và mua XP. Giá nhìn thấy, bậc tướng, chênh lệch vàng và nguồn nhận là các trường riêng.
- Xác nhận lời mời, preview và lúc nhận thật khi có unlock, loot, encounter hay lõi. Planner ghi đội dự kiến, recap ghi thống kê quá khứ.
- Giữ bằng chứng của feature ra quyết định ở trước hành động. Ghi ảnh tương lai ở nhãn hành động hoặc kết quả. Khi ghép đoạn, dùng PTS gốc để tháo trùng ở vùng chồng biên và giữ nguyên các khoảng chưa quan sát.

## Tự kiểm trước khi trả tệp

1. Mọi nhãn `observed` có bằng chứng cùng frame và `owner` cụ thể. Mọi nhãn `inferred` có chủ thể cùng lý do. Tách HUD chung khỏi các trường thuộc người chơi.
2. Với mỗi nhãn `observed`, ghép đúng khóa `region.field` vào coverage. Mốc đó phải nằm trong một khoảng `reviewed` của khóa. Nếu cùng frame có một ô rõ và một ô mơ hồ, ghi `reviewed` cho mốc của trường đã kiểm và giữ trạng thái từng ô trên nhãn chi tiết. Chỉ ghi những mốc thực sự đã xem.
3. Đối chiếu từng sự kiện. Snapshot trước phải ở frame nhỏ hơn cả mốc đầu khoảng. Snapshot sau phải ở mốc cuối khoảng hoặc muộn hơn. Kiểm lại PTS và vai trò của bằng chứng đối với các trường `*_before` và `*_after`.
4. Khi có terminal, chạy `preflight.py` hoặc validator được cấp. Khi thiếu terminal, tự kiểm theo ba bước trên và ghi rõ chưa chạy validator.

## Trả tệp

Khi yêu cầu theo dõi từng đòn hoặc kỹ năng, thêm các sự kiện `combat_action` vào `labels.json`. Dùng ID riêng mỗi lần ra đòn, track tướng, giai đoạn chuẩn bị, thực hiện, kết thúc và từng lần chạm. Với schema khác được đính kèm, làm theo định dạng của lượt đó và kê các trường không chiếu được. Xem [hợp đồng theo dõi đòn](../.agents/skills/tft-set19-vod-labeling/references/contract.md#per-action-tracks-in-labelsjson) và [kiểm thử chat mới](../.agents/skills/tft-set19-vod-labeling/references/benchmark-protocol.md#fresh-chat-regression-for-skill-updates).

Trả `input.json` theo schema Coach v1 được cung cấp, cùng `labels.json` và `coverage.json` theo hợp đồng đi kèm. Nếu phiên không tạo được file tải xuống, dán từng JSON hợp lệ trong một code block có tên file ở ngay trên. Trả trạng thái đầu vào, danh sách ảnh đã rà, khoảng chưa rõ và lý do. Không đưa kết quả thí nghiệm độ chính xác nếu chưa có bộ chấm độc lập.

Xem [hợp đồng và ma trận](README.md).

### Rà bắt buộc từng frame

Khi yêu cầu rà từng frame hoặc manifest chọn `review_mode: per_frame`, đi theo thứ tự mọi frame native trong từng core, dùng crop gốc và kiểm từng trường đã đăng ký, kể cả khi ảnh trông không đổi. Trong `labels.json`, mỗi cặp trường × frame cần dòng có đúng PTS nguồn và bằng chứng tại frame đó. Phân biệt có giá trị với `obscured`, `ambiguous` hay `not_applicable` đã kiểm từ pixel. Với trường bị che, giữ giá trị null cùng nguyên nhân nhìn thấy, phân biệt lớp ngoài game với HUD không xuất hiện trong game. Điền `reason` cho mọi khoảng coverage ngoài `reviewed`.

Chia core thành lô ngắn liên tiếp nếu cần. Chỉ gộp trạng thái trong `coverage.json`; giữ các dòng bằng chứng từng frame trong `labels.json`. Nếu còn frame chưa mở hoặc chưa kiểm trường đó, ghi `unreviewed` cùng lý do và báo chưa hoàn thành. Chạy cả preflight và strict với `--per-frame` và các `--required-field` đã đăng ký. Đếm đã kiểm và đọc được riêng. Validator kiểm đủ hồ sơ từng frame; dùng nhãn chuẩn để kiểm giá trị và trạng thái có đúng với pixel hay không.
