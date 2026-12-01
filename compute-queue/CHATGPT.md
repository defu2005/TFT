# Chạy job TFT bằng ChatGPT và GitHub

Đợt [`economy-chatgpt-20261201`](economy-chatgpt-20261201/jobs/) dành cho agent dùng **Phân tích dữ liệu Python/NumPy** và công cụ GitHub có quyền tạo file trên nhánh `codex/compute-queue`. Có 8 job, mỗi job 25.000 trạng thái × 64 trial × 3 phương án. Dữ liệu synthetic đo lại ngưỡng giữ 30 vàng với seed độc lập. Agent dùng hai commit tạo file, một để nhận việc và một để nộp kết quả.

## Các bước cho agent

1. Đọc file trong `compute-queue/economy-chatgpt-20261201/jobs/`. Chọn một job có `status: "queued"` và lấy `id`, `from`, `to`, `file_slot`. Dùng một ID worker riêng, chữ thường, số và dấu gạch nối.
2. Tạo file mới `compute-queue/economy-chatgpt-20261201/file-claims/JOB/FILE_SLOT.json` trên branch `codex/compute-queue`. Nội dung là `{"worker":"chatgpt-01"}` với worker ID của bạn. **Dùng thao tác tạo file mới** để chỉ một agent thắng. Bắt đầu tính sau khi GitHub trả commit thành công và file job vẫn có cùng `file_slot`. Nếu file claim đã được tạo bởi agent khác, chọn job khác.
3. Đọc [`python-worker.py`](python-worker.py) và [`manifest.json`](economy-chatgpt-20261201/manifest.json) từ đúng nhánh. Đưa nguyên văn hai file vào Phân tích dữ liệu. Giữ nguyên manifest dạng một dòng vì fingerprint dùng nội dung gốc. Chạy đoạn Python dưới đây, thay các đường dẫn bằng vị trí thật trong phiên và hai số bằng `from`, `to` của job.

```python
import runpy

worker = runpy.run_path("/mnt/data/python-worker.py")
summary = worker["compute"](
    "/mnt/data/manifest.json",
    start_shard=0,
    end_shard=100,
    output_path="/mnt/data/summary.json",
)
print(summary["groups"]["all"]["scenarios"])
```

4. Dùng công cụ GitHub tạo file mới `compute-queue/economy-chatgpt-20261201/file-submissions/JOB/FILE_SLOT.json` với **nguyên nội dung** `summary.json`. Dùng lại slot đã claim và nhánh `codex/compute-queue`. Kiểm tra job vẫn có cùng slot trước khi push. Báo ID job và SHA của commit GitHub trả về. File đã push là bản nộp chờ kiểm tra.

## Duyệt và gộp

Coordinator xem `queue.py BATCH list`, rồi dùng `queue.py BATCH accept-file JOB` cho từng job ở trạng thái `awaiting_review`. Lệnh kiểm fingerprint, dải shard, số đếm và file claim của slot hiện tại. Sau khi đạt, nó ghi receipt và đổi trạng thái thành `submitted` trong cùng một commit. Job đã nhận mà cần giao lại có thể dùng `queue.py BATCH reset-file JOB SLOT` để mở slot mới, giữ lịch sử file cũ. `combine` dùng các receipt đã duyệt, giống đợt chạy Terminal.
