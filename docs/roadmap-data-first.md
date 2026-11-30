# Roadmap data-first — đề xuất cho TFT Coach

Đây là lộ trình thay thế về ưu tiên, chưa phải biên bản nghiệm thu. Bảo toàn lịch sử `roadmap.md`. Không thay claim hoặc giao việc cho agent đang hoạt động. Mỗi gate có báo cáo gắn commit, schema, nguồn, số mẫu, lỗi, chi phí và giới hạn. Ưu tiên offline/test được phép; điều kiện sử dụng game thật phải xác định trước.

| Gate | Đầu ra tối thiểu | Điều kiện qua |
|---|---|---|
| G0 Nền dữ liệu | Contract V1, audit, replay, manifest/source ledger design | Test mới + regression, một record tổng hợp được audit và replay; chưa coi là dữ liệu thật |
| G1 Nguồn thật | 3–5 phiên nhỏ của nguồn được phép, raw evidence + provenance, nhãn mù cho gold/level/HP/stage/shop | Có từng trường với null đúng, set/patch xác định, không tự điền, báo độ phủ/độ đúng theo trường và độ trễ. Chốt mục tiêu với user |
| G2 Dataset | Chuẩn hóa A/B, timeline, match boundaries, capture replay, event labels | Tái hiện một trận giữ lại không rò rỉ thời gian; phân biệt unknown/empty; kiểm xung đột, time alignment; so 2 nguồn nếu có |
| G3 Game content + evaluation | Patch bundle đúng, replay-real không giả lập; đánh giá heuristic hiện có và fight-v1 | Train/dev/test tách theo trận/patch/nguồn; công bố coverage và label count. Combat tối thiểu 30 ván đủ chuẩn theo scorer hiện có; baseline, CI, calibration |
| G4 Models | Sửa combat dựa sai lệch thật, policy có kiểm định, chọn model theo cost/accuracy | So với baseline trên tập giữ lại, không dùng lại test để tuning; báo sai số và trường hợp abstain |
| G5 Product | Coach offline, sau đó tích hợp in-match nếu được phép | Chất lượng và latency đầu cuối theo ngưỡng đã duyệt; xử lý nguồn stale/missing; không tự thao tác game |

## Công việc ưu tiên ngay

P0 — Người điều phối + data/ingest: duyệt contract, giao một owner mỗi dataset. Chọn 1 nguồn có quyền rõ ràng, không phụ thuộc giả định root. Ghi mẫu thực (có thể video người dùng tự ghi, log/export chính thức) kèm nguồn gốc, lập nhãn độc lập, báo cáo thiếu. Xây producer adapter nhỏ trước fusion. Sửa evidence ledger và giới hạn lưu. Đo trên K40 nếu dùng screen capture hợp lệ; không cần chờ hoàn thành mọi trường mới kiểm thử.

P1 — HUD: dùng 23 log đã bàn giao như candidate; không coi log OCR là nhãn chuẩn. Kiểm từng trường và cập nhật set/patch; thu ít mẫu mới có nhãn tốt hơn mở rộng VOD mù. Ghi rõ khác biệt giữa campaign kinh tế và fight-v1. 
P1 — Engine: phối hợp patch bundle với sim, không sao chép các bảng chưa xác minh. Tích hợp timeline và chất lượng khi đã có claim; giữ nguyên legacy trong lúc migration.
P1 — RAM: giữ Lab hợp nhất hiện có; fixture/metadata chỉ là diagnostic; nếu có export được phép thì ánh xạ contract, không làm đường găng phụ thuộc vào số byte.
P2 — Sim: giữ checkpoint và kết quả, chờ dataset đủ điều kiện; làm kiểm định baseline/case lỗi, không mở thêm vòng huấn luyện lớn trước G2/G3.
P3 — Product: giao diện phân tích sau khi cổng dữ liệu đạt.

## KPI đề xuất, không phải kết quả hay cam kết

- Coverage = giá trị quan sát hợp lệ / số cơ hội quan sát đã gắn nhãn; báo missing/occluded/unsupported riêng.
- Precision = đúng / giá trị đã phát ra trên nhãn độc lập. Đếm sai tự tin, không loại lỗi khỏi mẫu số. Báo n, CI, từng field, từng nền tảng. Mục tiêu pilot đề xuất >=99% precision và >=95% coverage cho các trường kinh tế nhìn thấy; ưu tiên không phát giá trị đoán. User duyệt trước khi dùng làm gate.
- Mục tiêu độ trễ 250 ms theo handoff là mục tiêu ứng viên, chỉ áp cho luồng được phép thời gian thực. Đo p50/p95/p99 từ capture đến publish và đến consumer, tỷ lệ drop/stale. Offline throughput đo riêng. Không hứa 100% mọi trường hoặc mọi process.
- Match/event completeness, timeline monotonic, session integrity, version/patch correctness. Tách hoàn toàn metric fixture, synthetic, data thật.
- Combat: accuracy/calibration và sai số so baseline cost-star, CI theo game; policy: outcome và sai lệch theo quyết định, không chỉ teacher agreement.

## Chiến lược Git

Base tích hợp 013450a (master), nhánh mới data-first. Không sửa trực tiếp master hay branch agent. Đọc diff theo commit thay vì merge cây dữ liệu lớn. Giữ nhánh RAM 0286a5b, HUD data 1b4c468, sim b89b2af và clone results riêng cho tới gate tương ứng. Thực hiện PR nhỏ sau review và đủ test. Không tự sửa bảng claim. 
