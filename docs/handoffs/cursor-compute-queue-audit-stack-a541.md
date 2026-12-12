# Bàn giao: audit compute queue xếp trên nền đã tách

- Nhánh: `cursor/compute-queue-audit-stack-a541`
- Commit mã: `198132d39ea5fc8a8de49f9f0e47be1c0682f5c8`
- Nền: draft PR #33 head `68631b5c1ad58e13abd9997e9094714ec6394b4f`
- Nguồn audit: draft PR #24 head `433e4cdc9503dc07525af8bb78ab88df905fe76f`
- Agent / người: Cursor Agent
- Ngày: 2026-12-04
- Trạng thái: xong mốc

`HANDOFF.md` ở gốc vẫn là blob master `fc0ab98c1366fa01acaa892e618debdd729d29a1`. Bàn giao của nhánh nền vẫn ở `docs/handoffs/cursor-compute-queue-foundation-5ace.md`. Bàn giao gốc của #24 vẫn ở `docs/handoffs/cursor-tft-compute-queue-audit-0a03.md`, blob `e19ca4051525b21bc5f68fc7504f74454241033d`. File này là bàn giao của nhánh xếp chồng.

## Mục tiêu

Đưa đúng phần audit của #24 lên một nhánh mới tách từ head #33, rồi mở draft PR xếp trên #33. Giữ cách trình bày README nền và chèn mục audit. Không đổi base/head của #24 hoặc #33. Không sửa số liệu, manifest, receipt, claim hoặc runner.

## Đã xong

- Cherry-pick `c4f6520f10f607f257ac9b2dd9d27332bf785199`, `b8c2eb4832aca6b12913a4a3e78e50f03547211f`, `433e4cdc9503dc07525af8bb78ab88df905fe76f` lên `68631b5c`.
- Xung đột duy nhất: `compute-queue/README.md` ở commit mã. Giữ README nền, chèn mục "Kiểm tra độ phủ". `scripts/compute-queue/queue.py` khớp blob `7f2dfa554f403031005d9d6986eebca3b6fc23cf`. `scripts/compute-queue/test_audit.py` khớp blob `8d096a85c9cc753d81f10db016daa295e3127f2e`.
- Hai commit bàn giao áp sạch. `combine` thành công vẫn trả `batch`, `fingerprint`, `jobs`, `groups`.
- Đọc năm batch trên `c80d2fd18f2c2e29b865b39162267b3a9d4bca6c` qua bare repo tạm. HEAD remote trước và sau vẫn là commit đó. Không push, không copy batch vào diff.

## Kết quả đo

Python 3.12.3, Node v22.23.5. Fixture smoke và 6 test audit là synthetic, sinh trong remote tạm, không lấy batch economy. Không đối chiếu nhãn tay. Các số receipt dưới đây là số đã ghi trong manifest/receipt upstream, không phải kết quả chạy lại simulator.

| Thứ đo | Phiên bản | Lệnh | Số mẫu | Kết quả | Ghi chú |
|---|---|---|---|---|---|
| Smoke claim/submit/combine | `198132d3` | `python3 scripts/compute-queue/test_smoke.py` | 4 scenario, 1 job, `trialsPerArm` 4 | exit 0, 0.655s, `ok` true | Remote tạm. HEAD của remote tạm đổi mỗi lần chạy vì commit mới. |
| Audit 6 case | `198132d3` | `python3 scripts/compute-queue/test_audit.py -v` | 6 test | OK, 1.692s, exit 0, wall 1.768s | `test_sufficient_coverage_keeps_combine_output`, `test_missing_job_and_missing_range`, `test_overlap_and_range_outside_manifest`, `test_corrupt_receipt_schema_and_fingerprint`, `test_describe_ranges_lists_gap_overlap_and_outside`, `test_legacy_messages_match_the_old_partition_walk`. |
| Simulation runner không đổi | `68631b5c` (file runner không nằm trong diff nhánh này) | `node --test scripts/economy-pilot/simulation.test.js` | 4 test | 4 pass, 0 fail, 0.097s | Không chạy batch lịch sử. |
| Audit + combine scale | mã `198132d3`, dữ liệu `c80d2fd` | `queue.py --remote queue economy-scale-20261201 audit` rồi `combine` | `samples_checked` 1.000.000 | `ok` true; `jobs` 8, `scenarios` 1.000.000, `trialsPerArm` 64.000.000 | Hai lần `audit` cùng JSON. 0 job thiếu, 0 dải lệch, 0 receipt xấu. |
| Audit + combine floor 20/30/40 | cùng mã và dữ liệu | `audit` rồi `combine` từng batch | 500.000 scenario mỗi batch | `ok` true; `jobs` 4, `trialsPerArm` 32.000.000 | Fingerprint floor-20 `c0995b68…`, floor-30 `03e56c9b…`, floor-40 `f311d6dd…`. |
| Audit + combine chatgpt | cùng mã và dữ liệu | `audit` rồi `combine economy-chatgpt-20261201` | 200.000 scenario | `ok` true; `jobs` 8, `trialsPerArm` 12.800.000 | Fingerprint `9f5b8ee5…`. |

`samples_checked` là tổng `scenarios` của receipt đã qua kiểm, không khử trùng và không nhân trial.

## Đang chạy

Không có tiến trình nền.

## Chưa xong / bị chặn

Không có mục chặn nghiệm thu smoke và 6 test audit. PR để draft, xếp trên #33. Không merge.

## Yêu cầu dữ liệu

- Không gửi yêu cầu mới trong `docs/agents/requests/`.
- `docs/agents/claims.md` không bị sửa. Bảng trên master vẫn chỉ có dòng ví dụ.
- Batch lịch sử chỉ đọc từ remote tạm trỏ `c80d2fd`. Không copy vào nhánh này.

## Quyết định đã chốt

- Giữ README nền. Mục audit dùng cùng câu chữ kiểm tra của #24, lệnh ví dụ thêm `--remote` cho khớp cách gọi của README nền.
- Không sửa `queue.py` so với blob #24, không sửa runner, manifest, receipt, file claim hay số liệu đã ghi.
- Batch scale chỉ đọc receipt. Không chạy lại bằng runner của nhánh này.

## Rủi ro và giả định

- Manifest `economy-scale-20261201` không có `scenarioReserve`. Hash `implementation` của `./run.js` là `a62e53cb574501b6b219d3787916ca7fb7f972f8b37c7f42284760e33117bcf5`, của `./simulation.js` là `ecc72abc55d036801cb498199cd2ee435ae3e153ef5d07696d8d514e7d5c818e`. Runner hiện tại hash hai file đó là `761a31bdde097e771d8c736874c36d8310a61ef3fe3be800eb0d12a0923b51ea` và `df2ee814986f44a916817171ed395c73f6f4fab83be8b370f3b59ad0d032ca24`. `runner.json` ghim `3b257d79bb558e10530438f26c40d2ecd2371dfd`. Vì thiếu `scenarioReserve` và fingerprint implementation khác, batch này không được chạy lại. `audit` và `combine` vẫn đọc được receipt.
- Bốn batch floor và chatgpt có `scenarioReserve` 40 và hash `implementation` khớp runner hiện tại cùng `src/data/profile.js`, `src/data/rules.js`, `src/engine/odds.js`. Nhánh này không chạy lại các batch đó và không sửa runner.
- Base #24 vẫn `codex/compute-queue` tại `c80d2fd`. Head #24 vẫn `433e4cdc`. Head #33 vẫn `68631b5c`.

## Cách tiếp tục

1. `git fetch origin cursor/compute-queue-audit-stack-a541 && git switch cursor/compute-queue-audit-stack-a541`
2. `python3 scripts/compute-queue/test_smoke.py`
3. `python3 scripts/compute-queue/test_audit.py -v`
4. Đọc `compute-queue/README.md` mục "Kiểm tra độ phủ" và `scripts/compute-queue/queue.py` (`audit`, `read_receipt`, `legacy_partition_error`).
