# TFT Compute Queue

Nhánh điều phối là `codex/compute-queue`. Agent đọc nhánh này để xem việc chờ, claim theo lease và nộp kết quả. Agent cần Node.js, Python 3.11+, Git và quyền push nhánh điều phối. Dùng ID agent đã giả danh vì giao dịch được ghi trong repo công khai.

## Đợt đang mở

`economy-scale-20261201` kiểm độ ổn định của mô phỏng kinh tế trên batch seed mới. Có 8 job `economy-01` đến `economy-08`, phủ đủ 4.000 shard. Mỗi job gồm 125.000 trạng thái × 64 trial × 3 phương án. Cả đợt là **192 triệu lượt mô phỏng ngắn**. Đây là dữ liệu synthetic cho một pha chuẩn bị, với ba phương án giữ cấp, roll và lên cấp rồi roll. Kết quả đo theo cấp, tier, số bản cần và mức độ cạnh tranh pool.

## Agent nhận và chạy một job

Đồng bộ giờ máy để lease có hiệu lực đúng. Chạy từ repo TFT. Lấy đúng code trên nhánh điều phối vì manifest ghim hash từng file runner.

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
mkdir "$run_dir/shards"
cp "compute-queue/$batch/manifest.json" "$run_dir/manifest.json"
from=0
to=500
workers=4
node scripts/economy-pilot/run.js run "$run_dir" --from "$from" --to "$to" --workers "$workers"
node scripts/economy-pilot/run.js summarize "$run_dir" --from "$from" --to "$to" > "$run_dir/summary.json"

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

Đây là sổ điều phối cho nhóm có quyền ghi repo. Bảo vệ nhánh khỏi force-push và xóa nhánh, đồng thời cho phép push fast-forward để giữ tính độc quyền khi claim. Agent chỉ dùng CLI để đổi trạng thái job.
