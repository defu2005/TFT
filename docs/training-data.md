# Dữ liệu huấn luyện Set 19

Bộ xuất đọc [schema VOD](../schemas/tft.vod.input.v1.schema.json) và tạo các dòng JSONL theo [schema mẫu học](../schemas/tft.training.example.v1.schema.json). Mỗi dòng mô tả một hành động mua tướng, roll hoặc mua XP. Dữ liệu thí điểm dùng nhãn từ các clip Set 19.1 đã khóa trong repo và hai fixture tổng hợp.

| Khối | Nội dung |
|---|---|
| `features` | Snapshot đã liên kết trước hành động. Chỉ khối này đi vào vector feature. Quan sát giữ `status` và `value`. |
| `label` | Hành động, trạng thái bằng chứng, mốc đầu hoặc khoảng giới hạn, chi tiết giao dịch và snapshot sau hành động nếu có. Một lần mua có thể có `details.shop_slot.value` từ 1 đến 5. |
| `provenance` | Loại dữ liệu, VOD, trận, người chơi đã giả danh, set, patch, hash clip, time base, frame/PTS trước hành động và bảng chứng cứ. `feature_evidence` ánh xạ đường dẫn thành ID chứng cứ. `masked_features` ghi đường dẫn đã chuyển về chưa đọc. |
| `manifest.json` | SHA-256 từng JSON đầu vào và từng tệp JSONL, phân tập theo VOD, số mẫu theo hành động và trạng thái nhãn, và lý do bỏ mẫu theo clip. |

Snapshot trước hành động phải sớm hơn mốc đầu của nhãn ở cả frame và PTS. Với nhãn thời gian dạng khoảng, dùng biên đầu. Dữ liệu đầu vào chỉ trỏ sang frame quan sát đến thời điểm snapshot. Trường dính bằng chứng ở frame muộn hơn hoặc chỉ có dẫn chiếu không kèm frame được chuyển sang `{"status":"untested","value":null}`. Tên asset và lý do đọc chỉ xuất hiện trong thông tin kiểm toán. Có thể truy vết `evidence_ids` từ nhãn và snapshot sau hành động ở bảng `provenance.evidence`. Trình kiểm replay dựng lại hình dạng snapshot từ feature và chứng cứ để kiểm tra lại kiểu dữ liệu và thứ tự thời gian.

Ô shop trống quan sát được giữ `{"status":"observed","value":{"kind":"empty"}}`. Ô bị che hay chưa đọc giữ `value:null` với trạng thái tương ứng. Giá roll quan sát được bằng 0 có nghĩa là lượt roll miễn phí. Đội hình đầy đủ có thể xác nhận một danh sách rỗng hoặc đủ chín vị trí hàng chờ. Đội hình đọc một phần giữ các quân đã thấy. Trình huấn luyện có thể yêu cầu `observed` cho đầu vào đã xác minh.

Cùng VOD, cùng ID trận hoặc cùng hash clip thật được gom vào một nhóm liên thông. Bốn VOD thí điểm giữ phân tập đã định. Nhóm bổ sung dùng hash phân bổ ổn định theo ngưỡng 70/15/15. Một lần xuất có các nhóm khác nhau nối vào hai phân tập thí điểm sẽ báo lỗi. Clip mới thiếu cả VOD chung lẫn ID trận chung với clip cũ có thể chứa cùng một trận, nên người lập dữ liệu cần điền các ID đã xác minh. Fixture tổng hợp luôn nằm ở `synthetic.jsonl`.

## Chạy bộ xuất và kiểm tra CPU

Cần Python 3.10+ và `jsonschema`. Các lệnh dưới đây chạy từ gốc repo. Mỗi lệnh tạo thư mục đầu ra mới để các lượt chạy giữ nguyên đầu ra của nhau.

```sh
python3 -m pip install 'jsonschema==4.26.0'

work="$(mktemp -d)"
python3 scripts/export-training-dataset.py --output "$work/dataset"
python3 scripts/run-training-replay.py --dataset "$work/dataset" --output "$work/job-a" --seed 19
python3 scripts/run-training-replay.py --dataset "$work/dataset" --output "$work/job-b" --seed 19
cmp "$work/job-a/job.json" "$work/job-b/job.json"
cmp "$work/job-a/replay.jsonl" "$work/job-b/replay.jsonl"
python3 -m unittest discover -s scripts -p test_tft_training_data.py -v
```

Có thể lặp `--input path/to/input.json` để chỉ định bộ clip và lặp `--split` để giới hạn lượt replay. CPU replay đọc các quan sát đã trích, kiểm hash và phân tập, rồi chạy từng clip theo PTS. Seed xác định thứ tự clip. `job.json` ghi SHA-256 manifest, đầu vào theo phân tập, cấu hình, trạng thái và SHA-256 đầu ra. `replay.jsonl` ghi trường bị che do bằng chứng muộn, bàn chờ đầy đã xác minh và đối chiếu giao dịch khi đủ vàng, giá và XP quan sát được. Trạng thái `unknown` nghĩa là thiếu quan sát để đối chiếu. Các mục đối chiếu giao dịch phục vụ kiểm tra dữ liệu sau replay.

## Phạm vi dữ liệu thí điểm

| Tập | Clip thật đã khóa | Dòng | Nhãn |
|---|---:|---:|---|
| Train | 4 | 5 | 1 mua tướng, 2 mua XP, 2 roll. Cả 5 quan sát được. Hai trận trong cùng một VOD. |
| Validation | 1 | 3 | 3 roll Scarra suy ra từ shop đổi và vàng giảm. |
| Test | 2 | 8 | 1 mua tướng và 1 roll k3soju, 6 mua XP Setsuko. Cả 8 quan sát được. |
| Synthetic | 0 | 4 | 2 mua tướng, 1 mua XP, 1 roll. Có roll miễn phí, XP tăng 4, đủ chín ô hàng chờ và trường timer tham chiếu frame muộn. |

Bộ xuất xem 61 event trong 7 clip thật. Có 34 event hành động thiếu snapshot trước đã liên kết và 11 event UI ngoài phạm vi. CPU replay chạy 16 dòng thật từ 7 clip và 4 dòng tổng hợp từ 2 fixture. VOD được chia theo các clip đã khóa nên kết quả chỉ xác nhận hợp đồng dữ liệu và các ca thử. Kiểm định mô hình cần nhiều VOD độc lập và nhiều nhãn quan sát được cho cả ba hành động. Mã băm và PTS của media đến từ hồ sơ VOD. Trình xuất kiểm cấu trúc, các điểm PTS đã lưu và liên kết chứng cứ trên JSON. [Hồ sơ và giới hạn nguồn VOD](vod-input-schema.md)


### Kiểm lại mốc trước hành động

Tái tạo 48 ảnh Setsuko và 56 ảnh k3soju từ hai clip nguồn khớp hash. Ở mỗi cặp dưới đây, mốc gắn link có cùng vàng, cấp và XP hiển thị với ảnh ngay trước mốc thay đổi, và không có event đã gắn nhãn xen giữa. Reroll k3soju còn có cùng shop ở frame 492 và 493, rồi shop đổi và vàng giảm ở frame 494. Link mô tả **trạng thái hiển thị trước thay đổi**, không xác định chính xác thời điểm người chơi nhấn nút. Các event khác giữ nguyên. [Nguồn, mốc, lệnh tái tạo](handoffs/set19-vod-holdout.md)

| Nguồn | Snapshot → mốc thay đổi đầu tiên |
| --- | --- |
| Setsuko mua XP | 354→356, 360→363, 408→412, 426→429, 432→437, 480→484 |
| k3soju roll | 492→494 |

Bảy nhãn mới vào tập test đã khóa theo VOD. Màn hình Settings trong đúng hai trận xác nhận patch 19.1. Chứng cứ build nằm ở một đoạn riêng và xuất dưới provenance chung của trận. Mốc trước thao tác và dữ kiện quyết định vẫn lấy từ clip holdout. Tập train chưa thay đổi. [Đánh giá ranker](handoffs/set19-offline-ranker.md)
