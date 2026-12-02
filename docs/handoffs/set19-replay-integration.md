# Tích hợp replay Set 19

Nhánh tích hợp ghép benchmark `0c249f2`, đường mua XP `d08505b` và kiểm định VOD `17326dd`. Ba nhánh dùng chung mốc freshness `487185c`.

## Kiểm định mua XP từ ảnh

Chạy ở 1×, stride 6, dùng clip trận hai Un33d 1:00:30–1:00:50. File MP4 có SHA-256 `fb337f947c1fc988a475f897b92f42a8ec6728355b92a99cdcc05caabe62b3e3`, khớp fixture. Dùng profile trận hai có vùng HP hiệu chỉnh và mức dự trữ 20 vàng từ config XP.

```sh
cargo build --release --locked --manifest-path rust/shop-change/Cargo.toml
OMP_THREAD_LIMIT=1 node scripts/replay-set19-hud.js \
  --video "$UN33D_GAME2_CLIP" \
  --profile scripts/hud-campaign/un33d-2946880569-game2-1080p.json \
  --config src/data/fixtures/set19-live-xp/hud-config.json \
  --planning-clip --xp-pilot --stride 6 --rust-shop-guard > xp-1.jsonl
```

Để chấm trace, truyền `--manifest` cho lệnh `summarize` của benchmark và khai báo ca `xp` với `fixture` là `set19-live-game2`, `actions` là `["buy_xp"]`. Nhãn chỉ dùng sau khi phát xong replay. Xem cú pháp trong [bàn giao benchmark](set19-replay-benchmark.md).

Ở một lượt chạy, cả 7 giao dịch mua XP đều có gợi ý đúng giá 4 vàng còn hiệu lực khi người chơi mua. p95 ảnh đến gợi ý là 64 ms. Bộ chấm vẫn đánh dấu hồi quy vì hai gợi ý lấy từ ảnh trước giao dịch phát tại hoặc sau mốc giao dịch.

| Frame giao dịch | PTS gốc | Frame OCR cũ | Gợi ý đến so với giao dịch |
| --- | ---: | ---: | ---: |
| 536 | 3702966000 | 534 | +15 ms |
| 567 | 3703483000 | 564 | Cùng mili giây theo đồng hồ log |

Ở bản tích hợp ban đầu, detector chỉ kiểm tra thay đổi shop. Giao dịch XP giữ nguyên shop khiến OCR ảnh cũ có thể lọt trước khi mẫu HUD mới về. Xem mục sửa gợi ý XP dưới đây để đối chiếu kết quả sau sửa.

## Kiểm định dữ liệu và hồi quy

Hai fixture Setsuko và k3soju qua kiểm tra Draft 2020-12 trên nhánh tích hợp. Số liệu OCR của agent dữ liệu nằm trong [bàn giao holdout](set19-vod-holdout.md). Ca khẩn cần theo dõi là thẻ Kai’Sa bị nhấc ở k3soju frame 396 khiến ô có quân được đọc thành trống.

Kiểm thử trên nhánh tích hợp đạt 229 Node và 34 Python. Năm test Python Set 18 bỏ qua vì thiếu bộ ảnh. Bản Rust release build thành công.

Benchmark bốn ca cũ đều đạt trên nhánh tích hợp: mua Varus, roll 2 vàng, roll 0 vàng và detector Scarra. Báo cáo chuẩn nằm ở `/workspace/scratch/set19-integration-check/classic/`, cùng trace và tóm tắt XP ở thư mục cha.

## Sửa gợi ý XP cũ sau tích hợp

Bộ dò đồng bộ đọc vùng ảnh vàng, cấp và XP ở mỗi frame nguồn khi bật `--xp-pilot`. Khi một vùng thay đổi đủ lớn, Node thu hồi gợi ý và từ chối OCR có PTS trước frame thay đổi. Tín hiệu hình ảnh chỉ đánh dấu mốc mất hiệu lực. Giá trị vàng/cấp/XP vẫn đến từ OCR. Có thể có tín hiệu khi HUD bị che hoặc có hiệu ứng hình ảnh, vì vậy các ca này ưu tiên thu hồi và chờ bằng chứng mới.

Khôi phục thêm clip trận một ở VOD 25:40–25:50, SHA-256 `629d00d628648a4ce3b2cb4eeaa2e7c00b4b178d1def286ddae52f40913c5e98`. Dùng profile `un33d-2946880569-game1-xp-1080p.json` và fixture `set19-live-xp` khi chấm. Lệnh phía trên vẫn dùng được cho trận hai. Cờ `--xp-pilot` tự bật detector và cần bản Rust release.

| Clip | Lượt đo | Giao dịch có gợi ý mới sau lần mua trước | Gợi ý từ ảnh cũ phát tại hoặc sau giao dịch | p95 ảnh → gợi ý |
| --- | ---: | ---: | ---: | ---: |
| Un33d trận một | 1 | 11/11 | 0 | 71 ms |
| Un33d trận hai | 1 | 7/7 | 0 | 112 ms |
| Un33d trận hai | 2 | 7/7 | 0 | 54 ms |

Ở trận hai, mẫu frame 534 và 564 từng lọt qua đã được loại với lý do `economy_changed`. Khi thu hồi trùng mili giây với giao dịch, bộ chấm tính gợi ý đã hết hiệu lực tại mốc đó. Chỉ số gợi ý mới trước giao dịch trong bảng giúp đối chiếu riêng khả năng phát gợi ý kịp thời. Kết quả áp dụng cho các giao dịch đã gắn nhãn của hai clip.

## Sửa ô trống giả khi thẻ tướng bị nhấc

Bộ đọc ô trống kiểm thêm độ lệch cục bộ của từng ô con trong chữ ký 8×8. Một góc bị thẻ lấn có thể vẫn đạt điểm khớp toàn ảnh, nên trường hợp này giữ trạng thái chưa đọc được.

Trên holdout k3soju đã khóa nhãn, số ô có tướng bị nhận nhầm thành trống giảm từ 1/91 xuống 0/91. Ô trống thật giữ 9/9 và shop đầy đủ giữ 14/19. Mẫu frame 396 (PTS 72067410) trả trạng thái chưa đọc được. Frame 397 đọc lại Kai’Sa và frame 401 nhận ô trống sau giao dịch. Độ bao phủ trạng thái ô thay đổi từ 98/100 xuống 97/100 vì mẫu thẻ bị nhấc được giữ chưa biết.

Một biến thể còn tồn tại khi thẻ rời hẳn vùng chữ ký. Ở frame 531, Miss Fortune bị nhấc ra ngoài vùng kiểm tra và nền ô khớp với ô trống thật. Ca này cần quan sát vùng rộng hơn hoặc đối chiếu theo thời gian.

Setsuko giữ 80/80 kiểu ô đúng và 16/16 shop đầy đủ. Cả hai lượt holdout nhận đủ 200/200 mẫu. Benchmark hồi quy sau sửa đạt roll 0 vàng, roll 2 vàng và Scarra. Ca mua Varus trong lượt chạy cùng các phép đo khác phát một OCR cũ sau khi tooltip che bench. Hai lượt Varus chạy riêng đều đạt. Tín hiệu che bench vẫn dựa vào OCR, nên đây là trường hợp còn cần theo dõi.

Sau hai thay đổi, kiểm thử đạt 230 Node, 10 Rust và 36 Python. Năm test Python Set 18 bỏ qua vì thiếu bộ ảnh.

## Bench theo frame nguồn và thẻ bị kéo khỏi ô

Với cấu hình `purchaseMode: "visible_bench"` và `--rust-shop-guard`, worker detector kiểm chữ ký ô bench ở mỗi frame nguồn. Khi không còn thấy ô trống, replay thu hồi gợi ý mua và loại OCR từ trước mốc mất bằng chứng. Khi ô hiện lại, replay cần mẫu OCR mới và kết quả ô trống khớp giữa hai đường. Các sự kiện `benchVisibilityChange` giữ PTS nguồn và độc lập với phiên bản shop.

Trên ba lượt Varus 1× ở 10 Hz, cả ba phát gợi ý trước tooltip, thu hồi ở frame 514 (PTS `652599000`) sau lần lượt 0, 1 và 0 ms, và có 0 gợi ý cũ phát từ mốc che. p95 từ ảnh đến gợi ý là 91, 72 và 61 ms. Dùng lệnh chạy Varus ở [bàn giao bộ đọc shop](../set19-shop-reader.md), hoặc chạy benchmark `--repeat 3 buy`.

Profile k3soju có thêm vùng tìm viền tên thẻ bị kéo. Khi viền thẻ cho thấy một ô nguồn chưa đọc được, bộ đọc giữ ô đó ở trạng thái chưa biết dù biểu tượng ô trống hiện rõ. Với Miss Fortune, frame 531 (PTS `72269910`) nay trả chưa đọc được, frame 532 đọc lại tướng, frame 535 báo ô trống sau mua. Ca tương tự với Zac ở frame 1071 được chặn, và ô được đọc trống sau mua ở frame 1076. Thẻ ngoài vùng tìm hoặc không còn viền đủ rõ vẫn nằm ngoài khả năng của phép kiểm này.

Bộ chấm holdout k3soju vẫn nhận đúng 9/9 ô trống thật, 0/91 ô có tướng bị báo trống và 14/19 shop đầy đủ. Lượt chạy 10 Hz nhận 199/200 mẫu và giữ đủ cả 20 snapshot có nhãn. Mẫu bị bỏ không có nhãn.

## Độ bao phủ HUD trên đoạn 70 giây

Dùng VOD Un33d `2946880569` ở 1:00:30–1:01:40, ghép phần khởi tạo MP4 với bảy fragment HLS 1080p60. SHA-256 là `966e6be248f496032eb5154c4281e0e184d38dc451b1b6d6cd8ea5333f6a980b`. Nguồn có 4.200 frame và time base 1/1.000.000. Replay HUD 1× ở stride 6 nhận 700/700 mẫu, không bỏ mẫu và p95 nhận dạng 64,45 ms. Bộ đọc báo 84 mẫu round 3-7 và 616 mẫu round 4-1.

```sh
OMP_THREAD_LIMIT=1 python3 scripts/read-set19-vod-hud.py \
  --video "$UN33D_GAME2_70S" \
  --profile scripts/hud-campaign/un33d-2946880569-game2-1080p.json \
  --stride 6 > game2-70s-hud.jsonl
```

Có 584/700 mẫu đủ các trường kinh tế và XP, 161/700 mẫu đủ kinh tế, shop và giá roll, và 0/700 mẫu có quan sát bench do profile này chưa cấu hình ô bench. Đây là độ bao phủ trường OCR, chưa chấm chính xác theo nhãn. Đoạn dài có nhiều pha. Cần nhận diện pha và góc nhìn, cùng profile bench cho sân này, trước khi dùng đoạn đó để chấm gợi ý mua, roll và XP trong một luồng.

Kiểm thử sau cả hai thay đổi đạt 231 Node, 10 Rust và 37 Python. Năm test Set 18 bỏ qua vì thiếu bộ ảnh. Benchmark roll 2 vàng, roll 0 vàng và Scarra đều đạt.
