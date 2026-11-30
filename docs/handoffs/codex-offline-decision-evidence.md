# Cổng Decision Engine cho replay có bằng chứng

Ngày 2026-11-30. Nhánh **codex/offline-decision-evidence**, dựa trên **9c7dfa4e**. Cổng mới dùng timeline Observation V1 và gọi engine hiện có theo chiến lược mặc định sau khi xác minh đủ điều kiện trên đầu vào khai báo. Kết quả offline lưu hành động, điểm, giải thích và evidence ID. Khâu ingest hiện tại và engine dùng cho live tiếp tục vận hành theo đường cũ.

## Điều kiện

- Timeline một trận theo thứ tự thời gian. Cần vàng, HP, level, stage, round, XP, planning và shop có đủ thông tin. Mỗi trường observed cần tham chiếu hợp lệ với tuổi không vượt ngưỡng. Offer đặc biệt cần decoder engine riêng nên cổng trả lý do abstain.
- Knowledge bundle **tft.economy-knowledge.v1** khóa chính xác set, patch, nhãn real/synthetic và tham chiếu luật. Hồ sơ odds, pool, bậc, roster và hằng số kinh tế phải khai báo tường minh. **verified** dành cho bundle real đã được đối chiếu bên ngoài, **synthetic** dành riêng cho test, và **candidate** luôn abstain. Công cụ kiểm tra đối chiếu schema, định danh và hash input. Các tham chiếu là khai báo của người chuẩn bị dataset.
- Context **tft.offline-decision-context.v1** cần cùng trận, cùng nhãn, set/patch, clock và timestamp. Context khai báo patchEvidenceId và từng frame có evidenceId, board, bench, free rolls, mục tiêu và priority cùng số bản bị đối thủ giữ cho từng ô shop. Không có context phù hợp thì abstain. Context cách một mili giây không được chuyển sang frame khác.
- Kết quả engine là phép tái hiện heuristic theo luật đầu vào. Report giữ **accuracy=null** khi thiếu nhãn đánh giá độc lập. Hash ba tệp đầu vào được ghi riêng.

## Chạy

~~~powershell
node scripts/replay-offline-decisions.js timeline.jsonl
node scripts/replay-offline-decisions.js timeline.jsonl --knowledge bundle.json --context context.json
~~~

Test tại **src/ingest/offlineDecisionReplay.test.js** chứa ví dụ knowledge và context đầy đủ cho nhãn synthetic. Có thể dùng CLI không cấp bundle/context để đếm nguyên nhân thiếu trên archive thật.

## Kết quả archive

| Nguồn | Snapshot | Engine đã chạy | Abstain |
| --- | ---: | ---: | ---: |
| file01, 250 ms | 10.787 | 0 | 10.787 |
| file02, 250 ms | 8.561 | 0 | 8.561 |

Cả hai thiếu patch đã kiểm chứng, pha planning và context đúng mốc. Ngoài ra, file01 thiếu HP ở 10.703 snapshot và level ở 10.775 snapshot. File02 thiếu HP ở tất cả snapshot. Report lưu dưới **%LOCALAPPDATA%/tft-capture-evidence/hud-timeline-20261130/** trong hai thư mục aligned-file01 và aligned. Bộ test tổng hợp chạy qua engine với tướng giá 0, giữ giá 0 trong giải thích. Các archive hiện chưa đủ cho G1/G2, G3 chưa có kết quả đánh giá decision thật.
