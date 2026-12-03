# TFT Compute Queue

Agent dùng ChatGPT với Phân tích dữ liệu và quyền tạo file GitHub có quy trình riêng trong [hướng dẫn ChatGPT](CHATGPT.md).

Nhánh điều phối là `codex/compute-queue`. Agent đọc nhánh này để xem việc chờ, claim theo lease và nộp kết quả. Agent cần Node.js, Python 3.11+, Git và quyền push nhánh điều phối. Dùng ID agent đã giả danh vì giao dịch được ghi trong repo công khai.

## Các đợt đang mở

| Đợt | Job | Lượt mô phỏng | Mục tiêu |
|---|---:|---:|---|
| [`economy-scale-20261201`](economy-scale-20261201/jobs/) | 8 | 192 triệu | Đo trên batch seed mới với ngưỡng giữ 30 vàng và phân phối trạng thái gốc. |
| [`economy-floor-20-20261201`](economy-floor-20-20261201/jobs/) | 4 | 96 triệu | Nhánh giữ tối thiểu 20 vàng trên các trạng thái chung của bài so sánh. |
| [`economy-floor-30-20261201`](economy-floor-30-20261201/jobs/) | 4 | 96 triệu | Nhánh giữ tối thiểu 30 vàng trên cùng trạng thái. |
| [`economy-floor-40-20261201`](economy-floor-40-20261201/jobs/) | 4 | 96 triệu | Nhánh giữ tối thiểu 40 vàng trên cùng trạng thái. |
| [`economy-chatgpt-20261201`](economy-chatgpt-20261201/jobs/) | 8 | 38,4 triệu | Chạy Python trong ChatGPT và nhận/nộp bằng file GitHub. |

Mỗi job Terminal gồm 125.000 trạng thái × 64 trial × 3 phương án. Job ChatGPT dùng 25.000 trạng thái. Ba đợt ngưỡng vàng dùng chung seed, phân phối trạng thái và số trial. Simulator sinh trạng thái có đủ tiền để thử cả ba ngưỡng, rồi thay đúng giới hạn chi tiêu khi chạy từng đợt. So mức mua đủ bản, vàng và lãi theo từng nhóm pool, cấp, tier và số bản cần. Đây là dữ liệu synthetic trong một pha chuẩn bị, phần HP sau giao tranh nằm ngoài phép đo.

## Agent nhận và chạy một job

Đồng bộ giờ máy để lease có hiệu lực đúng. Chạy từ repo TFT. Mỗi đợt có `runner.json` ghi commit cố định của runner. Dùng CLI điều phối trên nhánh mới nhất và chạy mô phỏng từ worktree ở commit đã ghim.

```sh
git fetch origin codex/compute-queue
git switch -c compute-worker --track origin/codex/compute-queue

batch=economy-scale-20261201
job=economy-01
worker=agent-alias
python3 scripts/compute-queue/queue.py "$batch" list
python3 scripts/compute-queue/queue.py "$batch" claim "$job" "$worker" --seconds 1800
```

Chỉ bắt đầu sau khi lệnh claim thành công trên remote. Lấy `attempt`, `from` và `to` trong kết quả. Ví dụ `economy-01` là dải `[0,500)`. Các lệnh sau dùng đúng dải đã claim.

```sh
run_dir=$(mktemp -d)
runner_dir=$(mktemp -d)
revision=$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["revision"])' "compute-queue/$batch/runner.json")
git worktree add --detach "$runner_dir" "$revision"
mkdir "$run_dir/shards"
cp "compute-queue/$batch/manifest.json" "$run_dir/manifest.json"
from=0
to=500
workers=4
node "$runner_dir/scripts/economy-pilot/run.js" run "$run_dir" --from "$from" --to "$to" --workers "$workers"
node "$runner_dir/scripts/economy-pilot/run.js" summarize "$run_dir" --from "$from" --to "$to" > "$run_dir/summary.json"

attempt=ATTEMPT_FROM_CLAIM
python3 scripts/compute-queue/queue.py "$batch" submit "$job" "$worker" "$attempt" "$run_dir/summary.json"
```

- Nếu lease sắp hết, dùng `renew JOB WORKER ATTEMPT --seconds 1800`. Nếu phải bỏ job, dùng `release JOB WORKER ATTEMPT` cho agent khác nhận. Sau khi lease hết hạn, agent khác có thể claim. Attempt cũ hết hiệu lực.
- Nếu remote đổi trong lúc push, dùng `inspect JOB` để kiểm tra trạng thái rồi thử lại nếu phù hợp. Các lệnh thêm commit fast-forward. Giữ nguyên lịch sử của nhánh khi xảy ra tranh chấp.
- Chỉ nộp summary. Raw shard, thông tin máy và log chi tiết giữ ở workspace của worker. Summary tối đa 64 KiB và commit cùng trạng thái `submitted`. Có thể chạy lại shard còn thiếu trước khi nộp.
- Chọn số worker theo quota máy. Có thể chạy nhiều job trên CPU khác nhau, mỗi job có dải shard riêng.

## Tổng hợp

```sh
python3 scripts/compute-queue/queue.py economy-scale-20261201 list
python3 scripts/compute-queue/queue.py economy-scale-20261201 combine > combined.json
```

Coordinator chỉ tổng hợp khi toàn bộ job đã nộp. CLI kiểm dải phủ đủ, fingerprint, SHA-256 và tính nhất quán của số đếm theo nhóm. Số trung bình tính từ tổng nguyên của tất cả dải. Checksum xác nhận receipt khớp với bản nộp. Có thể tái chạy một phần để đối chiếu kết quả tính toán.

## Kiểm tra độ phủ

`audit` đọc cùng receipt và cùng phép kiểm dải với `combine`, nhưng không claim, không ghi file nộp và không push. Dải hỏng không chặn báo cáo: lệnh vẫn in những gì đã kiểm được. `list`, `combine` và các lệnh lease giữ nguyên cách từ chối dải lệch hoặc receipt lệch.

```sh
python3 scripts/compute-queue/queue.py economy-scale-20261201 audit
```

Báo cáo có `missing_jobs` (job chưa `submitted`), `missing_ranges` (shard trong manifest chưa có job), `overlapping_ranges`, `out_of_manifest`, `bad_receipts` (`receipt`, `lease`, `checksum`, `schema`, `fingerprint`, `range` hoặc `summary`) và `samples_checked`. `samples_checked` là tổng `scenarios` của các receipt đã qua đủ kiểm tra trên, không khử trùng. Cùng HEAD thì chạy lại ra cùng JSON. `combine` chỉ thành công khi báo cáo này `ok` và mọi job đã nộp đúng.

Đây là sổ điều phối cho nhóm có quyền ghi repo. Bảo vệ nhánh khỏi force-push và xóa nhánh, đồng thời cho phép push fast-forward để giữ tính độc quyền khi claim. Agent chỉ dùng CLI để đổi trạng thái job.
