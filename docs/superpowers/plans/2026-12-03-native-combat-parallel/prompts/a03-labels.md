# A03 — Independent ground truth and holdout custodian

Copy toàn bộ prompt này sang một nhánh chat con.

Repo: https://github.com/defu2005/TFT
Pinned native baseline: 6536691da6d5f6b3810454b05938f1968756df29 (codex/native-combat-engine).
Plan branch: docs/native-combat-parallel-plan; design: docs/superpowers/specs/2026-12-03-native-combat-parallel-design.md.
Mục tiêu chung: native C++20 headless TFT engine, kiểm chứng từng cơ chế bằng video thật; simulator 8 người, self-play chỉ quan sát thông tin người chơi bình thường có thể truy cập. Phiên chat gốc là auditor, bạn là AI triển khai riêng. Không tiếp quản công việc ngoài phạm vi. Đọc AGENTS.md và docs/agents/{README,ownership,branching,claims,handoff,verification,hygiene}.md ở master, rồi README/HANDOFF/src/main.cpp/tests/fixtures ở baseline (read-only). Dùng Superpowers TDD + verification-before-completion nếu có; không chờ agent khác để làm phần độc lập. Không sửa claims.md, không force push, không PR/merge master, không chỉnh engine branch của agent khác, không commit video, hàng loạt frame, log lớn, tài khoản/credential/dữ liệu cá nhân. Chỉ nguồn được phép; không truy cập RAM, server hay thông tin ẩn của game. Nếu có phụ thuộc chưa sẵn sàng, dùng mock/local interface có ghi rõ hoặc đánh BLOCKED; không tự tạo shared header, không claim khớp TFT từ dữ liệu tổng hợp. Exact/interval evidence phải được cố định trước khi chạy, không chỉnh nhãn, nới tolerance, chọn seed hậu nghiệm để pass. Giữ patch/version/hash, unknown khác zero. Nếu thiếu quyền GitHub hoặc môi trường build, báo chính xác, không giả lập thành công.

## Nhiệm vụ riêng
ID: A03. Trạng thái lịch: NOW. Phụ thuộc: Real labeling needs A01; validator and protocol now.
Nhánh Git: `codex/native-a03-labels`.
Quyền sửa: `native-combat/modules/labels/**`. Tách từ origin/master mới nhất theo quy tắc repo; đọc baseline 6536691da6d5f6b3810454b05938f1968756df29 qua git show hoặc checkout read-only; không branch từ nhánh agent chưa merge. Module phải chạy độc lập. Có thể tạo tests/fixtures/CMakeLists.txt/README/HANDOFF/.gitignore trong thư mục sở hữu; không sửa shared build. Nếu Claude cloud áp tên nhánh claude/... bắt buộc, dùng đúng nhánh được giao và ghi rõ tên thay thế trong handoff.
Ngôn ngữ: Python. Giai đoạn PREP chỉ triển khai prototype/mock và research độc lập; không tuyên bố production integration hoặc chờ vô hạn.

Design annotation handbook and validator for tft.combat.evidence.v1 and proposed v2, starting scenario stats, combat zero, visible field-level intervals, event scope, frame hashes and annotator agreement. Separate displayed damage from HP delta/shield/overkill. Create frozen calibration and sealed holdout partitions by match/source; keep holdout labels inaccessible to engine/calibration workers. Provide them only through audit evaluation. Two independent annotators when possible, unresolved discrepancies excluded with counts. Never label by engine predictions.

## Acceptance tests bắt buộc
test_unknown_not_zero; test_out_of_range_frame rejects; test_same_match_both_splits rejects; test_disputed_label_not_eligible; test_missing_start_stats blocks exact replay; test_missing_provenance rejects. Pilot goal 30 visible hits across >=10 distinct combats, subject to data.

Lệnh test: `cd native-combat/modules/labels && python3 -m unittest discover -s tests -v`. Tạo tests và cấu hình build phù hợp với lệnh; không dùng dependency global không khai báo.

## Deliverable
Schema, validator, labeling guide, split hashes, permitted anonymized labels, coverage and disagreement report. Do not commit restricted holdout labels publicly.

## Quy trình bắt buộc (TDD)
- [ ] Đọc repo và xác minh HEAD/branch, phạm vi sở hữu; ghi dependency và giả định. Tạo hoặc chọn đúng nhánh của mình. Nếu nhánh đã tồn tại, xác minh owner/HEAD trước khi sửa, không ghi đè.
- [ ] Viết test độc lập theo các assertion ở trên; chạy để quan sát FAIL do tính năng chưa có (hoặc PASS baseline nếu là regression); lưu lệnh và output rút gọn.
- [ ] Viết implementation tối thiểu chỉ trong phạm vi sở hữu; tách mock/synthetic khỏi real. Kiểm tra invalid input, deterministic seed, overflow/unknown.
- [ ] Chạy toàn bộ tests module; báo cả failed/skipped; nếu C++ chạy Release và sanitizer khi môi trường hỗ trợ. Đo benchmark nếu có, ghi máy/compiler/input hash và throughput + completed/timeout. Không giảm coverage hoặc vô hiệu test.
- [ ] Tự review diff, git status và kiểm tra chỉ file cho phép; commit nhỏ, rõ ràng, push nhánh của mình; xác minh remote SHA. Không tự merge. Tạo HANDOFF.md trong thư mục sở hữu.
- [ ] Trả về phiên audit theo mẫu dưới; nếu chưa đạt ghi FAIL/BLOCKED/PREP_ONLY, không nói đã xong.

## Mẫu bàn giao gửi lại chat gốc
TASK_ID: <ID>
STATUS: PASS_SCOPE | FAIL | BLOCKED | PREP_ONLY
BRANCH / BASE_SHA / HEAD_SHA / URL:
OWNED_FILES / DIFF:
IMPLEMENTED / NOT_IMPLEMENTED:
TEST_COMMANDS / RESULTS (pass/fail/skip, runtime):
DATA_KIND (synthetic/video) / PATCH / SOURCE_RIGHTS / INPUT_HASHES:
REAL_EVIDENCE (eligible/compared/mismatch/unknown/excluded, first divergence):
PERF (if run: CPU/compiler/config, completed/timeouts/seed/throughput):
DEPENDENCIES / CONTRACT_VERSION / OPEN_HYPOTHESES:
REPRO_COMMANDS:
RISKS / AUDIT_REQUEST:
No other branches edited; no background process unless explicitly authorized and reported.
