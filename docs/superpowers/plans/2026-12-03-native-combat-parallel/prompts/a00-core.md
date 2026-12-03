# A00 — Core architecture & integration

Copy toàn bộ prompt này sang một nhánh chat con.

Repo: https://github.com/defu2005/TFT
Pinned native baseline: 6536691da6d5f6b3810454b05938f1968756df29 (codex/native-combat-engine).
Plan branch: docs/native-combat-parallel-plan; design: docs/superpowers/specs/2026-12-03-native-combat-parallel-design.md.
Mục tiêu chung: native C++20 headless TFT engine, kiểm chứng từng cơ chế bằng video thật; simulator 8 người, self-play chỉ quan sát thông tin người chơi bình thường có thể truy cập. Phiên chat gốc là auditor, bạn là AI triển khai riêng. Không tiếp quản công việc ngoài phạm vi. Đọc AGENTS.md và docs/agents/{README,ownership,branching,claims,handoff,verification,hygiene}.md ở master, rồi README/HANDOFF/src/main.cpp/tests/fixtures ở baseline (read-only). Dùng Superpowers TDD + verification-before-completion nếu có; không chờ agent khác để làm phần độc lập. Không sửa claims.md, không force push, không PR/merge master, không chỉnh engine branch của agent khác, không commit video, hàng loạt frame, log lớn, tài khoản/credential/dữ liệu cá nhân. Chỉ nguồn được phép; không truy cập RAM, server hay thông tin ẩn của game. Nếu có phụ thuộc chưa sẵn sàng, dùng mock/local interface có ghi rõ hoặc đánh BLOCKED; không tự tạo shared header, không claim khớp TFT từ dữ liệu tổng hợp. Exact/interval evidence phải được cố định trước khi chạy, không chỉnh nhãn, nới tolerance, chọn seed hậu nghiệm để pass. Giữ patch/version/hash, unknown khác zero. Nếu thiếu quyền GitHub hoặc môi trường build, báo chính xác, không giả lập thành công.

## Nhiệm vụ riêng
ID: A00. Trạng thái lịch: NOW. Phụ thuộc: None; phase 2 only after audit accepts worker commits.
Nhánh Git: `codex/native-combat-engine`.
Quyền sửa: `native-combat/src/**, native-combat/core/**, native-combat/contracts/**, native-combat/integration/**, native-combat/CMakeLists.txt, native-combat/tools/** (legacy adapters only), native-combat/tests/test_native.py, native-combat/README.md, native-combat/HANDOFF.md`. Chỉ bạn được thay đổi interface/build/legacy adapters; Phase 1 refactor & freeze contract; Phase 2 chỉ tích hợp commit có audit PASS và user cho phép. Không sửa nội dung module của owner; nếu cần sửa trả về đúng worker.
Ngôn ngữ: C++. Giai đoạn PREP chỉ triển khai prototype/mock và research độc lập; không tuyên bố production integration hoặc chờ vô hạn.

Refactor the monolithic src/main.cpp into a library and thin CLI without changing V0.1 behavior. Publish versioned contracts, adapter requirements and exact event/result interfaces. Own root build, legacy tools and shared headers. Keep independent modules outside root build until their commits are accepted. Phase 2 integrate approved module SHAs one at a time, run compatibility and integration tests after each, resolve conflicts by returning to owners, not silently editing their code.

## Acceptance tests bắt buộc
test_v01_duel: hit damage 50000 milli-HP twice; first hp_after 40000, final 0. test_v01_seed: identical trace and digest for same seed. test_contract_invalid_version: reject unknown major. Existing 15 tests must pass unchanged. Build GCC/Clang if available, ASan/UBSan. Preserve explicit unverified hypotheses.

Lệnh test: `cd native-combat && cmake -S . -B build -DCMAKE_BUILD_TYPE=Release && cmake --build build -j2 && python3 -m unittest discover -s tests -v`. Tạo tests và cấu hình build phù hợp với lệnh; không dùng dependency global không khai báo.

## Deliverable
Native core library, contracts/v1 with types and schemas, adapter registry, compatibility report, dependency map. No worker merge until audit PASS.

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
