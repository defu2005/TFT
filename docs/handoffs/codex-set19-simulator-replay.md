# Hợp đồng log và bộ chấm replay thao tác Set 19

- Base #62 `0653c8c5f146bc27dc33bb01f7c95acaa72ba8a7`. Nhánh `codex/set19-simulator-replay`.
- Phần này nhận dữ liệu và chấm offline. Runner và recorder Windows do #44 triển khai trên #60. Kết quả đã kiểm bằng fixture tổng hợp. Chưa có bundle thu từ Windows để nghiệm thu.

## JSONL v1 cho recorder

Một file UTF-8 là một session và chỉ có một dòng header. Bộ đọc nhận LF, CRLF và BOM UTF-8 ở đầu file. Các dòng tiếp theo theo thứ tự recorder nhận hoặc ghi sự kiện. `tUs` là microgiây nguyên không âm từ cùng một gốc monotonic, tăng hoặc bằng nhau. Khi trùng `tUs`, thứ tự dòng quyết định. Trên Windows có thể dùng `Stopwatch.GetTimestamp()` trừ mốc session trước khi quy đổi theo `Stopwatch.Frequency`. Lưu số nguyên JSON an toàn. `deadlineUs`, `requestedUs`, `dispatchedUs` và `capturedUs` cùng miền đồng hồ này. Frame/PTS là tọa độ riêng của clip. `timeBase` của header là cặp tử/mẫu theo giây.

```json
{"type":"session","schemaVersion":"tft.simulator.replay.v1","sessionId":"fixture-01","source":"synthetic","clock":"monotonic_us","timeBase":[1,1000],"observationWindowUs":50000}
```

Dùng `source: "windows_recording"` cho bundle Windows và thêm `clipSha256` gồm 64 ký tự hex thường của file clip cuối cùng. `observationWindowUs` là thời gian chờ bằng chứng hiệu ứng tính từ **dispatch**. Cửa sổ này độc lập với hạn thẻ. 50 ms chỉ là giá trị fixture.

| `type` | Trường ngoài `tUs` | Nghĩa |
| --- | --- | --- |
| `capture` | `status: "ready" \| "lost"`, tùy chọn `at: {frame,pts}` | Ghi ready đầu session. Khi mất ảnh, thu hồi thẻ. Ready sau khi mất bắt buộc có frame/PTS mới; ảnh bằng hoặc cũ hơn ảnh xác lập mốc này không cấp thẻ. |
| `suggestion` | `id`, `at`, `stateRevision`, `action`, `deadlineUs`, tùy chọn `snapshotId` và `replaces` | Ghi lúc thẻ đã sẵn sàng để thao tác. Một emit có một permit dispatch. `replaces` chỉ thẻ đang hoạt động; emit mới hợp lệ thay thẻ đang hoạt động. |
| `refresh` | `suggestionId`, `stateRevision`, `at`, `deadlineUs` | Kéo hạn thẻ đang hoạt động nếu cùng revision, ảnh mới hơn và hạn về sau. Giữ nguyên ID và permit. |
| `invalidate` | `suggestionId`, `reason`, tùy chọn `at` | Thu hồi đúng thẻ. Kèm frame và PTS của bằng chứng nếu có. Ví dụ `shop_changed`, `stream_ended`, `hud_snapshot_conflict`. |
| `snapshotRejected` | `at`, `reason: "late" \| "conflict"` | Đánh dấu ảnh bị loại. Mâu thuẫn ở ảnh đang có hiệu lực hoặc mới hơn đóng thẻ và khiến bằng chứng dùng PTS mâu thuẫn thành unknown. |
| `actionRequested` | `attemptId`, `suggestionId`, `action` | Ghi ý định từ mô phỏng hoặc người kiểm thử. `attemptId` duy nhất trong session. |
| `actionDispatched` | `attemptId` | Ghi khi runner thực sự gửi input. Mọi dispatch, kể cả gửi sai hoặc gửi trùng, phải có dòng riêng. |
| `actionObserved` | `attemptId`, `status`, các trường bằng chứng bên dưới | Chỉ ghi quan sát sau khi đối chiếu nguồn độc lập. |

Dùng `action: {"kind":"buy","unitId":"varus","slot":1}` với slot 1–5 hoặc `{"kind":"roll"}` hay `{"kind":"xp"}`. Với thẻ HUD hiện tại, giữ `snapshotId`, `at.frame`, `at.pts`, `stateRevision` và ánh xạ `action`, `unitId`, `slot` từ output replay. Nếu producer có ID, giữ ID ấy. Nếu chưa có, dùng ID ổn định như `rev:7:hud-120` trong session. Nối mốc thẻ thực sự hiện từ `suggestionWritten` theo revision, frame và PTS. Recorder quy đổi lượng thời gian còn lại của `validUntilMediaMs` sang deadline cùng đồng hồ với dispatch, có trừ độ trễ vận chuyển trước khi thẻ hiện. Bản ghi thiếu clock chung cần được chuẩn hóa ở recorder trước khi chấm. Hạn là mốc loại trừ, dispatch đúng bằng deadline đã hết hạn.

`actionObserved` dùng một trong bốn trạng thái:

- `confirmed` cần `before`, `after`, `evidence` và `action` thực sự quan sát. Hai điểm là `{frame,pts,capturedUs}`, phải bao quanh dispatch. Ảnh trước bằng hoặc mới hơn ảnh làm cơ sở dispatch. Ảnh sau nằm trong cửa sổ quan sát.
- `unchanged` cần cùng cặp điểm và nguồn bằng chứng, ảnh sau ở cuối cửa sổ hoặc muộn hơn. Dòng này xác nhận đã kiểm cả khoảng cửa sổ và thấy trạng thái liên quan giữ nguyên. Thiếu đoạn giữa thì ghi unknown.
- `unknown` và `conflict` chỉ cần `attemptId` và `status` khi thiếu ảnh hoặc chữ số mâu thuẫn. Dùng `capture/lost` cho khoảng mất hình hệ thống.

Với fixture tổng hợp, `evidence: "simulator_event"` là trạng thái do mô hình kiểm thử cung cấp. Với ghi hình Windows, `evidence: "clip_review"` là bằng chứng được kiểm từ clip tại đúng frame/PTS. BUY đúng cần nhận dạng tướng và ô đã mua qua trạng thái trước/sau đủ rõ. Chỉ thấy click được gửi, vàng đổi hoặc shop trống thì chưa đủ để xác nhận BUY. Hãy ghi unknown nếu hai chuyển đổi sát nhau mà không tách được. Khi hai hành động được quan sát trong một attempt hoặc hai attempt dùng chung ảnh hiệu ứng, bộ chấm trả ambiguous.

`verdict` là JSONL **đầu ra**, một dòng cho mỗi attempt theo thứ tự request. Dòng có `sessionId`, `source`, `attemptId`, `suggestionId`, `action`, `requestedUs`, `verdict`, `reason`. Nếu có, dòng giữ `snapshotId`, `at`, `stateRevision`, `dispatchedUs`, `observedAt`, `observedAction`. Các verdict là `matched`, `no_effect`, `different_action`, `ambiguous`, `unknown`, `not_dispatched`, `unsafe_dispatch`. Sai cú pháp, đồng hồ đi lùi, chứng cứ không bao quanh dispatch hoặc bundle sai hash trả exit 1. Verdict chưa xác nhận là kết quả chấm hợp lệ và không làm CLI trả exit 1.

## Chạy fixture và nối bundle Windows

```sh
node scripts/score-set19-simulator.js --log src/data/fixtures/set19-simulator-replay/actions.jsonl
node --test src/replay/simulatorReplay.test.js
npm test
```

Giữ file clip, JSONL và bản chấm ở thư mục bằng chứng cục bộ. Không commit clip hoặc log ghi hình thật. Tính SHA-256 của đúng file clip cuối cùng. Nếu thay đổi trim, time base hoặc PTS khi xuất clip thì cập nhật các mốc trước khi ghi hash. Với clip có PTS mở đầu khác 0, giữ nguyên PTS nguồn thay vì đánh lại từ 0.

Lệnh xuất JSONL dưới đây dùng PowerShell 7 để giữ UTF-8.

```powershell
(Get-FileHash -Algorithm SHA256 .\recording.mkv).Hash.ToLowerInvariant()
ffprobe -v error -select_streams v:0 -show_entries stream=time_base:frame=best_effort_timestamp -of json .\recording.mkv
node .\scripts\score-set19-simulator.js --log .\session.jsonl --clip .\recording.mkv > .\verdicts.jsonl
```

Khi hiệu chỉnh, đối chiếu time base, vài mốc PTS đầu/cuối và cặp frame quanh mỗi dispatch với clip. Trong lần thu ban đầu, chọn `observationWindowUs` từ độ trễ capture và phản hồi đã đo, rồi lưu giá trị đó trong header để chạy lại cho cùng kết quả. So riêng trường hợp thấy hiệu ứng, cả cửa sổ giữ nguyên, và thiếu ảnh. CLI kiểm hash để ràng buộc clip với log. Việc xác nhận cặp frame và nội dung hành động thuộc recorder hoặc người review. Chưa kiểm bằng clip Windows thật.
