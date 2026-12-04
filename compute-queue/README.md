# Hàng đợi compute

Bản tách từ `codex/compute-queue` tại `c80d2fd18f2c2e29b865b39162267b3a9d4bca6c` để đưa script queue, runner và kiểm thử tối thiểu lên `master`. Contract của `queue.py` giữ nguyên: cùng schema summary, cùng fingerprint manifest, cùng receipt.

CLI luôn fetch `refs/heads/codex/compute-queue` trên remote được chỉ định (`--remote`, mặc định `origin`). PR này không ghi batch lên nhánh đó. Smoke dùng remote tạm.

## Contract được giữ

- Manifest runner: `tft.economy-pilot.v1`. Fingerprint mà queue dùng là SHA-256 của byte manifest sau khi bỏ một newline cuối, nếu có.
- Summary nộp: `tft.economy-shard-summary.v1`, khóa đúng `schema`, `fingerprint`, `from`, `to`, `groups`. Tối đa 64 KiB.
- Receipt đã nộp nằm ở `compute-queue/<batch>/results/<job>/<attempt>.json` với `job`, `worker`, `attempt`, `summary` và `sha256` của summary canonical (`sort_keys`, không khoảng trắng).
- `combine` chỉ chạy khi mọi job `submitted`. Kết quả thành công vẫn có `batch`, `fingerprint`, `jobs`, `groups`.
- Lease, file claim/submission và tên remote không đổi. Job GitHub file vẫn dùng `accept-file` và `reset-file`.

`queue.py` đọc được manifest và receipt đã tạo trên nhánh upstream vì phép kiểm trên không đổi. Không cần chạy lại simulator để `list`, `combine` hoặc `audit`.

## Dữ liệu lịch sử ở upstream

Các batch, job, manifest, receipt, file claim và file submission không nằm trong diff này. Tham chiếu vẫn là `codex/compute-queue` tại `c80d2fd18f2c2e29b865b39162267b3a9d4bca6c`:

| Batch | Job | Scenario | Runner đã ghim |
|---|---:|---:|---|
| `economy-scale-20261201` | 8 | 1.000.000 | `3b257d79bb558e10530438f26c40d2ecd2371dfd` |
| `economy-floor-20-20261201` | 4 | 500.000 | `1519da86b0ae407188f000be2e858c713f353371` |
| `economy-floor-30-20261201` | 4 | 500.000 | `1519da86b0ae407188f000be2e858c713f353371` |
| `economy-floor-40-20261201` | 4 | 500.000 | `1519da86b0ae407188f000be2e858c713f353371` |
| `economy-chatgpt-20261201` | 8 | 200.000 | `1519da86b0ae407188f000be2e858c713f353371` |

Runner trong PR này là bản tại `c80d2fd`. Hash `implementation` của bốn batch floor và chatgpt khớp bản đó cùng `src/data/profile.js`, `src/data/rules.js`, `src/engine/odds.js` trên master. Batch scale ghim `run.js` và `simulation.js` cũ hơn; runner Node hiện tại từ chối manifest đó. Muốn mô phỏng lại scale thì checkout revision trong `runner.json` trên upstream. `combine` vẫn đọc receipt scale nếu remote còn các file đó.

`compute-queue/python-worker.py` chấp nhận cả hai hash `run.js` đã ghi trong `SUPPORTED`, gồm hash scale và hash runner hiện tại. Worker này là đường ChatGPT. Hướng dẫn file claim của đợt chatgpt và `CHATGPT.md` ở lại upstream.

## Chạy một job mới

Cần Node.js, Python 3.11+ và Git. Chạy từ gốc repo.

```sh
run_dir=$(mktemp -d)
node scripts/economy-pilot/run.js init "$run_dir" --scenarios 4 --trials 1 --shard-size 2 --seed 20261203
node scripts/economy-pilot/run.js run "$run_dir" --from 0 --to 2 --workers 1
node scripts/economy-pilot/run.js summarize "$run_dir" --from 0 --to 2 > "$run_dir/summary.json"
```

Manifest vừa tạo phải là bản được commit lên remote ở `compute-queue/<batch>/manifest.json`, vì fingerprint lấy từ byte trên remote. Job phủ kín dải shard, không chồng, không hở. Sau đó:

```sh
python3 scripts/compute-queue/queue.py --remote <tên-remote> <batch> list
python3 scripts/compute-queue/queue.py --remote <tên-remote> <batch> claim <job> <worker> --seconds 1800
python3 scripts/compute-queue/queue.py --remote <tên-remote> <batch> submit <job> <worker> <attempt> "$run_dir/summary.json"
python3 scripts/compute-queue/queue.py --remote <tên-remote> <batch> combine
```

`claim` phải thành công trên remote trước khi chạy mô phỏng của dải đó. `renew` và `release` giữ luật lease cũ. Push của CLI là fast-forward tới `refs/heads/codex/compute-queue` trên remote đã chọn.

## Kiểm thử tối thiểu

Fixture tổng hợp, sinh trong remote tạm, không lấy từ batch lịch sử:

```sh
python3 scripts/compute-queue/test_smoke.py
python3 scripts/compute-queue/test_audit.py -v
node --test scripts/economy-pilot/simulation.test.js
```

Smoke thực hiện `list`, `claim`, `submit`, `combine` với 4 scenario × 1 trial × 3 phương án. Sáu case `audit` cũng sinh fixture trong remote tạm.

Mã `audit` và 6 test lấy từ draft PR #24 (`cursor/tft-compute-queue-audit-0a03`, head `433e4cdc9503dc07525af8bb78ab88df905fe76f`). Base và head của #24 không đổi.

## Kiểm tra độ phủ

`audit` đọc cùng receipt và cùng phép kiểm dải với `combine`, nhưng không claim, không ghi file nộp và không push. Dải hỏng không chặn báo cáo: lệnh vẫn in những gì đã kiểm được. `list`, `combine` và các lệnh lease giữ nguyên cách từ chối dải lệch hoặc receipt lệch.

```sh
python3 scripts/compute-queue/queue.py --remote <tên-remote> economy-scale-20261201 audit
```

Báo cáo có `missing_jobs` (job chưa `submitted`), `missing_ranges` (shard trong manifest chưa có job), `overlapping_ranges`, `out_of_manifest`, `bad_receipts` (`receipt`, `lease`, `checksum`, `schema`, `fingerprint`, `range` hoặc `summary`) và `samples_checked`. `samples_checked` là tổng `scenarios` của các receipt đã qua đủ kiểm tra trên, không khử trùng. Cùng HEAD thì chạy lại ra cùng JSON. `combine` chỉ thành công khi báo cáo này `ok` và mọi job đã nộp đúng.

Batch `economy-scale-20261201` chỉ đọc receipt. Manifest scale không có `scenarioReserve` và hash `implementation` khác runner trong PR này, nên không chạy lại batch đó bằng runner mới.

## Ngoài phạm vi

Không đưa vào diff:

- Batch lịch sử, receipt, file claim và file submission dưới `compute-queue/economy-*`.
- Dataset VOD: `docs/vod-dataset.md`, `scripts/normalize-vod-dataset.py`, `scripts/test_normalize_vod_dataset.py`, `scripts/economy-pilot/audit-vod.py`.
- Ba đường dẫn schema dùng chung đã ghi ở #17: `docs/vod-input-schema.md`, `schemas/tft.vod.input.v1.schema.json`, `src/data/fixtures/vod-input-v1.example.json`.

Các file đó vẫn ở upstream `c80d2fd`. Hai bản schema realtime và compute khác blob; chưa chọn bản hợp đồng chuẩn.

## Dependency

Đã có trên master, không sửa trong PR này:

- `src/data/profile.js` và `src/engine/odds.js` được `simulation.js` import.
- `src/data/rules.js` chỉ được hash vào `implementation` của manifest. Blob của ba file này trùng `c80d2fd` và master `013450a6d57ad766401660e6999fa92f99cceb42`.

Không thêm:

- `numpy`, import bởi `compute-queue/python-worker.py`. Repo không khai báo numpy. `package.json` là vùng nóng và smoke không gọi worker Python. Không thêm file requirements.
