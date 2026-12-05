# Producer thử BUY Set 19

**Live `NOT_RUN`.** Máy Windows có client luyện tập, layout/profile đã duyệt và ca capture thật còn cần xác minh. Producer chỉ đọc cửa sổ và phát bằng chứng. Runner #70 giữ quyền quyết định gửi input.

- Base #74 `4d2e9c425ceb0e8eca62ee75b3ec617fb790dcfa`.
- Runner #70 `a7b837929efe0b355fca56e0e4e11273e7ea8c25`.
- Scorer #64 `add2b7e9f309be255c6e2ee3725e038f0c889aa4`.

## Kiểm offline

Từ gốc checkout producer, đặt `RUNNER_ROOT` và `SCORER_ROOT` thành hai checkout đúng SHA. Python cần Pillow; probe bundle cần FFmpeg FFV1 và FFprobe.

```sh
TFT_SMOKE_RUNNER_ROOT="$RUNNER_ROOT" node --test test/harness/windows-buy-producer/producer.test.mjs scripts/show-set19-suggestions.test.js src/replay/hudReplay.test.js
python3 -B -m unittest discover -s test/harness/windows-buy-producer -v
PYTHONPATH=scripts python3 -B -m unittest -q test_set19_calibration_bundle test_set19_replay_context test_set19_hud
python3 -B "$RUNNER_ROOT/test/harness/windows-buy-loop/prove_scorer.py" --scorer-root "$SCORER_ROOT" --out "$(mktemp -d)/proof"
```

Test CLI chạy renderer thật với một ảnh đại diện dưới dạng frame/HUD replay, đọc ack viết thẻ rồi kiểm nguyên feed tại `BuyCase.read` của #70 với execute tắt. Feed vẫn có `observation.source=replay`, không có epoch capture, và phải bị từ chối trước attempt. Các ca nối scorer dùng fixture synthetic có sẵn của #70, gồm một dispatch chỉ trong mô hình. Thiếu ảnh sau trả `unknown`.

## Dry-run Windows sau khi có layout đã duyệt

Cần Windows có Python, pywin32, Pillow, Tesseract, Node, FFmpeg và FFprobe. Chạy preflight #49 và duyệt profile HUD/context cho patch, UI scale, DPI, origin, size và backend `screen` trước. Worker chỉ dùng vùng client foreground ghim, kiểm identity/geometry/DPI trước và sau chụp, và không chuyển backend. Người vận hành xác minh UI scale và patch. `profileApproval.reference` ghi tham chiếu của người duyệt, còn SHA ràng buộc đúng hai file profile đã duyệt.

File producer JSON đặt cục bộ, ngoài repo:

- `window` gồm `hwnd`, `pid`, `title` chính xác của cùng cửa sổ từ config #70.
- `profileApproval` gồm `reference`, `layout`, `hud`, `context`. Hai mục profile có `path` (tuyệt đối hoặc tương đối với config) và `sha256` hex thường. Layout theo #74 với `patch`, `uiScalePercent`, `dpiScalePercent`, `clientOriginPx`, `clientSizePx`, `backend: "screen"`.
- `decision` là config của decider hiện có, có một priority và `purchaseMode: "visible_bench"`. Giữ `rollContext` rỗng. Cấu hình decider dùng các bảng đã duyệt cho patch và cấp đang thử.
- Config #70 ghim cùng tướng, tọa độ slot thực và `stateRevision: 1` cho ca một thẻ. Kiểm lại khi mở ca mới.

Lệnh dưới là dry-run sau khi có đủ điều kiện. Giữ cửa sổ TFT ở foreground suốt ca. File event, renderer timings, config và toàn bộ output ở ngoài repo.

```powershell
$caseDir = Join-Path $env:TEMP ('tft-set19-producer-' + [guid]::NewGuid())
New-Item -ItemType Directory -Path $caseDir | Out-Null
$events = Join-Path $caseDir 'events.jsonl'
$bundle = Join-Path $caseDir 'bundle'
$timings = Join-Path $caseDir 'renderer.jsonl'
New-Item -ItemType File -Path $events | Out-Null

python -B "$runnerRoot\test\harness\windows-buy-loop\run.py" --config $runnerConfig --events $events --out $bundle --arm-delay 5 --renderer-timings $timings |
    Where-Object { $_ -eq 'ARMED' } |
    node "$producerRoot\scripts\produce-set19-buy-smoke.js" --windows-read-only --config $producerConfig --events $events --timings $timings --runner-timeline "$bundle\timeline.jsonl"
Get-Content "$bundle\timeline.jsonl" -Tail 1
```

Đọc outcome của runner từ timeline. Dry-run đạt khi có `input_skipped` và không có `input_attempt` hoặc `input_sent`. Export/chấm với `--clip` như handoff #70. Trạng thái capture, timing và clip của ca Windows chưa được xác minh bằng máy thật trong bản này.

Luồng phát một cặp HUD/suggestion sau ack `suggestionWritten` khớp frame, PTS, revision, thời điểm emit và TTL. Ack chứng minh renderer đã ghi output. Capture mới sát ack, đổi identity, lỗi clock hoặc hết TTL đóng cửa trước khi phát thẻ. Sau phát, HUD mới vẫn đi qua cổng #70; producer chỉ thu hồi thẻ theo đúng identity và không phát replacement trong cùng ca. Capture giữa hai lần kiểm cửa sổ và lúc runner nhận input vẫn chịu giới hạn lập lịch của hệ điều hành.
