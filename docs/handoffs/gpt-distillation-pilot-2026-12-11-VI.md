# Bàn giao: gpt-distillation-pilot (đồng bộ GitHub và mốc kiểm thử nền)

- Nhánh: `codex/gpt-distillation-pilot`
- Commit mã mà test đã chạy trên đó: `4c7420c95f` (merge `origin/master` vào `bea6bfb505`)
- Commit của tài liệu này chỉ thêm hai file bàn giao, không đổi mã.
- Ngày: 2026-12-11
- Trạng thái: nhánh đã đồng bộ với GitHub; mốc kiểm thử nền đã ghi; các quyết định mở liệt kê bên dưới. Tiến trình đang chạy: không có.

## Mục tiêu

Để ba agent audit và refactor dự án chỉ dựa vào repo, không phụ thuộc file chỉ có trên máy phát triển.

## Đã xong

- Merge `origin/master` (không rebase, không force-push). Ba commit chỉ có trên master (`9f47161aa8`, `6d940fc4a2`, `feca8977ab`) chỉ chạm `compute-queue/vod-intake/queue.json`, file mà nhánh này không đổi.
- Kiểm chỉ đọc: manifest bằng chứng đã commit ghi hash checkpoint Live (xem bên dưới); không có claim nào trên origin/master phủ vùng capture Live. Trước khi commit, diff đã stage được quét tìm tên, địa chỉ e-mail, đường dẫn máy và giá trị key.
- Mốc kiểm thử nền trên `4c7420c95f` (xem "Mốc kiểm thử nền").
- Viết tài liệu bàn giao này bằng tiếng Anh và tiếng Việt.
- Tìm được trainer clone-43 và commit bản đã làm sạch vào `tft-sim/scripts/clone17_eval.py` (đường dẫn máy thay bằng `TFT_GOAT_SRC` và `TFT_M4_W6_GLOB`).

## Trạng thái mốc

| Mốc | Trạng thái |
|---|---|
| M0 Sổ sách | một phần: còn bản EN gói cloud và mục 6 bản EN kế hoạch |
| M1 Số đo nền | một phần: sáu trường đã định nghĩa; trận Live được ghi là bằng chứng chỉ có trên máy |
| M2 Tầng nhìn | một phần: Nhánh A offline xong; sửa tiền tố "Lvl." đã commit (`bea6bfb505`); cấp 1 và 8–12 cần khung thật; ảnh tham chiếu reroll miễn phí của rừng chưa làm; loot rừng chưa đọc |
| M3 Hợp đồng quan sát và mask | xong (chờ người dùng xác nhận); tft-sim 138 pass khi có engine (xem mốc kiểm thử) |
| M4 Não v1 | một phần: cổng chưa đạt (xem số đo) |
| M5–M12 | chưa làm |

## Số đo (kèm n và CI 95%)

Có trong repo (file dưới `tft-sim/results/fixed/real/`):

| Số đo | Seed | n | Hiệu (A − B) | CI 95% | Hạng trung bình | Nguồn |
|---|---|---|---|---|---|---|
| Đối chứng null: v4 với v4 | 160000–160999 | 1000 | −0,011 | [−0,118; +0,092] | 4,495 so với 4,505 | `play_v4_v4null.json` |
| Clone v4 với thầy v4 | 160000–160999 | 1000 | −0,0305 | [−0,137; +0,075] | 4,485 so với 4,515 | `play_v4_clone_v4.json` |
| Clone v4 với `scripted_policy` | 160000–160999 | 1000 | −2,2995 | [−2,385; −2,213] | 3,35 so với 5,65 | `play_v4_clone_scr.json` |

Checkpoint đã tạo ra các dòng clone v4 (`clone_v4_seed0.pt`, do `tft-sim/scripts/bc_v4.py` ghi) không có trên máy phát triển. Các file kết quả đã track là bản ghi duy nhất của các dòng đó; không thể chạy lại chỉ từ repo này.

Đọc số: clone ngang thầy (CI chứa 0). Clone hơn bot luật khoảng 2,3 hạng. `scripted_policy` đọc toàn bộ trạng thái trò chơi (`env._state`), nên chỉ thắng nó chưa phải thước đo công bằng cho một người chơi AI. `make_aug_rule` (thầy v4) là luật viết tay trên nội dung Set 17; chưa kiểm xem nó có đọc trạng thái đặc quyền không.

Chỉ có trên máy (không có trong repo; số lấy từ bản ghi M4 trong file goal cục bộ):

| Số đo | Seed | n | Kết quả |
|---|---|---|---|
| Clone-43 (checkpoint vòng hai) với thầy v4 | 420000–420099 | 100 | A −0,165 [−0,528; +0,198] |
| Clone chỉ 17 hành động Live xác nhận được, với thầy | 420000–420099 | 100 | B +3,735 [3,631; 3,839] (72 trên 100 lobby ở trần +4,0) |
| Vòng hai, khôi phục riêng EQUIP (so với A) | 420000–420049 | 50 | +1,05 [0,42; 1,68] |
| Vòng hai, khôi phục đồng thời bốn nhóm (so với A) | 420000–420049 | 50 | +0,03 [−0,30; 0,36] |

Đọc số: cắt còn 17 hành động làm mất khoảng 3,7 hạng trong mô phỏng (Set 17), và một phần khoảng cách đó nằm ở trần điểm. Khôi phục bốn nhóm còn thiếu đưa student ngang clone 43 hành động. Trong mô phỏng, độ phủ hành động chứ không phải huấn luyện là khoảng hở.

Trận Live `452502f0` (thư mục chạy chỉ có trên máy; không có file trong repo):

- 3.685 khung, hạng 5, không chạy audit (thiếu biến key gateway), kết quả `completed_unaudited`.
- Cổng quy hoạch qua 1.044 trên 3.685 khung (28%).
- Shop thực hiện 25 trên 167 đề xuất. Đặt quân trên sân: 0 trên 233 đề xuất (bị chặn bởi `board_capacity_unverified` và `empty_hex_unverified`).
- Sau lựa chọn augment (Max Build, reroll miễn phí) ở khung 2647, có 1.037 khung tiếp theo: 4 khung qua cổng và 0 thao tác được thực hiện.
- Đây không phải tuyên bố về độ chính xác: các số này chưa đối chiếu với nhãn tay.

## Live và mô phỏng là hai hệ thống khác nhau

- Checkpoint Live là `hud-shared-v1/hud-student-aggregated.npz`, SHA-256 `b5c6ff237932ccdfc113b76deeab458cefbfc65efc6f4daba9e6e28caf8a20aa`. Manifest bằng chứng đã commit `manifests/evidence/m1-live-normal-checkpoint-pilot.json` ghi cùng hash. Checkpoint này được chưng cất từ một checkpoint công cụ tổ hợp bằng `tft-sim/scripts/distill_hud_student.py`. Nó không phải clone M4.
- Mô phỏng dùng Set 17 (`collect_v4` gọi `build_real("TFTSet17")`). Client Live chơi Set 19 (`tft-sim/scripts/propose_hud_image.py` yêu cầu `set == 19`; profile `set19-1080p.json`). M5 (luật Set 19) chưa làm, nên số Set 17 không áp dụng sang Live.

## Artifact chỉ có trên máy phát triển

Các file này không nằm trong git. Đường dẫn được mô tả tương đối với thư mục làm việc M4 và thư mục dữ liệu dashboard, cả hai nằm ngoài repo.

| Artifact | SHA-256 | Ghi chú |
|---|---|---|
| Checkpoint clone-43 vòng hai `clone43_ep40_seed0.pt` | `3dc6141c74e604739341686ba7488699f1bb7ef5349db14b6cb0979a7579a0a4` | 40 epoch trên 358.188 dòng huấn luyện. Dùng cho kết quả seed 420000 trở lên. Trainer: `tft-sim/scripts/clone17_eval.py` (bản sạch của `reports/m4-tools/clone17_eval.py`): Adam lr 1e-3, batch 4096, seed 0, trên các file w6 (không có trong repo). |
| Checkpoint clone v4 `clone_v4_seed0.pt` | chưa tìm thấy | Tạo ra các dòng `play_v4_clone_*.json` đã track. Do `tft-sim/scripts/bc_v4.py` (dòng 31) ghi. Không có trong các thư mục đã tìm. |
| Bộ thu `collect_v4_150000_150003.npz` | chưa tìm thấy trong lượt này | 8.863 dòng, dùng cho kiểm độ khớp (0,9804 theo bản ghi M4). Chưa ghi hash. |
| Checkpoint HUD Live `hud-student-aggregated.npz` | `b5c6ff237932ccdfc113b76deeab458cefbfc65efc6f4daba9e6e28caf8a20aa` | Chưng cất bằng `tft-sim/scripts/distill_hud_student.py`. Cũng có trong manifest đã commit. |
| `planning-reference.png` (sân băng, chính) | `9162f58b72777f694457b7df23a14ddb58db026ff3cbb6a9269f668e08c46324` | Ảnh cắt từ khung Live đã chụp. |
| `planning-reference-free-reroll.png` | `60652b3833c20b492daa2ac0a27bb5a8c2bfe8d2848142c70be23ed4d8762c6d` | Sân băng ở trạng thái reroll miễn phí (nút Reroll giá 0 với huy hiệu 4). Xem đính chính bên dưới. |
| `planning-reference-forest.png` (sân rừng) | `22a61ee073028715a2919c1b168be183eb8f26fc1b06f51c015090f94e84bd6d` | Ảnh tham chiếu sân rừng. |
| `empty-bench-reference.png` (bench băng) | `f3a87e1ceb6b7681a5cc872bfb696c9f813fdb44341a61b50e4b262cd872b1f5` | Ảnh tham chiếu bench băng. |
| `empty-bench-forest.png` | `22a61ee073028715a2919c1b168be183eb8f26fc1b06f51c015090f94e84bd6d` | Giống hệt từng byte với `planning-reference-forest.png`. |
| Engine `tft_goat` | checkout ở `d5358e9` (ngoài repo), cùng hai patch đã track `tft-sim/patches/tft-goat-inventory.patch` và `tft-goat-shop-tier.patch` | Cây làm việc của engine có thay đổi chưa commit, nên kết quả 138 pass phụ thuộc vào trạng thái đó. |

Các ảnh tham chiếu PNG hiển thị tên hiển thị của người chơi khác trong giao diện game. Không được commit chúng; chúng ở ngoài repo.

## Đính chính commit 286f2545ba

Thông điệp commit ghi là thêm ảnh tham chiếu rừng và reroll miễn phí. File `planning-reference-free-reroll.png` là một khung sân băng ở trạng thái reroll miễn phí, không phải ảnh tham chiếu rừng. Ảnh tham chiếu reroll miễn phí của rừng chưa được làm. Mọi ảnh tham chiếu PNG nằm ngoài repo. Runner Live từ chối khởi động khi thiếu ảnh tham chiếu chính (`scripts/live_normal_runner.py`, dòng 599–600), nên clone không có chúng không chạy được Live. Commit đã push nên không sửa lại.

## Tham chiếu treo trong file đã commit

Các file đã commit này trỏ tới `goal.md` hoặc `reports/`, hai thứ không có trên GitHub. Không đẩy hai thứ đó để sửa; ghi lại thay thế. (Kiểm trên HEAD bằng `git grep`.)

- `docs/technical-decisions.md` (dòng 486, 506).
- `packages/local-vision/tests/fixtures/gold_digits/README.md` (dòng 4, 20).
- `packages/local-vision/tft_local_vision/digit_reader.py` (dòng 390, một comment trong code).

`docs/handoffs/orchestrator-latest.md` có tham chiếu cùng loại chỉ trong phần chưa commit (xem "Trạng thái chưa commit").

## Mốc kiểm thử nền (commit mã `4c7420c95f`)

Chạy trong worktree của nhánh với `tft-sim-venv` (Python 3.15.2, pytest 9.2.0):

| Bộ test | Lệnh | Kết quả |
|---|---|---|
| Engine Node, MCP, ingest | `npm test` | 318 pass, 0 fail |
| HUD OCR (script) | `python scripts/test_hud_ocr.py -v` | chạy 23, OK, skip 5 (cần Tesseract và `TFT_SET18_ART_ZIP`) |
| HUD OCR (package) | `PYTHONPATH=. pytest -q tests` trong `packages/hud-ocr` | 76 pass, 346 subtest |
| local-vision | `PYTHONPATH=. pytest -q tests` trong `packages/local-vision` | 100 pass, 268 subtest |
| tft-sim, đầy đủ | `PYTHONPATH="src;scripts;<engine>/src" pytest -q` trong `tft-sim` | 138 pass, exit 0 |
| tft-sim, không có engine | `PYTHONPATH=src pytest -q --continue-on-collection-errors` | 119 pass, 4 skip, 3 module không thu thập được |
| scripts | `pytest -q scripts/test_*.py` | 105 pass, 5 skip, 1 fail |

Ghi chú, ghi rõ không che giấu:

- tft-sim không có engine: `test_equip_mask_recipe.py` và `test_replay_tool_student.py` cần engine bên ngoài `tft_goat`; `test_augment_teacher_cache.py` cần `scripts/` trên đường dẫn. Có engine và `scripts/` trên đường dẫn thì toàn bộ suite pass (138). Con số khớp với bản ghi M3. Con số 129 trong bản ghi M1 là số cũ hơn và không tái lập được.
- scripts: `test_hud_window_capture.py::test_pinned_capture_does_not_switch_to_another_window` lỗi `ModuleNotFoundError: win32gui`. Suite chạy bằng venv của tft-sim, venv này thiếu pywin32. Interpreter mà client Live dùng chưa được xác nhận trong lượt này.

## Trạng thái chưa commit (giữ nguyên)

- File đã track đã sửa nhưng chưa commit: `docs/handoffs/orchestrator-latest.md` (khoảng 32 dòng thêm trong các mục ghi ngày 2026-12-10; các mục này chứa tham chiếu tới `goal.md` và `reports/`; tác giả chưa xác định trong phiên này) và `tft-sim/README.md` (bốn dòng chú thích đánh dấu số liệu lịch sử).
- Chưa track, giữ lại, không đẩy: `goal.md`, `advisor-log.md`, `advisor-log-verbatim.md`, `goal-prompt.md`, `reports/` (gồm `reports/m2-tools/*.py` và file kết quả), `research_notes/`. Không bao giờ được thêm `grep.exe.stackdump`.

## Worktree trên máy (quan sát chỉ đọc, không đụng)

- `codex/ram-dynamic-integration` (tft-coach-ram-lab): đi trước upstream 8 commit, chưa push.
- `master` (tft-coach-monorepo): tụt sau origin/master 10 commit, 2 file bẩn.
- `codex/ram-root-aware-reader` (tft-coach-mobile-ram): 10 file bẩn.
- `codex/ram-root-reader-ui-refactor`: 8 file bẩn.
- `codex/ram-region-errors` (tft-coach): 3 file bẩn.
- tft-ram-lab: detached HEAD.

## Quyết định (advisor, mục 114)

1. Nền audit: advisor quyết định ba agent audit từ `master` sau khi fast-forward `master` lên đầu nhánh này. Đẩy `master` cần người dùng đồng ý. Trước khi hỏi, đã kiểm diff so với `origin/master`: nó chạm `package.json` và `.github/workflows/monorepo-ci.yml`. Không chạm file nào trong danh sách vùng nóng ở `docs/agents/ownership.md` và không chạm lockfile. Nếu không đẩy `master`, các agent audit chỉ đọc tại SHA đã ghim và không refactor.
2. Claim: ba làn như bảng dưới. Dòng claim cần tên ba agent và nhánh, nên chỉ ghi khi người dùng nêu tên các agent. Hiện chưa ghi claim nào.
3. Commit giữ lại: advisor quyết định giữ riêng tư. Một script đứng sau số clone-43, `tft-sim/scripts/clone17_eval.py`, được commit ở dạng đã làm sạch. Log, file JSONL và file kết quả ở lại máy.

| Làn | Phạm vi | Ghi chú |
|---|---|---|
| A, Live runner | `scripts/live_*.py`, `scripts/window-student.py` và test của chúng, `tools/project-dashboard/` | `window-student.py` import `propose_hud_image` từ `tft-sim/scripts/` (dòng 675 và 974), nên file đó thuộc làn C. |
| B, tầng nhìn | `packages/local-vision/`, `packages/hud-ocr/`, `scripts/hud*.py` | |
| C, mô phỏng và não | `tft-sim/` (gồm `propose_hud_image.py`, `hud_policy.py`, `clone17_eval.py`) | |
| Chỉ đọc | `src/`, các `tools/` khác, `native-combat/`, `compute-queue/`, `contracts/`, `manifests/`, `docs/agents/` | `src/` có vùng nóng. 263 nhánh remote chưa merge vào `master`. |

## Chạy tiếp

1. `git fetch origin && git status --short --branch && git log --oneline -5`
2. Đọc file này, rồi `docs/agents/verification.md`.
3. Chạy các lệnh kiểm thử nền ở trên trước khi đổi gì.

## Nguyên tắc an toàn

- Không đẩy file giữ lại. Không force-push. Không rebase. Không chạm `master`, `docs/agents/`, `CLAUDE.md` hay `claims.md`. Không commit ở worktree khác.
- Vệ sinh: không có tên người, địa chỉ e-mail, đường dẫn máy hay giá trị key trong tài liệu đã commit. Không commit ảnh chụp màn hình tham chiếu.
