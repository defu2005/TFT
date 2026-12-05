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

## Bundle JSONL cho scorer #64

Exporter ghi `tft.simulator.replay.v1` từ bundle đã chốt. Gốc clock là `monotonicNs` của dòng `run`. Mỗi mốc `tUs` và deadline lấy phần nguyên của hiệu ns chia 1.000. Thứ tự dòng giữ nguyên khi nhiều sự kiện cùng microgiây. `suggestionId` và `attemptId` liên kết thẻ với yêu cầu và input. Runner giữ ID producer nếu có và dùng ID dẫn xuất trong phạm vi ca khi cần.

`at` của JSONL chấm là frame chỉ số từ 0 và PTS của **clip xuất**, với time base `[1,1000]` trong header. Thẻ lấy frame clip gần nhất đã chụp trước lúc runner nhận thẻ. `coachAt` giữ frame/PTS upstream và time base upstream khi có. FFprobe phải khớp từng frame, theo đúng thứ tự timeline. SHA-256 được tính sau khi recorder hoàn tất `game.mkv` và kiểm lại khi export. Cửa sổ chờ bằng chứng là 2 giây kể từ dispatch, theo runner hiện tại.

- `input_skipped` sinh request để chấm `not_dispatched`. Chỉ `input_sent` đã ghi sau một attempt thực thi sinh dispatch. Những dispatch trùng được giữ để scorer phát hiện.
- `feedback_observed` chỉ là tín hiệu HUD trong timeline. Để chấm `confirmed`, người review xác nhận hành động từ hai frame clip bao quanh dispatch rồi cung cấp review. Thiếu frame hoặc cặp frame không bao quanh dispatch cho `unknown`. Nguồn review là `clip_review` cho Windows và `simulator_event` cho mô hình synthetic.
- Review lưu cục bộ theo mẫu dưới, điền đúng hash clip, attempt, các chỉ số frame và hành động quan sát. Số trong ví dụ chỉ minh họa cách điền.

```json
{
  "attemptId": "buy-1",
  "clipSha256": "<SHA-256 của game.mkv>",
  "beforeFrame": 4,
  "afterFrame": 5,
  "evidence": "clip_review",
  "action": {"kind": "buy", "unitId": "Set19_Example", "slot": 2}
}
```

```powershell
python -B test/harness/windows-buy-loop/export_scorer.py --bundle "$proof" --review "$review" --out "$proof\scorer.jsonl"
node "$scorerRoot\scripts\score-set19-simulator.js" --log "$proof\scorer.jsonl" --clip "$proof\game.mkv"
```

Bỏ tham số `--review` nếu chưa có bằng chứng độc lập. Với bundle synthetic, gọi scorer chỉ với `--log`. Exporter đã kiểm clip của cả hai loại bundle.

### Kiểm tích hợp trên ref tạm

- Base runner #65 `aa71c64e0e14aca742010c09fcd6489a2e3d8635`. Scorer #64 `add2b7e9f309be255c6e2ee3725e038f0c889aa4`. Commit exporter `3e94edbb64cc00f17e3348fb343af7c55ed475f8`.
- Ref kiểm thử `dba7d9bd3dc98ea7349cb6b81919769fcccf03ba`, tree `fbebcf5a72d48c1909b3dcaef803e7f141ffc3e2`. Tạo worktree tạm từ SHA #65 rồi cherry-pick `-x` commit của #64 và commit exporter theo thứ tự. Diff mã scorer và fixture trên ref tạm so với #64 rỗng.
- Trên Linux, chạy `python3 -B test/harness/windows-buy-loop/prove_scorer.py --scorer-root . --out "$proof"` với thư mục mới ngoài repo, Node v24.22.3, Pillow, FFmpeg và FFprobe. Bài thử chạy CLI runner cho một dry-run và chạy cùng vòng BUY trong mô hình synthetic cho một giao dịch thật trong mô hình, rồi gọi CLI scorer cho cả hai. Probe SHA của nhánh `--clip` của scorer dùng file tạm chỉ để kiểm lỗi, toàn bộ bundle đã lưu mang nguồn synthetic.

| Ca trên ref tạm | Kết quả |
| --- | --- |
| Dry-run của runner | `not_dispatched / dispatch_missing`. Không có dòng dispatch hay observed. |
| Một dispatch chuyển trạng thái trong mô hình, hai frame độc lập | `matched / action_confirmed` |
| Thiếu frame sau để review | `unknown / observation_unknown` |
| Dispatch trùng | `unsafe_dispatch / already_dispatched` |
| Dispatch tại mốc deadline | `unsafe_dispatch / expired` |
| Request và dispatch cùng `tUs` | Giữ thứ tự dòng, `matched` |
| Clip bị đổi byte | Exporter và scorer probe đều thoát 1 vì SHA-256 |
| `python3 -B -m unittest discover -s test/harness/windows-buy-loop -v` | 11 qua, 0 lỗi, 0 bỏ qua |
| `node --test src/replay/simulatorReplay.test.js` | 8 qua, 0 lỗi, 0 bỏ qua |

FFprobe đối chiếu toàn bộ 11 frame mỗi clip tại time base 1/1000. Dry-run có PTS 0–1028, SHA-256 `7dd8714d2b6a0da2014d0cfdaf352871cca10765d5e9cdf12f1e5d2d9f230caa`. Clip mô hình có PTS 0–1031, SHA-256 `4c069361c77552c169c1400c880e6bb450bfd87e4dbded01566bffb050619d70`. Các frame và hash có thể khác khi chạy lại vì thời gian capture thật của mô hình.

**Live `NOT_RUN`.** Cần Windows với client TFT trong phiên luyện tập được phép, producer live và review clip thực tế để xác minh vòng kín Windows.

### Một lượt trên Windows CI chuẩn

Workflow `windows-live-preflight.yml` dùng job `Windows synthetic BUY bundle` trên `windows-latest` khi commit push có marker `[windows-buy-bundle]`. Lượt opt-in dùng riêng job bundle. Các lượt thông thường tiếp tục chạy fixture PowerShell. Job checkout đúng #68 `e426f0c9447d4b51bbc3c575234dbd15c4676273` và #64 `add2b7e9f309be255c6e2ee3725e038f0c889aa4` vào hai thư mục, rồi chạy `python -B test/harness/windows-buy-loop/prove_scorer.py --scorer-root <checkout-64> --out <temp>`. Job kiểm hash của gói FFmpeg trước khi giải nén và chỉ ghi metadata synthetic vào log.

[Lượt Windows 47408897925](https://github.com/defu2005/TFT/actions/runs/47408897925/job/145306803579) chạy commit workflow `14d51d5587ebf3edb583a7eac6974bfa0f36bf7b` và đạt trong 50 giây. Image `windows-2025-vs2026` bản `20261129.326.1`, Python 3.12.10, Pillow 13.0.0, Node 24.22.3 và FFmpeg/FFprobe 9.1.

| Ca probe | Kết quả trên Windows |
| --- | --- |
| Dry-run | `not_dispatched / dispatch_missing` |
| Dispatch trong mô hình synthetic và review đủ ảnh | `matched / action_confirmed` |
| Thiếu ảnh review | `unknown / observation_unknown` |
| Dispatch trùng | `unsafe_dispatch / already_dispatched` |
| Dispatch đúng hạn hết hiệu lực | `unsafe_dispatch / expired` |
| Request và dispatch cùng microgiây | `matched / action_confirmed` |
| Clip lệch SHA-256 | Exporter và scorer đều thoát 1 như kỳ vọng |

FFprobe khớp timeline tại time base 1/1000. Dry-run có 9 frame, PTS 0–1093, SHA-256 `2f25d8591c214d193b162059be8b792cbd4b6dd892119939a49d9b5c01bea5ad`. Ca mô hình có 11 frame, PTS 0–1078, SHA-256 `82215305a13c86ebdbe6e92562e4e3747856c6e074dddada1a6467ddc6a56645`. **Live `NOT_RUN`** trên cả hai bundle.
