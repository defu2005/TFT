# Bàn giao: nền compute queue tách được

- Nhánh: `cursor/compute-queue-foundation-5ace`
- Commit mã: `b34f1dddf943ee8ff3c8b0a427a9925959609e0e`
- Base: `origin/master` `013450a6d57ad766401660e6999fa92f99cceb42`
- Tham chiếu: `codex/compute-queue` `c80d2fd18f2c2e29b865b39162267b3a9d4bca6c`
- Agent / người: Cursor Agent
- Ngày: 2026-12-03
- Trạng thái: xong mốc

## Mục tiêu

Đưa script queue, runner và fixture smoke tối thiểu từ `codex/compute-queue` lên một nhánh tách từ master, giữ contract đọc manifest/receipt cũ. Không đưa batch lịch sử, receipt, file claim, dataset VOD hay ba schema dùng chung. Không đổi base của PR #24.

## Đã xong

- `scripts/compute-queue/queue.py` là bản `c80d2fd`, không thêm `audit`.
- Runner Node `scripts/economy-pilot/run.js`, `simulation.js`, `simulation.test.js` và worker `compute-queue/python-worker.py` là bản `c80d2fd`.
- `scripts/compute-queue/test_smoke.py` claim, submit và combine trên remote tạm.
- Tài liệu chạy: `compute-queue/README.md`, `docs/economy-pilot.md`.
- Đọc lại receipt upstream trong remote tạm, không push: floor-20 (`jobs` 4, `scenarios` 500.000, `trialsPerArm` 32.000.000) và scale (`jobs` 8, `scenarios` 1.000.000, `trialsPerArm` 64.000.000). HEAD remote không đổi. Khóa `combine` vẫn là `batch`, `fingerprint`, `jobs`, `groups`.

## Kết quả đo

Python 3.12.3, Node v22.23.5. Fixture smoke là synthetic, 4 scenario × 1 trial × 3 phương án, không phải batch economy. Không đối chiếu nhãn tay.

| Thứ đo | Phiên bản | Lệnh | Số mẫu | Kết quả | Ghi chú |
|---|---|---|---|---|---|
| Smoke claim/submit/combine | `b34f1ddd` | `python3 scripts/compute-queue/test_smoke.py` | 4 scenario, 1 job | exit 0, `jobs` 1, `trialsPerArm` 4 | Remote tạm, nhánh `codex/compute-queue` chỉ trong bare repo local. |
| Simulation | `b34f1ddd` | `node --test scripts/economy-pilot/simulation.test.js` | 4 test | 4 pass, 0 fail | |
| Đọc receipt floor-20 | queue `b34f1ddd`, dữ liệu `c80d2fd` | `queue.py --remote queue economy-floor-20-20261201 combine` | 500.000 scenario | `jobs` 4, `trialsPerArm` 32.000.000 | Không chạy lại simulator. |
| Đọc receipt scale | cùng mã và dữ liệu | `queue.py --remote queue economy-scale-20261201 combine` | 1.000.000 scenario | `jobs` 8, `trialsPerArm` 64.000.000 | HEAD remote không đổi. |
| Worker Python so với Node | `b34f1ddd`, numpy 1.26.4 đã có trên máy | `compute()` trên manifest 4 scenario | 4 scenario | fingerprint và `groups` trùng summary Node | Không thành test bắt buộc vì numpy không được khai báo trong repo. |
| Audit sau khi xếp #24 | worktree local, `queue.py` blob trùng `c4f6520f` | `python3 scripts/compute-queue/test_audit.py -v` | 6 test | OK, 1.402s | Worktree không push. Smoke claim/submit/combine vẫn exit 0 sau khi xếp. |

## Xếp thử PR #24

Worktree tách tại `b34f1ddd`, không phải nhánh đã push. Cherry-pick `c4f6520f`, `b8c2eb48`, `433e4cdc`.

- Xung đột duy nhất: `compute-queue/README.md` khi cherry-pick `c4f6520f`. README nền đã viết lại để bỏ link batch lịch sử, nên hunk thêm mục `audit` không áp nguyên. Giữ README nền và chèn mô tả `audit` từ #24. `queue.py` và `test_audit.py` khớp blob `c4f6520f` (`7f2dfa554f403031005d9d6986eebca3b6fc23cf` và `8d096a85c9cc753d81f10db016daa295e3127f2e`).
- Hai commit bàn giao áp sạch. `HANDOFF.md` cuối cùng trùng blob master `fc0ab98c1366fa01acaa892e618debdd729d29a1`. File thêm là `docs/handoffs/cursor-tft-compute-queue-audit-0a03.md`.
- Base PR #24 vẫn là `codex/compute-queue` tại `c80d2fd`. Head #24 vẫn `433e4cdc9503dc07525af8bb78ab88df905fe76f`. Không retarget, không push worktree.

## Đang chạy

Không có tiến trình nền.

## Chưa xong / bị chặn

Không có mục chặn nghiệm thu smoke và 6 test audit. Giới hạn đã chốt nằm ở dưới.

## Yêu cầu dữ liệu

- Không gửi yêu cầu mới trong `docs/agents/requests/`.
- Batch lịch sử vẫn đọc từ upstream khi cần, không copy vào nhánh này.

## Quyết định đã chốt

- Không sửa `queue.py` so với `c80d2fd`, để patch `audit` của #24 áp lên được.
- Không thêm `numpy` và không sửa `package.json`. Worker Python nằm trong diff vì là runner của đường file GitHub; smoke không gọi nó.
- Không nới runner Node để tải manifest scale. Bản `c80d2fd` từ chối manifest đó.

## Rủi ro và giả định

- `python3 scripts/economy-pilot/run.js report` trên manifest `economy-scale-20261201` thoát 1 với `invalid scenario reserve: expected an integer in [30, 60]`. Manifest scale không có `scenarioReserve`. Hash `implementation` cũng khác runner này (`run.js` `a62e53cb…` so với `761a31bd…`, `simulation.js` `ecc72abc…` so với `df2ee814…`). Chạy lại scale cần revision `3b257d79bb558e10530438f26c40d2ecd2371dfd` trên upstream. `combine` receipt scale vẫn chạy.
- Bốn batch floor và chatgpt có `implementation` khớp runner này và ba file `src/data/profile.js`, `src/data/rules.js`, `src/engine/odds.js` trên master. Không sửa ba file đó.

## Cách tiếp tục

1. `git fetch origin && git switch cursor/compute-queue-foundation-5ace`
2. `python3 scripts/compute-queue/test_smoke.py`
3. `node --test scripts/economy-pilot/simulation.test.js`
4. Đọc `compute-queue/README.md` trước khi nối batch upstream hoặc xếp #24.
