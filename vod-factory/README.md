# TFT VOD Factory

**Tài liệu chung:** [Chuẩn dữ liệu Vision v1](docs/DATA-STANDARD.md) · [Runbook audit RC1](docs/RC1-RUNBOOK.md).

**Công cụ quét bổ trợ:** [TFT VOD Frame Worker](skills/FRAME-WORKER.md) cho worker đã có clip và cần quét native frame, giữ PTS hoặc trích ảnh để đọc.

**Tạm dừng mở rộng:** kiểm tra `intake-state.json` tại ref đang ghi trước khi đăng ký nguồn hoặc enqueue clip. Khi `paused`, không đăng ký, tải hay giao clip mới; chỉ kiểm toán và tiếp tục các job cũ.

Pilot phân tích hậu trận/offline, GitHub là sổ điều phối duy nhất. Không backend, DB, dashboard hay MCP. Không lưu video hoặc link media mang token lên GitHub. Nhánh riêng `codex/tft-vod-factory` trong repo public TFT Coach; không ghi dữ liệu riêng tư, token, URL Library hoặc clip. Một nhánh điều phối, mỗi Dot có `worker_id` ổn định; các phiên ChatGPT do cùng Dot điều phối phải có ID khác nhau.

| Thư mục | Vai trò |
|---|---|
| `sources/<platform>/<vod_id>.json` | Đăng ký nguồn chuẩn hóa, create-only. Worker chỉ tải sau khi push thành công. Giữ nguyên bản ghi để không thu thập trùng. |
| `jobs/<job_id>.json` | Trạng thái, worker, attempt, lease, phiên bản skill, đường dẫn kết quả được nhận. |
| `manifests/<job_id>.json` | Hash nguồn và clip, PTS từng frame, biên core/context và tham chiếu media ngoài Git. |
| `results/<job_id>/<attempt_id>/` | Timeline, sự kiện, evidence metadata, benchmark, receipt bộ file. |
| `feedback/<job_id>/<attempt_id>.json` | Vấn đề, bằng chứng, đề xuất; coordinator gộp theo nguyên nhân. |
| `references/` | Chỉ tài liệu/ảnh đã xác minh, có nguồn, Set/patch nếu biết và hash. |
| `skills/` | Bản pin đang dùng, changelog và regression gate. Không ghi đè bản cũ. |

## Vận hành

Checkout nhánh `codex/tft-vod-factory`, vào thư mục `vod-factory/`. Cài Python 3.11+, git, ffmpeg/ffprobe có libx264; đồng bộ giờ UTC. Worker có quyền GitHub Contents write trên repo thì chạy CLI từ bản clone. Worker chỉ dùng ChatGPT không có Git vẫn phân tích được: coordinator claim trước, đưa media + manifest + skill đã pin cho từng chat; nhận 5 file đầu ra, kiểm bằng chứng và submit thay. Không đưa credential vào chat. Mẫu giao việc ở [WORKER.md](WORKER.md). Nếu Dot chỉ có connector, xem [CONNECTOR.md](CONNECTOR.md).

```sh
python tools/factory.py register twitch 2940354550 dot-chau
# tải VOD/đoạn được phép vào media/ hoặc storage ngoài Git, xác minh VOD time của PTS=0
python tools/clip.py media/source.mp4 twitch/2940354550 0 0 360 work/cuts --anchor-note 'full source with verified PTS zero'
# Từng JSON ở work/cuts chứa job_id; lấy digest từ skills/version.json
python tools/factory.py enqueue JOB work/cuts/JOB.json SKILL_SHA256
python tools/factory.py inspect JOB
python tools/factory.py claim JOB worker-a CURRENT_BLOB_SHA --seconds 1800
python tools/factory.py renew JOB worker-a ATTEMPT CURRENT_BLOB_SHA --seconds 1800
python tools/factory.py submit JOB worker-a ATTEMPT CURRENT_BLOB_SHA work/analysis-JOB
python tools/merge.py twitch/2940354550 timeline > work/merged-timeline.jsonl
# Hoặc: python tools/factory.py fail JOB worker-a ATTEMPT CURRENT_BLOB_SHA 'không mở được video'
```

Mọi lệnh ghi fetch nhánh trước, tạo commit con từ đúng head rồi push fast-forward, không force/rebase/merge các cập nhật đã xung đột. Hai tiến trình đọc cùng head không thể cùng push hai commit con. Mọi lần sửa job phải khớp cả blob SHA hiện tại, worker/attempt và lease chưa hết hạn (trừ claim hợp lệ). Nếu head đổi, đọc lại trước khi thử; lỗi lặp khi source đã tồn tại là kết thúc, không được tải lại. Đường dẫn source dùng ID nền tảng, không dùng URL đầy đủ làm khóa. YouTube ID giữ nguyên hoa/thường. Lease hết hạn có thể được nhận lại bằng attempt mới; lần submit cũ không được phép ghi tiếp. Nếu worker gửi trước lúc hết hạn mà phản hồi đến muộn, thứ tự commit trên remote quyết định; kiểm tra head trước khi kết luận. Không sửa các file điều phối bằng merge tự động hay GitHub UI khi đã mở nhiều worker. Kết quả + receipt + trạng thái cập nhật trong một commit; ghép chỉ từ `accepted_result` của job `submitted`.

Mỗi core 180 giây, ngữ cảnh tối đa 3 giây ở mỗi đầu, cắt bớt nếu chạm giới hạn recording. Core là `[start,end)`: ngay tại ranh giới thuộc job sau. Context dùng để đối chiếu, không xuất thêm timeline/sự kiện sở hữu. Nếu khoảng bất định cắt ngang ranh giới, ghi một ứng viên `ambiguous` để coordinator xét, không tự tạo hai event. Cutter giữ frame gốc 1:1 về pixel và PTS tương đối, bỏ audio (pilot Vision); MP4 lossless có thể nặng, phân phối qua kho media riêng hoặc tái tạo trên máy worker từ đúng nguồn. Không dùng FPS trung bình của file con thay cho PTS. Mốc VOD tuyệt đối chỉ đáng tin bằng mốc neo input, không do ffmpeg tự xác nhận. Nếu tải lại, phải kiểm hash trước khi dùng lại manifest. Không commit video vào repo, kể cả LFS. PNG bằng chứng giữ riêng, repo lưu tên/hashes; QA cần truy cập đúng asset.

## Kiểm định trước khi mở nhiều worker

1. `python -m unittest discover -s tests -v` chạy hai client Git ghi đồng thời trên Git remote bare; một thắng, một bị từ chối; kiểm stale SHA, worker cũ, biên clip và atomic submission.
2. **Chưa thay thế chạy thật trên GitHub**: dùng `python tests/remote_race.py origin factory-race-YYYYMMDD` trên nhánh thử nghiệm mới, có Contents write. Repository settings phải chặn force-push trên nhánh điều phối nhưng cho phép actor ghi trực tiếp (không bắt PR cho state writes). Không dùng nhánh chạy production cho thử nghiệm.
3. Chạy một pilot nguồn thật; kiểm hash media và bằng chứng, chỉ so coverage/accuracy nếu biết đã chấm gì. Kiểm quality bằng 2 người gán nhãn clip roll-down nhanh trước khi tăng số worker. Đo riêng thời gian decode, trích ảnh và semantic review.
4. Gộp feedback theo triệu chứng/căn nguyên, cập nhật ở candidate riêng, chạy regression + đối soát trên clip giữ lại. Coordinator duyệt trước khi pin cho job mới; job cũ giữ nguyên SHA. Không tự phát hành.

Pilot ban đầu: một đoạn 40 giây Kiyoon, chia hai core 20 giây để thử giao nhau, không phải phân tích trọn VOD. Bản 180 giây là mặc định của cutter. Xem [PILOT.md](PILOT.md).
