# Bàn giao: audit độ phủ compute queue

- Nhánh: `cursor/tft-compute-queue-audit-0a03`
- Commit mã: `c4f6520f10f607f257ac9b2dd9d27332bf785199`
- Agent / người: Cursor Agent
- Ngày: 2026-12-03
- Trạng thái: xong mốc

`HANDOFF.md` ở gốc thuộc nhánh dependency `codex/compute-queue` và được giữ nguyên. Bàn giao của mốc này nằm ở file này.

## Mục tiêu

Thêm lệnh `audit` chỉ đọc cho `scripts/compute-queue/queue.py`. Báo cáo liệt kê job chưa nộp, dải shard còn trống, dải trùng, dải ngoài manifest, receipt/schema/fingerprint sai, và tổng scenario đã qua kiểm. `combine` giữ nguyên đầu ra. Lease, file nộp và remote không đổi.

## Đã xong

- `audit` dùng lại `legacy_partition_error` (đúng bước kiểm dải cũ) và `read_receipt` (đúng bước checksum, lease, schema, fingerprint của `combine`).
- `list`, `combine` và lệnh lease vẫn từ chối dải lệch bằng đúng câu lỗi cũ.
- Test tổng hợp và README của workstream nằm ở commit `c4f6520f10f607f257ac9b2dd9d27332bf785199`.

## Kết quả đo (nếu có)

Đây là kiểm tra toàn vẹn receipt và độ phủ shard trên fixture tổng hợp, cộng thêm smoke đọc batch economy đã có. Không đối chiếu nhãn tay, không chạy lại simulator, không phải độ chính xác chiến thuật.

| Thứ đo | Phiên bản | Lệnh | Số mẫu | Kết quả | Ghi chú |
|---|---|---|---|---|---|
| Test tổng hợp | `c4f6520f10f607f257ac9b2dd9d27332bf785199` | `python3 scripts/compute-queue/test_audit.py -v` | 6 test, exit 0, 1.395s, Python 3.12.3 | OK | Fixture sinh trong git remote tạm. Không dùng batch economy. |
| Đủ phủ | cùng commit | cùng lệnh, `test_sufficient_coverage_keeps_combine_output` | `samples_checked` 4 scenario | `ok` true; `combine` ra `jobs` 2, `scenarios` 4, `trialsPerArm` 4, mean 0 | Hai lần `audit` và hai lần `combine` ra cùng stdout. HEAD remote không đổi. |
| Thiếu job | cùng commit | `test_missing_job_and_missing_range` | 2 scenario của job đã nộp | 1 job `queued`; `combine` báo `job not submitted: job-b` | Dải vẫn khít. |
| Thiếu dải | cùng commit | cùng test | 2 scenario | `missing_ranges` `[1,2)`; `list` báo `job partition is incomplete` | |
| Trùng dải | cùng commit | `test_overlap_and_range_outside_manifest` | 6 scenario, không khử trùng | overlap `[1,2)` của `job-a` và `job-b`; `list` báo `job partition has a gap or overlap` | |
| Ngoài manifest | cùng commit | cùng test | 4 scenario | `job-b` `to` 3, `manifest_to` 2 | |
| Receipt hỏng | cùng commit | `test_corrupt_receipt_schema_and_fingerprint` | 2 scenario hợp lệ, 5 receipt xấu | checksum, schema, fingerprint, lease, JSON | `combine` dừng ở `summary checksum mismatch`. Chạy lại ra cùng JSON. |
| Smoke scale | dữ liệu trên `c80d2fd18f2c2e29b865b39162267b3a9d4bca6c`, mã audit `c4f6520f` | `python3 scripts/compute-queue/queue.py --remote queue economy-scale-20261201 audit` rồi `combine` | `samples_checked` 1.000.000 scenario; `trialsPerArm` 64.000.000 | `ok` true, 0 job thiếu, 0 dải lệch, 0 receipt xấu; `combine` `jobs` 8 | Remote local trỏ đúng commit dependency. HEAD remote không đổi. Chạy lại cùng JSON. |
| Smoke floor 20/30/40 | cùng dữ liệu | `audit` từng batch `economy-floor-20/30/40-20261201` | 500.000 scenario mỗi batch | `ok` true, danh sách lỗi rỗng | Manifest `scenarios` 500.000, `trials` 64, `shardSize` 250. |
| Smoke ChatGPT | cùng dữ liệu | `audit economy-chatgpt-20261201` | 200.000 scenario | `ok` true, danh sách lỗi rỗng | Manifest `scenarios` 200.000, `trials` 64, `shardSize` 250. |

`samples_checked` là tổng `scenarios` của receipt đã qua kiểm, không khử dải trùng và không nhân số trial. README của các đợt ghi lượt mô phỏng = scenario × trial × 3 phương án. Với manifest trên, con số đó là 192.000.000 (scale), 96.000.000 (mỗi floor) và 38.400.000 (ChatGPT). Smoke không tính lại các lượt đó từ simulator.

## Đang chạy

Không có tiến trình nền.

## Chưa xong / bị chặn

- Chưa merge. Phụ thuộc chưa merge: nhánh `codex/compute-queue` tại `c80d2fd18f2c2e29b865b39162267b3a9d4bca6c`. Gốc master lúc giao việc: `013450a6d57ad766401660e6999fa92f99cceb42`. Nhánh này tách từ commit dependency, không tách từ master trống, vì `queue.py` chưa có trên master.
- Ticket đề nghị nhánh `codex/tft-compute-queue-audit`. Phiên này dùng `cursor/tft-compute-queue-audit-0a03` theo mẫu nhánh của phiên cloud.
- `docs/agents/claims.md` trên `origin/master` vẫn chỉ có dòng ví dụ. Ticket #17 giao file `scripts/compute-queue/queue.py`, test và README của workstream. Bảng claim không bị sửa.

## Yêu cầu dữ liệu

- Yêu cầu tôi đã gửi: không.
- Yêu cầu gửi cho tôi đang chờ: không.
- Dữ liệu tôi đã giao: không có schema dữ liệu mới. Báo cáo `audit` là JSON in ra stdout.

## Quyết định đã chốt

- `samples_checked` đếm scenario của receipt hợp lệ, không đếm trial và không khử trùng. Lý do: receipt lưu số scenario, còn trial nằm trong manifest.
- Lệnh lease và `combine` thành công giữ nguyên câu lỗi dải và hình dạng JSON. Audit là lệnh mới, `strict_partition=False`, nên dải hỏng vẫn được in thay vì thoát ngay.
- Không đưa batch economy vào test bắt buộc. Smoke chỉ đọc commit dependency qua remote local.

## Rủi ro và giả định

- Merge vào `master` trước khi `codex/compute-queue` vào master sẽ kéo theo cả lịch sử đợt economy của nhánh đó. PR để draft và trỏ base vào `codex/compute-queue`.
- Nếu job thiếu khóa `from` hoặc manifest không đọc được, `audit` vẫn thoát lỗi như `list`/`combine`, không trả báo cáo từng phần.
- Smoke xác nhận receipt hiện có trên commit dependency. Nó không chứng minh simulator sẽ ra cùng số nếu chạy lại.

## Cách tiếp tục

1. `git fetch origin cursor/tft-compute-queue-audit-0a03 && git switch cursor/tft-compute-queue-audit-0a03`
2. `python3 scripts/compute-queue/test_audit.py -v`
3. Đọc `scripts/compute-queue/queue.py` (`audit`, `read_receipt`, `legacy_partition_error`) và mục "Kiểm tra độ phủ" trong `compute-queue/README.md`.
