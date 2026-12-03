# Holdout scout và gợi ý xếp cờ TFT Set 19

Lượt kiểm đủ từng ô có bảng ứng viên, các đoạn VOD đã rà và lệnh chấm riêng. [Bàn giao guard 28 ô](full-board-holdout.md)

Lệnh kiểm sáu clip đã khóa, bản đồ lý do từng ô, kết quả chuyển profile và kịch bản quay ca dương nằm trong [bàn giao nghiệm thu offline](offline-acceptance.md).

Nguồn chấm là Twitch VOD `2947165302` của k3soju, round 4-6. Clip ghép nguyên byte các segment 1080p60 `98.ts` đến `106.ts`, phủ khoảng HLS `[983.633, 1074.650)` giây trên đồng hồ VOD. Các tộc Heartsteel, Pentakill và Juggernaut trên ảnh phù hợp Set 19. Patch 19.1 được suy luận từ nội dung và ngày phát. [VOD k3soju tại 16:32](https://www.twitch.tv/videos/2947165302?t=16m32s) · [Bản vá Riot](https://teamfighttactics.leagueoflegends.com/en-us/news/game-updates/teamfight-tactics-patch-19-1/) · [Điều khoản Twitch](https://www.twitch.tv/p/en/legal/terms-of-service/)

SHA-256 của clip là `eddf29e9db34eb30aeb7eb1d66aea505a4a7f881ce3abc56c6a77752c9fcb3b3`. Frame đếm từ 0 trên video stream index 1, với 5.461 frame và time base `1/90000`. PTS tuyệt đối đầu clip là `94109940`. Dùng bảng PTS trong manifest để ghép log, vì khoảng cách PTS giữa hai frame biến thiên. [Nhãn và hash ảnh](holdout.json)

## Ca chấm

Các khoảng dưới đây là nửa mở, tính theo frame nguồn. Cột về sân mình ghi frame đầu thấy lại sân tím và shop, rồi đến ảnh xác nhận planning. Chấm revision do **vị trí của cùng đối thủ**. Agent tích hợp có thể phát các revision khác nếu kinh tế hoặc dữ kiện chiến thuật khác đổi. Không phát gợi ý xếp cờ trong các khoảng scout đã khóa.

| Ca | Khoảng scout | Về sân mình | Kỳ vọng và giới hạn |
| --- | --- | --- | --- |
| Xem lại A | `[533,565)` và `[1016,1051)`, ảnh 556 và 1048 | 616 / 617 và 1077 / 1079 | **Giữ revision vị trí của A.** Graves ở (0,3), Braum trên bàn ở (2,2). Có thêm một Braum trên hàng chờ. Giữ hai điểm nhìn thấy, bỏ qua việc ghép bản sao theo tên. |
| Đổi A → B trên cùng kiểu sân | A `[533,565)`, B `[566,616)`, ảnh 556, 580 và 604 | 616 / 617 | **0 sự kiện quân đổi ô.** Chuyển chủ bàn, ghi B riêng, giữ cache A. Frame 565 là cảnh nối. Sett của B ở (0,3) không phải Graves của A ở cùng ô. |
| Sao che quân của B | `[614,616)`, đối chứng 604 và 1072 | 616 / 617 | **Bỏ qua so sánh định danh ở (0,3).** Chân và viền ô còn lộ. Sao vàng che thân. Giữ revision từ dữ kiện đã biết khi chỉ mất bằng chứng, không suy ra ô trống. |
| Khung đen khi vào scout | `[532,533)`, đối chứng liền kề 531 và 533 | 616 / 617 | **Bỏ qua chấm chủ bàn, quân và ô ở frame 532.** Nút quay về xuất hiện cùng phần hình sân cũ còn lưu. Replay lấy mẫu thưa có thể không đi qua frame này. |
| Cùng đối thủ có quân đổi ô | Chưa có ca đủ bằng chứng | Chưa có | **Khi có ca thật**, yêu cầu đúng một thay đổi vị trí và tối đa một gợi ý mới trên revision đó. Chỉ yêu cầu đúng một gợi ý khi sân mình đã trở lại planning, ô đích trống được xác nhận và luật đề xuất có đủ bằng chứng. |

Định danh A và B lấy từ nhãn trên đầu chủ bàn, linh thú, hàng HP, cấp và bảng tộc. Cả hai có sân cỏ giống nhau. Linh thú đỏ của A còn xuất hiện ở mép dưới khi B là chủ bàn. Tọa độ nhìn từ phía chủ bàn. Hàng 0 sát giữa, hàng 3 sát hàng chờ. Cột 0 đến 6 từ trái sang phải theo người sở hữu, tức cột 0 nằm bên phải ảnh khi chủ bàn ở đầu xa. `foot_px` ghi điểm đặt chân xấp xỉ trên ảnh 1920×1080 để kiểm lại bằng mắt. Các ô ngoài phần gắn nhãn giữ trạng thái chưa biết. Định danh đã ghi dựa trên phần hình nhân vật nhìn thấy và đối chiếu catalog. [Danh mục Riot Set 19](https://ddragon.leagueoflegends.com/cdn/16.23.1/data/en_US/tft-champion.json)

Nhãn được đọc từ ảnh nguồn trước khi xem bất kỳ đầu ra reader nào. Đây là manifest chấm thủ công `set19-scout-holdout` v1 để đối chiếu với log của nhánh tích hợp. Các phần tử trong `frames` và `cases` dùng cho chấm ngoài luồng. Khi xuất dữ liệu đầu vào thực thi từ nhánh tích hợp, chạy validator của repo cho đầu ra `tft.vod.input.v1` tại đó. [Hợp đồng VOD của repo](../../vod-input-schema.md)

## Tái tạo

Chạy từ gốc repo. Cần Python 3.11+, curl, FFprobe và FFmpeg. Lượt khóa dùng FFmpeg 7.1.5. Thao tác dưới đây ghi clip và PNG vào thư mục tạm ngoài Git.

```bash
holdout=docs/validation/set19-scout-holdout
work=$(mktemp -d)
python3 "$holdout/verify.py" recover "$work/k3soju-scout.ts"
python3 "$holdout/verify.py" verify "$work/k3soju-scout.ts" "$work/evidence"
```

`recover` tải đúng chín segment từ playlist CDN công khai và kiểm SHA-256 trước khi ghi tên clip đích. Nếu Twitch không còn phục vụ đúng byte, dùng bản lưu khớp SHA-256. `verify` kiểm stream, time base và PTS bằng FFprobe, trích ảnh theo frame với FFmpeg `-copyts`, rồi kiểm PTS giải mã và SHA-256 PNG. Nếu FFmpeg khác build tạo PNG khác byte, chạy lại bằng bản 7.1.5 để đối chiếu hash đã khóa. Media giữ ngoài Git.

Agent tích hợp chạy replay **1×** với profile k3soju, ghi JSONL ngoài Git rồi dùng `frame`, `pts` và `time_base` trong manifest để đối chiếu các khoảng. Với mỗi ca, kiểm khóa đối thủ, đếm riêng sự kiện đổi ô và gợi ý xếp cờ mới theo revision. Chạy bổ sung ở stride 1 hoặc đưa từng PNG vào reader để kiểm các frame mù ngắn, vì replay 10 Hz có thể bỏ qua chúng. Các mốc trở về là bằng chứng đầu vào, không phải mốc bắt buộc reader phải phát gợi ý.

```bash
# Các tùy chọn nền tại commit gốc. Thêm tùy chọn scout của nhánh tích hợp khi đã có.
cargo build --locked --release --manifest-path rust/shop-change/Cargo.toml
OMP_THREAD_LIMIT=1 node scripts/replay-set19-hud.js \
  --video "$work/k3soju-scout.ts" \
  --profile scripts/hud-campaign/k3soju-2947165302-set19-holdout.json \
  --config src/data/fixtures/set19-live-game2/auto-context-config.json \
  --combined-pilot --auto-context --stride 6 --max-age-ms 450 \
  > "$work/replay.jsonl"
```

## Khoảng đã rà cho ca đổi ô

Rà nguồn k3soju ở `04:10–41:40` trên ảnh lấy mẫu 2 Hz, dùng nút quay về và cảnh đổi nền để khoanh các lượt scout. Kiểm tra kỹ hơn vùng `16:32–16:42` và `17:33–17:36` tại đoạn 1080p60, cùng `20:55–21:08` ở round 5-3. Các lượt `30:56–31:02`, `31:20–31:27`, `33:01–33:11` và `36:03–36:15` của trận sau cũng có chuyển bàn. Việc lấy mẫu thưa có thể bỏ sót cảnh ngắn.

- Round 4-6 quay lại A có cùng các ô đã xác định. B giữ ô của Sett giữa hai lượt. B khác A dù cùng nền. Round 4-7 có quái và hiệu ứng, nên các hình ở đó không dùng làm cặp đổi ô trong planning 4-6.
- Round 5-3 ghé lại bàn nước trong cùng round. Hình dáng và hiệu ứng của quân ở tuyến trước khác nhau giữa hai lượt, nhưng chân quân quan sát được chưa cho thấy hai ô khác nhau. Cảnh combat và di chuyển qua portal ở các khoảng khác không đủ để gắn nhãn đổi ô planning.
- Các VOD Setsuko và Scarra trả 403 ở playlist CDN sau khi yêu cầu phát công khai trả danh sách chất lượng. Chưa rà được hình của hai nguồn đó. [Setsuko](https://www.twitch.tv/videos/2947013412) · [Scarra](https://www.twitch.tv/videos/2946515910)

Bộ khóa có hai ca chấm hành vi và hai ca kiểm bỏ qua. Còn thiếu một cặp scout xác nhận cùng quân đổi ô và ca gợi ý xếp cờ đầu cuối trên VOD thật.

Đối chiếu hệ tọa độ với pilot, ca Braum/Bard mới và lệnh chạy bộ chấm nằm trong [bàn giao kiểm định đổi ô](real-move-validation.md).
