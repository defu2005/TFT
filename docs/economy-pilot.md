# Kế hoạch triển khai TFT Coach và sử dụng CPU

Mục tiêu v1 là review sau trận. Báo cáo chọn 3–5 mốc mua, roll hoặc lên cấp, kèm trạng thái trước hành động, điều kiện của lời khuyên và frame để đối chiếu.

| Thứ tự | Công việc | Điều kiện nghiệm thu |
|---|---|---|
| 1. Benchmark kinh tế | Chạy giữ cấp, roll và lên cấp rồi roll từ cùng trạng thái. Lưu shard độc lập, có thể chuyển sang máy khác và tiếp tục nếu dừng giữa chừng. | Pilot 1.000 trạng thái × 16 trial × 3 phương án. Kết quả giống nhau khi đổi số worker. Report phát hiện shard thiếu hoặc sai checksum. |
| 2. Replay từ VOD | Chọn clip có rolldown thật. Gắn nhãn từng ô shop, các mốc mua/roll/XP, trạng thái ngay trước hành động và set/patch. Kiểm tra theo schema và script audit. Sau khi đủ dữ liệu, nối snapshot vào engine và xuất review với bằng chứng. | Một clip thật qua kiểm tra media, PTS, ảnh bằng chứng và đối chiếu nhãn. Mỗi nhận xét có frame và luật theo patch. Những mốc thiếu dữ liệu được ghi lý do. |
| 3. Thử sản phẩm | Chạy trên 3–5 ván giữ lại. Người review xét lời khuyên theo thông tin có trước hành động; ghi riêng các trường hợp thiếu ngữ cảnh hoặc khác biệt chiến thuật. | Có ít nhất một quyết định người chơi thấy đáng cân nhắc lại. Báo số mốc được review và số mốc phải bỏ qua theo loại nguyên nhân. |
| 4. Model giao tranh | Chạy mẫu đối chứng trong sim theo cặp bàn. Đổi sao, đồ hoặc vị trí lần lượt. Train predictor nhỏ và đối chiếu trên 30–50 giao tranh VOD trước khi mở rộng. | Có dữ liệu hai bàn trước đánh và kết quả đã xác minh. So với baseline cấp/sao/đồ trên các trận giữ lại. Chỉ tích hợp sau khi kết quả đủ ổn định. |

## Chạy benchmark CPU

Chạy từ gốc repo với Node.js. Thư mục kết quả đặt ngoài Git hoặc trong thư mục capture đã ignore.

```sh
run_dir=/path/to/economy-pilot
node scripts/economy-pilot/run.js init "$run_dir" --scenarios 1000 --trials 16 --shard-size 25
node scripts/economy-pilot/run.js run "$run_dir" --workers 4
node scripts/economy-pilot/run.js report "$run_dir" > "$run_dir/report.json"
```

Job dùng cùng manifest và phiên bản mã trên mọi máy. Với 40 shard trong ví dụ, có thể chạy `--from 0 --to 20` ở máy A và `--from 20 --to 40` ở máy B. `--to` là cận loại trừ. Nếu mỗi máy dùng đĩa riêng, sao chép manifest vào cả hai, tạo thư mục `shards/` và thu các kết quả về máy tổng hợp. Runner kiểm fingerprint và checksum trước khi tái sử dụng shard, report duyệt theo từng shard. Nếu shard hỏng, chuyển nó ra thư mục kiểm tra rồi chạy lại đúng dải đã lỗi. Hai worker chạy trùng có thể công bố một kết quả giống nhau mà không ghi đè. Cơ chế công bố cần filesystem hỗ trợ hard link trong một thư mục.

Đo số worker phù hợp với máy bằng cùng trạng thái và số trial. Với job lớn, ưu tiên thử shard 100–250 trạng thái trước, chọn số worker theo CPU quota và tải đĩa. Bổ sung trạng thái ở các nhóm kết quả đổi chiều theo mức cạnh tranh pool, sau đó chạy seed giữ lại cho các ca gần ngang nhau.

Trên máy Cloud quota 4 vCPU, pilot 48.000 lượt cho báo cáo giống nhau với 1 và 4 worker. Bài tải 100.000 trạng thái × 32 trial × 3 phương án, shard 250 và seed 20261202 mất 8,41 giây với 1 worker, 4,14 giây với 2 worker và 2,48 giây với 4 worker. Mỗi cấu hình chạy một lần, đo lệnh `run` gồm cả ghi shard. Cả ba báo cáo có cùng SHA-256.

## Phạm vi mô phỏng

Pilot định lượng một pha chuẩn bị với dữ liệu **synthetic**. Dùng bảng odds mặc định của repo, ngưỡng giữ 30 vàng, giá mua bằng tier, 4 XP mỗi lần mua, giá roll và giá XP của engine. Ba phương án đều có thể mua tướng mục tiêu từ shop hiện tại nếu vẫn trên ngưỡng vàng. `hold` dừng ở đó. `roll` tiếp tục ở cấp hiện tại. `level_then_roll` mua đủ XP để lên đúng một cấp rồi mới roll. Hai phương án roll dừng khi đủ bản, không còn bản trong pool hoặc không đủ tiền roll và mua một bản.

Các lần roll dùng cùng chuỗi số ngẫu nhiên theo trạng thái và trial giữa hai phương án, rồi ánh xạ vào odds từng cấp. Trong một shop, các bản sao cùng tier được rút không hoàn lại. Khi làm mới, các bản chưa mua trở về pool. Pool đối thủ giữ cố định trong pha chuẩn bị. Scenario thay đổi cấp, tier mục tiêu, số bản cần và mức cạnh tranh. Kết quả đo xác suất mua đủ, số bản, vàng, lãi theo vàng cuối pha, cấp và số lần refresh. Kết quả trung bình mô tả tập scenario đã sinh. Công dụng tăng sức mạnh bàn, sát thương và HP cần một phép kiểm giao tranh riêng.

## Kiểm tra clip thật

Tạo input theo [schema VOD](vod-input-schema.md), với snapshot ngay frame trước onset, ID người thực hiện hành động, năm ô shop, board/bench và ảnh bằng chứng. Dùng Python 3.11+ và `jsonschema`, cùng `ffprobe` khi cấp clip.

```sh
python3 scripts/economy-pilot/audit-vod.py annotated.json --media clip.mp4 --assets evidence
```

Audit kiểm hình dạng, tham chiếu, thứ tự thời gian, SHA-256 và PTS khi có media. Hash ảnh xác nhận byte khớp bản kê. Đọc lại ảnh vẫn cần thiết để xác nhận nhãn và crop đúng nội dung. `ready_for_review` là trạng thái qua kiểm tra đầu vào. Trước khi chạy engine cần hồ sơ luật đã đối chiếu theo patch và ngữ cảnh riêng của quyết định, ví dụ mục tiêu roll hoặc số bản đối thủ giữ. Giữ dữ liệu benchmark synthetic và dữ liệu VOD trong các tập riêng.
