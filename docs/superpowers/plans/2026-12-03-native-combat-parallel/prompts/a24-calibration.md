# A24 — Mechanics discovery / fitting / statistical validation

Copy toàn bộ prompt này sang một nhánh chat con.

Repo: https://github.com/defu2005/TFT
Pinned native baseline: 6536691da6d5f6b3810454b05938f1968756df29 (codex/native-combat-engine).
Plan branch: docs/native-combat-parallel-plan; design: docs/superpowers/specs/2026-12-03-native-combat-parallel-design.md.
Mục tiêu chung: native C++20 headless TFT engine, kiểm chứng từng cơ chế bằng video thật; simulator 8 người, self-play chỉ quan sát thông tin người chơi bình thường có thể truy cập. Phiên chat gốc là auditor, bạn là AI triển khai riêng. Không tiếp quản công việc ngoài phạm vi. Đọc AGENTS.md và docs/agents/{README,ownership,branching,claims,handoff,verification,hygiene}.md ở master, rồi README/HANDOFF/src/main.cpp/tests/fixtures ở baseline (read-only). Dùng Superpowers TDD + verification-before-completion nếu có; không chờ agent khác để làm phần độc lập. Không sửa claims.md, không force push, không PR/merge master, không chỉnh engine branch của agent khác, không commit video, hàng loạt frame, log lớn, tài khoản/credential/dữ liệu cá nhân. Chỉ nguồn được phép; không truy cập RAM, server hay thông tin ẩn của game. Nếu có phụ thuộc chưa sẵn sàng, dùng mock/local interface có ghi rõ hoặc đánh BLOCKED; không tự tạo shared header, không claim khớp TFT từ dữ liệu tổng hợp. Exact/interval evidence phải được cố định trước khi chạy, không chỉnh nhãn, nới tolerance, chọn seed hậu nghiệm để pass. Giữ patch/version/hash, unknown khác zero. Nếu thiếu quyền GitHub hoặc môi trường build, báo chính xác, không giả lập thành công.

## Nhiệm vụ riêng
ID: A24. Trạng thái lịch: PREP. Phụ thuộc: Plan and synthetic falsification now; real calibration needs A01-A05 and accepted modules.
Nhánh Git: `codex/native-a24-calibration`.
Quyền sửa: `native-combat/modules/calibration/**`. Tách từ origin/master mới nhất theo quy tắc repo; đọc baseline 6536691da6d5f6b3810454b05938f1968756df29 qua git show hoặc checkout read-only; không branch từ nhánh agent chưa merge. Module phải chạy độc lập. Có thể tạo tests/fixtures/CMakeLists.txt/README/HANDOFF/.gitignore trong thư mục sở hữu; không sửa shared build. Nếu Claude cloud áp tên nhánh claude/... bắt buộc, dùng đúng nhánh được giao và ghi rõ tên thay thế trong handoff.
Ngôn ngữ: Python. Giai đoạn PREP chỉ triển khai prototype/mock và research độc lập; không tuyên bố production integration hoặc chờ vô hạn.

Build reproducible experiment runner to compare candidate rule variants using calibration partition only; independently known starting stats, fixed eligible scope; fit only identifiable parameters, report competing explanations and uncertainty; avoid seed cherry-picking. For RNG validate repeated independent observations, distribution/calibration metrics with confidence intervals; submit frozen model hash to A03/audit for sealed holdout evaluation. Do not access or alter holdout labels.

## Acceptance tests bắt buộc
test_recover_known_synthetic_param; test_nonidentifiable_flag; test_holdout_access_refused; test_seed_posthoc_refused; test_missing_observable_blocks; test_regression_delta_detected; test_null_distribution.

Lệnh test: `cd native-combat/modules/calibration && python3 -m unittest discover -s tests -v`. Tạo tests và cấu hình build phù hợp với lệnh; không dùng dependency global không khai báo.

## Deliverable
Candidate hypothesis registry, calibration runner, model/parameter freeze hashes, evidence report; no claim exact equivalence from synthetic.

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
