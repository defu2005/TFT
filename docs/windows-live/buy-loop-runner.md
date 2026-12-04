# Runner nghiệm thu BUY trên Windows

**Live `NOT_RUN`.** Base [#60](https://github.com/defu2005/TFT/pull/60) `323d65baa0c503a54d7f6af7588f33a20409c75c`, sau preflight #49. Output tham chiếu [#62](https://github.com/defu2005/TFT/pull/62) `0653c8c5f146bc27dc33bb01f7c95acaa72ba8a7`. Runner sở hữu thao tác thử và bằng chứng cục bộ.

## Chạy thử synthetic

Cần Python 3.10+ với Pillow và FFmpeg có encoder FFV1 trên PATH. Chạy từ gốc repo. Tạo một thư mục output mới ngoài worktree. Trên Linux, thay `$env:TEMP` bằng thư mục scratch.

```powershell
python -B -m unittest discover -s test/harness/windows-buy-loop -v
$proof = Join-Path $env:TEMP ("tft-buy-dry-" + [guid]::NewGuid())
python -B test/harness/windows-buy-loop/run.py --config test/harness/windows-buy-loop/synthetic-buy.json --synthetic --out "$proof"
ffprobe -v error -show_entries stream=time_base:frame=best_effort_timestamp -of json "$proof\game.mkv"
```

Clip synthetic mang nhãn `SYNTHETIC DRY RUN`. Hãy kiểm timeline có `input_skipped` và mốc clip cả trước lẫn sau. Test fake adapter kiểm lời gọi BUY và các đường từ chối riêng.

## Nối với Windows được phép

1. Chạy [preflight #49](README.md) và xác nhận cửa sổ theo [checklist #60](acceptance-checklist.md). Cần thêm pywin32 trên Windows. Người điều khiển mở trước phiên luyện tập/thử nghiệm được phép và để TFT foreground. Xác định PID, HWND, title chính xác và kích thước client pixel vật lý, rồi hiệu chỉnh tâm của ô BUY đã chọn bằng ảnh đúng độ phân giải. Có thể xem ứng viên cục bộ qua `Get-Process -Id $targetPid | Select-Object Id,MainWindowHandle,MainWindowTitle`. Chép tệp cấu hình sau ra temp và điền số thật cho máy đó. Dòng dưới là ví dụ cấu hình, các giá trị phải đến từ phiên chạy.

   ```json
   {"hwnd":123456,"pid":1234,"title":"TFT  ","clientSize":[1920,1080],"slotCenter":[820,1010],"slot":2,"stateRevision":3,"unitId":"Set19_Example","capture":"window"}
   ```

   `slot` là 1–5 như #62, `slotCenter` là pixel ngang/dọc tính từ góc trên trái vùng client. Giữ nguyên vị trí/kích thước trong ca. Capture `window` dùng cách PrintWindow vùng client của #49 với HWND ghim. Nếu preflight xác nhận PrintWindow đen, chọn `screen` riêng cho ca thử khi TFT foreground và vùng client hoàn toàn không bị che.
2. Producer live được duyệt trên **cùng máy** phải append JSONL UTF-8 vào file mới ban đầu trống. Giữ một writer và một runner cho mỗi file, dùng chung đồng hồ epoch của máy. Khi runner báo `ARMED` sau pre-roll khoảng 0,4 giây, producer mới phát dữ liệu của ca. Runner lấy `hud.observation` từ screen, `captureStartedAtMs/capturedAtMs`, trạng thái self/planning/eligible, `capturedShopVersion`, ô/giá/vàng và frame/PTS để đối chiếu `suggestion`. Thẻ dùng `emittedAtMs`, `emittedAtMediaMs`, `validUntilMediaMs`, `stateRevision`, `shopVersion` và ô BUY như #62. `invalidate` dùng `suggestionFrame`, `emittedAtMs` và revision nếu có. #62 cung cấp shape replay cho đối chiếu. Cần producer screen Set 19 phù hợp với contract này để chạy đầu-cuối.
3. Chạy dry-run trước. Dùng JSONL đầu vào mới cho mỗi lần và giữ cửa sổ đúng foreground trong khoảng chờ `--arm-delay`. Nếu có renderer #62 trên cùng luồng đã tee cục bộ, truyền `--renderer-timings` tới file do renderer sinh để ghép bằng chứng viết đúng thẻ.

   ```powershell
   python -B test/harness/windows-buy-loop/run.py --config "$config" --events "$events" --out "$proof" --arm-delay 5
   # Chỉ trên ca luyện tập/thử nghiệm đã được xác nhận với file và thư mục mới.
   python -B test/harness/windows-buy-loop/run.py --config "$config" --events "$newEvents" --out "$newProof" --arm-delay 5 --execute --practice-confirmed
   ```

Runner theo dõi mất focus, giữ HWND/PID/title và hình học nguyên ca, kiểm điểm click thuộc cửa sổ, đọc lại stream và hạn hiệu lực tại ranh giới Win32. Một lệnh SendInput gồm định vị và đúng một cặp down/up. Duplicate, mismatch, thẻ stale, capture đen hoặc lỗi input dừng ca. Win32 có khe lập lịch giữa lần kiểm cuối và lúc OS giao input. Trường hợp input chỉ được nhận một phần có outcome riêng và cần người điều khiển kiểm tra trạng thái nút chuột. Runner chỉ thực thi BUY. Roll/XP cần ca và điều kiện kiểm riêng.

## Bằng chứng và cách đọc kết quả

- `game.mkv` chứa clip chỉ vùng game, FFV1 không audio, time base 1/1000. `timeline.jsonl` ghép `clipPtsMs` với monotonic ns của từng frame. Capture thường chạy 10 Hz, giữ khoảng 0,6 giây sau khi kết thúc bình thường. Khi mất focus hoặc vùng chụp đổi, clip dừng ở frame an toàn cuối. Nếu encode lỗi, runner giữ các frame cục bộ.
- `card.json` giữ phần metadata đã chọn. #62 dùng identity frame/revision/shop version nên runner ghi `suggestionId` dẫn xuất theo đúng ba trường đó trong phạm vi một ca. Timeline ghi SHA runner, phiên bản, mốc nhận thẻ, thử input, gửi input, feedback, invalidate và outcome. `renderer_written` chỉ có khi timing khớp. Ghi SHA producer riêng trong bằng chứng nghiệm thu của [#60](acceptance-evidence.template.json).
- `input_sent` là OS nhận trọn batch. `input_feedback_and_invalidate_observed` nghĩa là runner quan sát thấy ô đổi, vàng phù hợp với giá và có invalidate khớp thẻ sau input. Đây là bằng chứng quan sát cho người review. Verdict của #47 theo hợp đồng riêng. Timeout hoặc thiếu bằng chứng có outcome riêng.
- Giữ clip, file sự kiện, config thật, PID/title và timeline ở thư mục cục bộ ngoài repo. Trước khi chia sẻ, rà lại vùng hình và chỉ trích metadata cần thiết. Linux chỉ chạy synthetic/dry-run và fake adapter. Nghiệm thu thật còn cần máy Windows, client đúng phiên và producer live đã duyệt.
