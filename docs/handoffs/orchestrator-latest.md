# Orchestrator Handoff Snapshot (`defu2005/TFT`)

> Tài liệu bàn giao chuẩn theo hợp đồng trong [`docs/agents/handoff.md`](../agents/handoff.md#hợp-đồng-bàn-giao-orchestrator-orchestrator-handoff-contract).
> Mọi orchestrator (Antigravity, Claude Code, Codex, Cursor, Gemini CLI, ChatGPT Web, hoặc người điều phối) đều có thể đọc và tiếp quản ngay mà không cần lịch sử phiên chat cũ.

## Cập nhật 2026-12-10 · TFT Mobile

- **Tạm dừng theo yêu cầu Product Owner.** Redmi K40G qua ADB đang ở Thử Thách Của Gà Máy, vòng 1-1, shop đã đóng. Chưa nhấn nút **Đấu** ở màn bàn, chưa ghép TFT Mobile Normal và không có tiến trình điều khiển đang chạy. Trạng thái nghiệm thu toàn trận vẫn mở.
- **Capture Android.** `MediaProjection` nhận 1.053 frame trong 25 giây, khoảng 42 FPS, khi TFT mở ở 2400 × 1080. App chỉ đo capture. ADB USB trả ảnh thô khoảng 837 ms, ảnh PNG khoảng 1.503 ms và giải mã PNG trên PC thêm 142 ms, trung vị mỗi nhóm 5 lượt.
- **Thao tác mobile đã xác nhận.** Một lần kéo quân thủ công từ bench lên bàn. Checkpoint Windows `b5c6ff237932ccdfc113b76deeab458cefbfc65efc6f4daba9e6e28caf8a20aa` chọn mua Elise trong bản thử đầu. Lượt probe sau đó tự đọc vàng, cấp, XP, vòng, shop và các thanh máu, rồi mua Lillia và Neeko. Hai lượt probe có ảnh xác nhận vàng 2 → 1 → 0, ô shop tương ứng trống và bench 1 → 2 → 3. Model chọn giữ khi hết vàng. OCR và policy chạy ở PC, ảnh và thao tác đi qua ADB.
- **Điểm tiếp quản.** Chụp các trạng thái shop đóng/mở, chuẩn bị, giao chiến, augment, loot và kết quả trong PvE để hoàn chỉnh profile mobile. Tách định vị và kiểm tra thao tác khỏi các tọa độ Windows. Khi vòng quan sát, hành động và biên nhận chạy qua nhiều pha, dùng cùng checkpoint từ lobby đến kết quả trong Normal. Ghi video, sự kiện và ranh giới can thiệp để GPT Gateway xhigh audit. Sau đó đo trên thiết bị đường capture → vision → policy → thao tác → biên nhận.
- **Mã và dữ liệu.** [Probe Android và ADB](../../tools/mobile-probe/README.md) · [Nhật ký kỹ thuật](../technical-decisions.md#2026-12-10--thử-thu-ảnh-ngay-trên-android). Ảnh và log gốc nằm trong thư mục local `%TEMP%/tft-mobile-loop-20261210-093321`. Các nguồn lực, phạm vi HUD quan sát được và ảnh hiệu chuẩn theo mục bàn giao phía dưới.

## Cập nhật 2026-12-10T05:12:46+07:00 · Kiến trúc đích và trạng thái bàn giao

- **PAUSED theo Product Owner.** Goal là một checkpoint tự chơi trọn trận TFT Live Normal trong một tiến trình, qua HUD nhìn thấy và chuột thông thường, có video, log và audit GPT Gateway xhigh. Không tự mở trận khi goal còn pause. Repo `defu2005/TFT`, nhánh bàn giao `codex/gpt-distillation-pilot`, [PR #195](https://github.com/defu2005/TFT/pull/195). Ref `origin/master` đã xác minh là `6d940fc4`.
- **Kiến trúc đích.** Student học từ HUD, ảnh và lịch sử, có đầu dự đoán phân bố thứ hạng. Train qua VOD, distillation và simulator tám ghế. Runner xác minh thao tác trên Live. Đối chiếu GRU với Transformer nhỏ và chỉ port Rust ở tầng đã đo được nút thắt. [Đề xuất](../tft-ai-architecture-proposal.md) · [Roadmap](../superpowers/plans/2026-12-08-tft-coach-roadmap.md) · [Vision](../superpowers/plans/2026-12-09-vision-training.md).
- **Bằng chứng mới nhất.** Trận `live-20261209210943-04a11b79` hạng 2, 27/33 thao tác có biên nhận. Có một lần orchestrator đưa client trở lại tiền cảnh sau khoảng 232 giây mất điều khiển, audit Gateway hết thời gian chờ. Hai pha orb xanh có ảnh xác minh kho đồ tăng. Lượt kế `live-20261209214157-ad4ee399` đã dừng theo yêu cầu pause sau 9 thao tác, 7 được xác nhận. Lượt đó chưa gửi nhóm XP và chưa có kết quả cuối. [Biên bản Live](../../manifests/evidence/m1-live-normal-recovery-pilot.json).
- **Tiếp quản.** Kiểm tra goal và trạng thái dashboard trước khi thao tác. Dùng replay để kiểm nhóm XP, vàng rời sau khi mở orb và phát triển bàn khi bench đầy. Sau khi được tiếp tục, dùng một tiến trình từ lobby tới kết quả, giữ revision và hash checkpoint cho toàn lượt. Kiểm `lobby.jsonl`, `runner/events.jsonl`, `video-frames.jsonl`, ảnh kết quả và `gateway-audit.json` của cùng ID. Ghi fallback, quãng mất điều khiển và bất kỳ can thiệp nào. [Dashboard và runbook](../../tools/project-dashboard/README.md).
- **Nguồn lực và phạm vi.** GPT Gateway dùng xhigh cho nhãn, review và audit. Audit thành công ở các lượt trước; lượt hạng 2 timeout. Google AI Pro và Drive bên dưới là số liệu bàn giao trước, không xác nhận lại quota hoặc Colab trong ca này. Dùng Codex cho tích hợp và nghiệm thu. Giữ ảnh, video, checkpoint và mẫu hiệu chuẩn nhạy cảm ngoài Git; repo chứa mã, tài liệu, hash và số liệu. Các worktree thu thập dữ liệu có phạm vi riêng. Đích Live chỉ dùng nguồn thông tin người chơi thấy được.

## Cập nhật 2026-12-10T03:22:14+07:00 · Trận kiểm tra bench và augment

- Lượt `live-20261209201621-d5bfbf9f`, PID 25780, chạy mã `33adee90` và ảnh bench đã xác minh SHA. Runner đã tự ghép, accept và vào trận. Tại checkpoint đầu lượt có 6 lượt mua tướng và 1 lần đưa quân được xác nhận. Augment lượt đầu đóng bảng chọn và ảnh sau hiện biểu tượng Shimmerscale Essence. Đối chiếu tên là thủ công từ ảnh, biên nhận tự động ghi `panel_resolved`. [Biên bản frame](../../manifests/evidence/m1-live-normal-recovery-pilot.json).
- Tiếp tục theo dõi phiên này trên dashboard đến màn kết quả và đợi audit xhigh. Giữ cùng tiến trình. Kiểm tra tụt quyền điều khiển, hành động bỏ qua khi bench đầy và số augment có biên nhận. Bản sửa bench đã qua replay 17 lần mua ở trận trước và 65 hồi quy cục bộ. [Quyết định kỹ thuật](../technical-decisions.md).

## Cập nhật 2026-12-10T02:49:33+07:00 · TFT Live Normal

- **ACTIVE.** Product Owner chuyển mốc nghiệm thu từ PBE sang TFT Live Normal và xác nhận phạm vi dùng HUD hiển thị cùng thao tác chơi bình thường. Điều này thay cho giới hạn offline ở snapshot lịch sử bên dưới đối với pilot Normal. Giữ nguyên phạm vi nguồn thông tin người chơi thấy được. Nhánh làm việc `codex/gpt-distillation-pilot` trong `wt-tft-interaction`. Ref `origin/master` local khi kiểm tra là `9f47161a`. Các commit pilot vẫn ở nhánh làm việc.
- Lượt `live-20261209191806-38c7b7e9` từ lobby đến hạng 5 trong một tiến trình. GPT Gateway xhigh đã audit và giữ trạng thái chưa nghiệm thu. Có 11/26 thao tác nhận biên nhận xác nhận và lần chờ phục hồi dài nhất khoảng 95 giây. Dùng [biên bản đối soát](../../manifests/evidence/m1-live-normal-recovery-pilot.json) để kiểm số liệu và hash. Log can thiệp độc lập chưa có. [Quyết định runner](../technical-decisions.md).
- Nhánh đã sửa việc nhặt orb chen vào lệnh mua XP, đích orb không đổi bị thử lại và mất ảnh lobby tạm thời. Lượt `live-20261209194652-43e7c6e8` đã kết thúc hạng 4, có 32/41 thao tác xác nhận, gồm 18 mua XP, 13 mua tướng và 1 đưa quân. GPT Gateway xhigh giữ HOLD vì cả 3 lần chọn augment dự phòng và 2 lần reroll vẫn thiếu xác nhận, còn 4 lượt mua tướng không đổi HUD. Ảnh frame 2631 cho thấy bench đầy nhưng bộ đọc đếm 0 lúc giao chiến. Đọc trạng thái hiện tại qua `http://127.0.0.1:8765/api/status`, chỉ in trường `live`, rồi kiểm tra PID và log dưới `live.output`. Nếu một lượt vẫn chạy thì theo dõi cùng ID. [Biên bản hạng 4](../../manifests/evidence/m1-live-normal-recovery-pilot.json).
- Ưu tiên phân biệt bench thật trống với bench mất thanh máu lúc giao chiến, kiểm nhịp bấm augment đã sửa và ô thứ hai đã hiệu chuẩn, rồi đo reroll và thời gian đứng chờ. Giữ mã và checkpoint cố định cho lượt nghiệm thu. Dùng replay ảnh/HUD để test bản sửa trong lúc trận đang chạy. Chạy bộ hồi quy bằng `python -m pytest scripts/test_window_student.py scripts/test_live_normal_runner.py packages/local-vision/tests/test_loot_receipt.py packages/local-vision/tests/test_loot_orb.py tft-sim/tests/test_bench_sale.py -q` với `PYTHONPATH=packages/local-vision;tft-sim/src` trên Windows. Kết quả gần nhất 53 đạt.

## Cập nhật ca 10/12/2026 · M1 nhặt thưởng trên màn hình

- Worktree đang giữ nhánh `codex/gpt-distillation-pilot`. Hai commit `c810c24a` và `ab76f850` lưu registry, biên nhận, replay và bằng chứng đã có. Các thống kê dưới đây thuộc snapshot lịch sử và không thay cho kết quả M1 này.
- Registry hỗ trợ khai báo theo lớp, chỉ xanh mặc định được cấp đích bấm. Trắng/xám, vàng và vàng rời chạy quan sát trong cấu hình local. Lượt thử khoanh vùng tạm thời đã gửi một click vào orb trắng/xám, ảnh sau thấy đích biến mất, số dư vẫn 19. Phần thưởng chưa xác minh. Lượt thử phải nối recorder nên không dùng làm nghiệm thu tự chơi trọn trận.
- Kho Drive đã cung cấp nguồn Twitch 2947426334 Game 03 Part 007. Trích riêng +44 đến +56 giây để xem đồng rời và số dư HUD. Giữ mã nguồn gốc khi chia tập; ngày giờ quay, khu vực và patch chính xác của clip này còn chưa xác minh. Không dùng tập kín để tìm mẫu.
- Việc tiếp theo chạy song song: A tìm mẫu kim cương, orb mảnh và đe có trước/sau. B tìm ca vàng rời trên nguồn độc lập và ca âm khi đồng đang bay. C thử biên nhận mới và đọc phần thưởng trong bench/kho/bảng chọn. D giữ replay xuyên suốt orb → đồng → số dư → roll, kiểm việc đếm đôi. Các lượt Live cần ghi rõ foreground, code revision, nhãn fallback và xác nhận độc lập. [Kế hoạch](../superpowers/plans/2026-12-10-loot-pickup.md) · [Bằng chứng M1](../../manifests/evidence/m1-loot-vision-intake.json).

## 1. Metadata

- **Lần kiểm tra:** 2026-12-09T09:52:51+07:00
- **Last verified master commit:** df23ccea (#192). Pilot và kế hoạch cập nhật trên codex/m1-interaction-contract, chờ CI và audit.
- **ACTIVE:** Ưu tiên AI tự chơi trong simulator. Ca M0/M1 được Product Owner duyệt, merge sau CI xanh và audit độc lập.
- **Repo mục tiêu:** `https://github.com/defu2005/TFT`
- **Local monorepo worktree chuẩn:** `C:\Users\defu\Projects\tft-coach-monorepo` (tạo nhánh tính năng sạch từ `origin/master`; xóa nhánh tạm sau khi squash-merge)
- **Vùng CẤM TUYỆT ĐỐI KHÔNG CHẠM:** `c:\Users\defu\Projects\tft-coach` (nhánh `codex/ram-region-errors`) và `native-combat/contracts/v1/*`

---

## 2. Resource Pool & Execution Channels

- 5 Business và 2 Plus: cả 7 profile local đã trả lời canary bằng gpt-6-luna. Codex Cloud B1 qua conpty-cloud với TFT Workspace trả session ID; chỉ tính là dispatch. Xem runbook trong [HANDOFF](../../HANDOFF.md).
- Google AI Pro theo Product Owner: 1 trả phí có ưu đãi Colab, 2 trial, tổng 15 TB Drive. Đã đọc/ghi TFT-Evidence và đối chiếu checksum archive M0 qua một kết nối phụ. Chưa xác minh dung lượng trống hay GPU runtime.
- Regular ChatGPT Web qua gpt-web-gateway là nguồn worker riêng. Kiểm tra /health và một prompt trước batch. Chi tiết cập nhật trong [biên bản ca](../agents/m0-resource-check.md).
- GitHub Actions chạy CI; GitHub connector làm việc với PR. OmniRoute và AGY được kiểm tra riêng theo từng model.

## 3. Lịch sử backlog (Đã hoàn thành `W4-01` → `W13-01`)

- **`W4-01` – `W8-03`:** `done` (HUD OCR, Chat Worker, Vodka/VOD intake, C++20 `native-combat` Order-0 `A01-A05`, `119` entries `labels_set19.manifest.json`).
- **`W9-01` & `W9-02`:** `done` (Colab Set 19 calibration trong `checkpoints/set19-vo5bld3l` + OCR stress matrix + Set 19 lexicon disambiguation).
- **`W10-01`:** `done` — Gate G1 thật (`manifests/evidence/gate-g1-receipt.v1.json`: `58/64 = 90.625%`, `unknown_coercion = 0`) + `manifests/evidence/set19-ocr-threshold.v1.json` (`threshold = 60`, `bal_acc = 0.986`) + đã wire Order-1 `A06-A10` trong `native-combat/CMakeLists.txt`.
- **`W11-01` & `W12-01`:** `done` (Rust parity `vision-core`/`decision-core`/`economy-sim`/`mcp-transport` + Windows Live Coach hardening & SingleInstanceLock).
- **`W13-01`:** `done` — Custom low-latency Local Vision pipeline (`< 15ms/frame`, không phụ thuộc Tesseract): đã qua **blind holdout Gate G1** trên `64` frame thật tại [`manifests/evidence/local-vision-gate-g1-receipt.v1.json`](../../manifests/evidence/local-vision-gate-g1-receipt.v1.json) (`decision: PASS`, `59/64 = 92.19%`, `unknown_coercion = 0`, `p50_ms = 1.705`, `p95_ms = 3.109`, `p99_ms = 3.494`, `zero_subprocess_verified = true`).

---

## 4. Drive IDs · snapshot lịch sử; archive M0 mới nằm trong biên bản ca

| Tài nguyên Drive | Drive ID | Trạng thái live gần nhất |
|---|---|---|
| Root `TFT-Evidence` | `1FH94bDx0D9dPvcdd627iQt8I8IMb7VG8` | Hoạt động |
| `holdout-sealed/` | `1Oivt02HmBXE4fBcX3w4NrrCp45gvio78` | **`29` `.mp4` thật** (xác minh live qua GPT Web Gateway `google_drive`, đang tiếp tục mở rộng về `50+`) |
| `checkpoints/` | `1vBQHbFBnelx9gj_aUobQ4lGcrg9jgI9t` | Chứa `set19-vo5bld3l` (`10abInGpjtpiCcwJtENjNEulFNnghGbKW`) |
| `manifests/` | `1msALy3V10ZC_XlQQU32gn5YoIDT9CRNN` | `holdout-sealed.manifest.json`, `ocr-crops.manifest.json` |
| `labels/` | `13aONAdJBgELivdjeCECX4v4B-yiy42mj` | `all_ground_truth.json`, `labels_set19.manifest.json` |

---

## 5. Tiếp quản M0/M1

- [Bàn giao Wave 27](../../HANDOFF.md) và commit 40ede71a của VOD intake thay cho mục Wave 14 cũ. Các mục dưới W13 trong backlog giữ làm lịch sử. [Roadmap AI tự chơi](../superpowers/plans/2026-12-08-tft-coach-roadmap.md) ghi mục tiêu và phân việc mới.
- Đọc [nguồn lực](../agents/m0-resource-check.md) và [ma trận Set 19](../agents/set19-m0-fidelity.md). Giữ riêng số đo mô phỏng với bằng chứng VOD thật.
- Bắt đầu bằng `git fetch origin master`, `git log -5 --oneline origin/master`, `git show origin/master:docs/autonomous-backlog.json`; làm việc trong worktree riêng. Đo lại baseline ghi trong biên bản trước khi so policy.
- M1: xác minh patch và trạng thái cần cho quyết định từ VOD, chạy lại môi trường tám ghế đã pin. Chỉ thử các cơ chế có bằng chứng. Coach realtime ở giai đoạn sau trong simulator/replay.

## 6. Guardrails

- **Evidence discipline:** `synthetic != real`, `unknown` tuyệt đối không ép thành `0`, `candidate != verified`.
- **Git & PR hygiene:** Không bao giờ commit `.mp4`, `.png`, khóa API, OAuth token, hay đường dẫn máy cá nhân vào Git.
- **Safety:** Chỉ đọc / tư vấn / phân tích offline; không làm bot tự điều khiển game client hay vượt anti-cheat.

### M1 · Đợt song song từ edc75fe2

B2 sửa xử lý alias của chính người chơi, B4 bổ sung kiểm thử flex tổng hợp, B3 kiểm ca kinh tế W26. Xem [bằng chứng thao tác](../agents/m1-economy-evidence.md). M1 đang chạy. Tiếp theo lấy đoạn liên tục có patch xác minh, kiểm luật shop/pool và biên quan sát riêng từng ghế trước khi chấm thứ hạng.

### M1 · Cập nhật theo quyết định PO ngày 09/12/2026

[Roadmap đang áp dụng](../superpowers/plans/2026-12-08-tft-coach-roadmap.md) · [Kiến trúc](../technology-direction.md) · [Bằng chứng M1](m1-interaction-contract.md). M0 hoàn thành phần hạ tầng. Xác minh Set 19 vẫn mở. B4/P1 ưu tiên khóa quy tắc split trước thử nghiệm tiếp. B1 kiểm shop và pool theo patch. B2 bổ sung lịch sử scout, kiểm logits và parity giữa ứng viên công khai với hành động thực thi. B3 tách dữ liệu quan sát và hậu kiểm. B5 kế thừa BC sau audit feature. P2 đo worker khi bật kiểm luật. Gateway chuẩn bị Critic độc lập. Đây là phân công kế hoạch, chưa xác nhận worker đang chạy.

Pilot 1C/1F dùng play_public. Đường play cũ còn nhận env nên chỉ dùng chẩn đoán. Cấm lấy kết quả bốn lobby tổng hợp làm nghiệm thu M1 hoặc sức chơi. Chưa mở tập kín, chưa duyệt scale M3.

### M1 · Ca sau PR 193

- GPT Web là worker Critic. Client gửi extra_high mặc định, tương ứng Extra High. Đã kiểm 9 câu trả lời ở 9 mốc, replay 9/9 cache. Tại 3-2 teacher giữ vàng và critic mua Katarina ô 3. Tại 5-6 teacher scout và critic roll. [Báo cáo](../../tft-sim/results/fixed/m1-robin-web-critic.json).
- PO chọn sopen cho OmniRoute. Dùng combo tft-sopen-coder cho coding/review và tft-sopen-vision cho video. Ghi tên route thực sự trả lời trước khi ghi hoàn thành. Sự cố 401 của credential nguồn sopen khác với 401 của connector quản trị OmniRoute.
- B2 đã chạy lại pilot tổng hợp với callable riêng từng ghế. B3/B4 đã cách ly 4 artifact của 1 trận đã lộ. B1 đối chiếu sáu ruleset, ghi bốn tướng tier 5 giá 7. M1 còn cần match độc lập có hotfix đã xác minh và kiểm luật từ chuyển trạng thái thật. [Đối chiếu](../agents/m1-set19-rule-reconciliation.md) · [Split](../../manifests/evidence/m1-split-policy.json).
