# Checklist nghiệm thu TFT trên Windows

**Live: `NOT_RUN`.** Máy phiên này là Linux. Cần máy Windows được phép sử dụng, chủ máy đã mở TFT ở góc nhìn của mình trong pha chuẩn bị, và nguồn sự kiện live Set 19 đã được duyệt. [Smoke #49](README.md) kiểm capture/OCR. [Ứng viên #57](https://github.com/defu2005/TFT/pull/57) chỉ đổi kiểm thử writer và kế thừa renderer replay.

## 1. Capture đúng cửa sổ

- [ ] Từ checkout chứa checklist, dựng worktree #49, giữ TFT hiển thị, bỏ minimize, đóng các cửa sổ TFT trùng và xác nhận đúng trận, kích thước vùng client và HUD bằng mắt. Chạy capture `window`. Nếu PrintWindow trả ảnh đen, ghi lần thử đó rồi thử riêng `screen` khi TFT thực sự ở foreground.
- [ ] Kiểm `exitCode=0`, `status=pass`, `liveClient=SAMPLED`, `cleaned=true` và có ít nhất một mẫu HUD dùng được khớp cửa sổ quan sát. Đọc `samples`, `frames` và `latencyMs.capture/recognition/endToEnd` (n, p50/p95/max). Khi tiêu đề mơ hồ hoặc HUD không khớp, dừng và ghi lý do.

```powershell
$proof = Join-Path $env:TEMP ('tft-acceptance-' + [guid]::NewGuid())
New-Item -ItemType Directory $proof | Out-Null
Copy-Item .\docs\windows-live\acceptance-evidence.template.json "$proof\acceptance.json"
$preflight = "${proof}-worktree"
git worktree add --detach $preflight 19e4edaaef5a21d2447099a663108d9da6fba683
if ($LASTEXITCODE -ne 0) { throw 'Cannot check out #49' }
Push-Location $preflight
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\windows-live-preflight.ps1 -Mode Live -Capture window -Samples 3 -TimeoutSec 20 -SummaryPath "$proof\preflight-summary.json"
$preflightExit = $LASTEXITCODE
Pop-Location
Get-Content "$proof\preflight-summary.json" -Raw | ConvertFrom-Json
```

## 2. Giao dịch và thu hồi thẻ

- [ ] Trước khi chạy, xác nhận producer live đã được duyệt có capture cùng máy, HUD/ROI và profile đúng patch Set 19, context self-view/planning còn mới, cùng bằng chứng cho hành động đã chọn: ô/giá/chỗ bench khi buy, giá/shop khi roll, cấp/XP/vàng khi XP. #49 dùng reader mặc định Set 18. #57 có CLI replay yêu cầu `--video` và renderer nhận stdin. Còn thiếu producer nối capture Windows với observation, decider và stream sự kiện live Set 19 ở hai SHA này.
- [ ] Khi producer đã có, chạy consumer ở checkout #57 `6981b7b20da1c4f3f8da8fbb7f55caf5d821cc10`, ở vế nhận của pipe cùng máy: `node .\scripts\show-set19-suggestions.js --live-clock --timings "$proof\renderer-timing.jsonl"`. Producer phát `suggestion`, `suggestionRefresh` hoặc `invalidate` theo contract, với frame/revision, mốc media, hạn và `emittedAtMs` trên cùng máy.
- [ ] Chọn **một** buy, roll hoặc XP. Khi thẻ tương ứng đang còn hiệu lực, người chơi tự thao tác đúng một lần. Xác nhận thay đổi thật trên HUD: buy đổi ô hoặc số quân/vàng, roll đổi shop và vàng theo giá (có thể 0), XP đổi XP/cấp và vàng. Khớp frame/revision của thẻ bị thu hồi. Nếu thẻ hết hạn trước thao tác, ghi ca TTL riêng và giữ phép thử thu hồi do giao dịch chưa đạt.
- [ ] Ghi capture → emit → receive → write, thời điểm thấy giao dịch, invalidate và lúc màn hình xóa thẻ. Tính `writtenAtMs - capturedAtMs` và `clearedAtMs - actionObservedAtMs` theo cùng đồng hồ, ghi sai số của phép quan sát. Kiểm thẻ cũ biến mất trước hạn hiệu lực đang áp dụng, không hiện lại. Lưu riêng lý do thật. Renderer `--timings` chỉ ghi lúc viết thẻ, nên phải có quan sát terminal có timestamp cho lúc xóa. Thiếu timestamp thì để trống và ghi timing chưa xác minh. Mốc 250 ms trong replay là TTL cấu hình, dùng để đối chiếu với hạn của lần chạy.

## 3. Chốt bằng chứng

Điền [acceptance.json](acceptance-evidence.template.json) trong temp, giữ cùng `preflight-summary.json` và `renderer-timing.jsonl` nếu tạo được. Chỉ chia sẻ SHA, phiên bản, số đếm, thời gian, loại hành động, revision và lý do đã rà soát. Giữ ảnh, tên cửa sổ/người chơi, Riot ID, đường dẫn máy và stdout/HUD thô khỏi gói chia sẻ. Capture `SAMPLED` chỉ chốt mục 1. Giữ Live `NOT_RUN` nếu thiếu máy/client hoặc producer. Nếu đã chạy đủ mới quyết định `PASS` hoặc `FAIL` cho giao dịch và thu hồi.
