# Nghiệm thu offline Scout Set 19

Bộ kiểm giữ ba nguồn kết quả riêng. Trace `manual-labels` chạy cache từ nhãn ảnh. Trace 1× từ VOD thật kiểm bộ đọc và guard trên từng clip. Fixture pixel dựng riêng kiểm đường dương từ hai roster đủ 28 ô đến một gợi ý ở sân mình. [Nhãn, VOD và lệnh khôi phục](README.md) · [Fixture và replay 1×](../../handoffs/set19-scout-positioning.md#chạy-lại)

## Kiểm clip và nhãn đã khóa

Chạy từ gốc repo. Đặt sáu bản MPEG-TS gốc trong thư mục media, tên tệp giống tên manifest và đuôi `.ts`. Dùng `verify.py recover` ở từng manifest để tải lại, hoặc dùng bản lưu đã khớp SHA-256. FFmpeg 7.1.5 tái tạo hash PNG đã khóa. Lệnh dưới đây chạy offline và dừng khi thiếu clip, lỗi hash, PTS, tham chiếu ảnh hoặc lỗi chấm.

```bash
d=docs/validation/set19-scout-holdout
python3 "$d/verify-locked.py" --media-dir "$media" --output "$run/verified" > "$run/summary.json"
python3 "$d/verify-locked.py" --labels-only --output "$run/labels" > "$run/labels-summary.json"
```

Lượt dùng media gốc xác minh sáu hash clip, PTS của 11.461 frame và 60 hash PNG. Lượt `--labels-only` báo `mediaVerified: false` và 0 ảnh đã kiểm hash. Mỗi thư mục ca có `coverage.json`, trace `manual-labels.jsonl` và `score.json`. Ba manifest có ứng viên được ghi thêm `candidate-audit.jsonl`. Chấm trace từ cache xác nhận bốn đối chứng trên holdout ban đầu, Bard từ bench vào bàn, Braum đổi ô ở hàng trước, ứng viên Graves, scout lại chủ sân xanh, đổi sang chủ sân cam và cảnh bench sân vàng. Cả 10 ca có 0 `scoutMove` và 0 gợi ý vị trí theo guard pilot.

Mỗi frame trong `coverage.json` có 28 ô theo tọa độ chủ bàn và mã lý do cho từng ô chưa biết. Số biết gồm ô có danh tính đã xác minh và ô có bằng chứng trống. `unlabelled` là ô thưa nhãn của bộ cũ. `identity_obscured` là ô đã thấy chân hay đế quân nhưng hình che danh tính. Các mã khác bám theo lời chứng đã đóng băng. `mixed_occlusion` giữ nguyên sự nhập nhằng giữa các lớp che. Ô bench nằm ngoài lưới.

| Clip | Frame nhãn | Ô biết | Ô chưa biết theo lý do |
| --- | ---: | ---: | --- |
| Holdout ban đầu | 20 | 7 | Thiếu nhãn 551, che danh tính 2 |
| Bard bench | 6 | 5 | Thiếu nhãn 163 |
| Braum đổi ô | 14 | 28 | Thiếu nhãn 364 |
| Graves sân portal 2-6 | 7 | 158 | Chồng lớp 34, giao diện 1, chưa xác minh trống 3 |
| Hai chủ sân 4-5 | 8 | 114 | Hiệu ứng che 8, thiếu danh tính 4, chồng lớp 4, mơ hồ mô hình hoặc biên ô 38, thiếu hiệu chuẩn sân nhà 56 |
| Sân vàng 5-4 | 5 | 84 | Chuyển cảnh 28, thiếu danh tính 16, mô hình che 8, giao diện 4 |

Số ô tính trên từng frame, kể cả cùng một tọa độ lặp ở nhiều frame. Không frame nào có đủ 28 ô đã biết. [Các mốc và ảnh gốc](full-board-holdout.md)

## Kiểm đường chạy 1×

Các lượt dưới đây dùng runtime `1a8c1ce`. Sau khi kiểm thêm clip Un33d, tổng bộ nguồn gồm 7 clip, 13.261 frame gốc và 66 ảnh đã đối chiếu hash.

| Nguồn | Kết quả |
| --- | --- |
| Fixture pixel dựng | 444 frame, đúng 1 đổi ô Varus và 1 gợi ý Galio, guard mở ở frame 273, gợi ý dùng mẫu 282. [Lệnh chạy](../../handoffs/set19-scout-positioning.md#chạy-lại) |
| Un33d | 1.800 frame, đúng 2 điểm có nhãn Gragas và 4 điểm âm, 0 đổi ô và 0 gợi ý vị trí. [Lệnh chạy](../../handoffs/set19-scout-positioning.md#chạy-lại) |
| Braum | 600 frame, đúng cả hai ô có quân và hai ô trống ở mốc đổi vị trí 288–289. Roster một phần, 0 đổi ô và 0 gợi ý vị trí. [Lệnh chạy](../../handoffs/set19-braum-scout-replay.md#tái-tạo) |
| Hai chủ sân và về planning | 1.800 frame, đúng chủ sân ở sáu mốc scout, guard mở lại tại 805 và ở hai mốc đã khóa. Guard đóng ở bốn mốc kéo quân và toàn bộ 600 frame cuối. Có 0 đổi ô và 0 gợi ý vị trí. [Lệnh chạy](../../handoffs/set19-scout-return-planning.md#chạy-lại) |

## Chuyển profile sang clip độc lập

Giữ nguyên profile HUD và Scout round 4-5 đã hiệu chỉnh trên sân nhạc xanh và sân rồng cam. Chạy 1× trên clip round 2-6 sân portal của cùng VOD, dùng clip có nguồn và khung hình khóa riêng. Các mốc round 2-6 nằm ngoài mẫu hiệu chỉnh. Lượt kiểm này đo phản ứng trên sân ngoài profile. [Profile và mốc hiệu chỉnh](../../handoffs/set19-scout-return-planning.md) · [Nhãn clip portal](k3soju-portal-26.json)

```bash
p=scripts/hud-campaign
OMP_THREAD_LIMIT=1 node scripts/replay-set19-hud.js --video "$media/k3soju-portal-26.ts" \
  --profile "$p/k3soju-2947165302-round45-planning.json" \
  --scout-profile "$p/k3soju-2947165302-two-owners-scout.json" \
  --config "$run/combined.json" --auto-context --combined-pilot \
  --stride 6 --max-age-ms 450 > "$run/portal-transfer.jsonl"
node "$d/score.mjs" "$d/k3soju-portal-26.json" "$run/portal-transfer.jsonl"
```

Trace có đủ 1.200 bản ghi board và 1.200 context. Có 98 frame nhận ra view scout nhưng thiếu round, 1.102 frame thiếu xác nhận view, và không frame nào đủ điều kiện mở guard. Bộ đọc khớp 0/5 mốc có chủ bàn và Graves. Replay tạo 0 `scoutMove` và 0 gợi ý. Bộ chấm báo ca âm đạt yêu cầu về số sự kiện và trả mã 1 vì cả năm mốc danh tính quân bị bỏ sót. Số mẫu này đo guard đóng an toàn khi chuyển clip. Khả năng nhận diện bàn trên sân khác vẫn chưa được xác nhận.

## Quay ca dương thật

Cần một bản quay Set 19 1920×1080 ở 60 fps gốc của một trận có hai người phối hợp hoặc một VOD đã có đầy đủ tình huống sau. Lưu clip liên tục từ trước lần scout đầu qua ít nhất một lần mở guard sau khi trở về. Giữ tệp nguồn, FPS, time base và PTS. Ghi round, dấu chọn chủ bàn, dấu sân, nút quay về, shop, bộ đếm và thao tác đang xảy ra. Đưa ảnh hiệu chỉnh riêng khỏi khoảng và frame chấm.

1. Ở sân nhà, đặt một Galio ở hàng trước cột 4. Giữ cột 3 trống và rõ tâm ô. Xoay camera về hướng chuẩn trước lần scout.
2. Scout đối thủ A trong cùng pha planning. Đối thủ đặt đúng một Varus ở hàng sau cột 1. Giữ hình đủ lâu để đọc 28 ô. Khóa từng ô có quân và từng ô trống, kể cả ô đích cột 5. Mỗi ô có ảnh hoặc mô tả chứng cứ.
3. Quay về sân nhà để tách hai lượt scout. Đối thủ A chuyển Varus từ cột 1 sang cột 5 trong cùng hàng sau và giữ nguyên 26 ô còn lại. Scout lại A, xác nhận lại đủ 28 ô, bao gồm ô cũ trống. Thu hai lượt trong dưới 12 giây và tránh kéo quân, tooltip, portal hoặc combat che mốc chấm.
4. Về sân nhà khi planning còn hoạt động. Giữ Galio và ô cột 3 đứng yên để khóa bằng chứng nguồn và đích. Với tọa độ pilot của kịch bản này, kỳ vọng đúng một `scoutMove` Varus từ `(0,1)` đến `(0,5)` và đúng một gợi ý Galio từ `(3,4)` đến `(3,3)`, gắn điều kiện `if_facing_scouted_opponent`. Các cột lấy theo phía chủ bàn trong từng ảnh.
5. Quay các đối chứng riêng gồm scout lại A khi cả bàn giữ nguyên, scout sang B, che một ô trong cặp scout, và về sân nhà trong khi kéo quân hoặc đã sang combat. Mỗi ca khóa view, pha, chủ bàn và lý do guard đóng. Nếu scout A vừa có đổi ô rồi chuyển sang B trước khi về sân nhà, hành vi mong đợi là không phát gợi ý dùng bằng chứng cũ của A. Ghi riêng ca sau nếu muốn chấm pha đối thủ đã đổi ô hợp lệ trước khi chuyển chủ.
6. Trước khi tạo profile hoặc chạy detector, khóa hash media, hash ảnh PNG, frame và PTS gốc, tập 28 ô của hai mốc scout, ảnh sân mình và cửa sổ gợi ý. Dùng manifest theo cấu trúc [clip Braum](k3soju-braum-move.json) và [clip đủ danh sách ô](k3soju-two-owners-45.json), với `move.guard_28: true`, `expected_position_delta: 1`, `expected_new_position_suggestions: 1` và `suggestion_window` nửa mở trong planning. Thêm đối tượng `position` như bên dưới trong ca dương. Dùng nhãn chủ bàn ở cả hai tọa độ, rồi chạy `verify.py verify`, `board-audit.mjs` với tập `candidates` và `score.mjs` trên trace 1×. Trình chấm kiểm `selfBoardAt` khớp PTS và time base của ảnh sân mình đã quan sát có Galio và ô đích trống.

```json
{
  "unit": "galio",
  "from": {"row": 0, "col": 4},
  "to": {"row": 0, "col": 3},
  "condition": "if_facing_scouted_opponent"
}
```

Fixture pixel dựng đã cho 1 đổi ô và 1 gợi ý ở 444 frame. Bằng chứng VOD hiện có gồm đổi ô Braum khi roster còn một phần, guard mở đúng sau khi trở về sân mình và guard đóng ở cảnh kéo quân và combat. Nghiệm thu ca dương trên nguồn thật vẫn cần bản quay có cả hai roster đủ 28 ô, profile đọc đúng round và sân, cùng bằng chứng Galio và ô đích trống sau khi trở về.
