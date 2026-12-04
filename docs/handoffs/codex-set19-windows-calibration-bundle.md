# Manifest thu bằng chứng hiệu chỉnh TFT Set 19 trên Windows

**Live `NOT_RUN`.** Preflight #49 ghim `caad146f5bb5832d74bd496d97a8ff3df54629ad`. Detector #73 ghim `dcbf93bd8d2d30e82a1377a3c85920b4ded6f7ff`. Validator offline dùng lại hàm khởi tạo `ReplayContext` để kiểm aspect, crop, signature và ngưỡng của profile ứng viên khi bundle có profile.

## Mẫu chạy được

Từ gốc repo, dùng Python đã có Pillow. Đặt `bundle` thành thư mục mới bên ngoài repo. Fixture sinh PNG từ pattern synthetic có sẵn của #73 và điền hash theo các file vừa sinh.

```sh
bundle="$(mktemp -d)/tft-calibration"
python3 -B scripts/test_set19_calibration_bundle.py --write-fixture "$bundle"
python3 -B scripts/check_set19_calibration_bundle.py "$bundle/manifest.json"
PYTHONPATH=scripts python3 -B -m unittest -v test_set19_calibration_bundle test_set19_replay_context test_set19_hud
```

Tương đương trong PowerShell nếu Python và Pillow đã có sẵn:

```powershell
$bundle = Join-Path ([IO.Path]::GetTempPath()) ('tft-calibration-' + [guid]::NewGuid())
python -B scripts/test_set19_calibration_bundle.py --write-fixture $bundle
python -B scripts/check_set19_calibration_bundle.py (Join-Path $bundle 'manifest.json')
python -B -m unittest discover -s scripts -p test_set19_calibration_bundle.py
```

Kiểm cục bộ trên Linux với Python 3.12.14 và Pillow 13.0.0 đạt 32 test. CLI trả mã `0` cho 12 frame đủ nhãn với 0 SHA file trùng giữa hai tập. CLI trả mã `1` cho ảnh dùng lại cùng path, ảnh `calibration-2.png` sao chép thành `renamed-scout.png` ở `samples[8]`, ảnh encode lại có SHA file khác nhưng pixel giống hệt, từng nhóm âm bị thiếu, tập chỉ có một frame `self_planning`, identity trùng, PNG sai kích thước dù hash khớp và `source=screen`.

Một `manifest.json` gồm các trường sau. Mẫu đầy đủ do `--write-fixture` sinh, gồm hai session, mỗi session có hai ảnh self/planning và bốn ảnh âm.

| Phần | Trường |
| --- | --- |
| Bundle | `schemaVersion: "tft.set19.calibration-bundle.v1"`, `source: "synthetic"`, `live: "NOT_RUN"`, `profile` tùy chọn |
| Layout | `patch`, `uiScalePercent`, `dpiScalePercent`, `clientOriginPx: [x,y]`, `clientSizePx: [width,height]`, `backend: "window" \| "screen"` |
| Mỗi stream | `streamId`, `sessionId`, `split: "calibration" \| "evaluation"`, `timeBase: [numerator,denominator]`, `clock: "monotonic_ns"` |
| Mỗi frame | `streamId`, `frame`, `pts`, `captureStartedNs`, `capturedNs`, `label`, `image` và `sha256` |

Ví dụ layout synthetic dùng patch `19.1`, UI/DPI 100%, vùng client `24×16`, origin `[0,0]`, backend `window`. Stream dùng time base `[1,1000]`. Mỗi bundle mô tả một layout. PNG phải khớp kích thước client và SHA-256. Số frame, PTS và các mốc capture ns monotonic phải tiến trong từng stream. Mỗi split cần đủ `scout`, `combat`, `transition`, `occlusion` cùng ít nhất một cặp `self_planning` liên tiếp trong danh sách mẫu của cùng stream, với hai identity và hai file riêng. Profile ứng viên, nếu kèm theo, phải có các nhóm âm `scouting`, `combat`, `transition`, `occluded`.

Trong một manifest, hai split phải tách session, đường dẫn đã resolve, SHA-256 của file và SHA-256 của pixel đã giải mã sang RGBA 8-bit. Cặp frame trong cùng một split có thể có pixel giống nhau. So khớp pixel là so khớp chính xác ở cùng kích thước. Ảnh gần giống, ảnh chỉnh sửa và ảnh nằm ở bundle khác cần rà soát riêng. `bundle_valid` chỉ xác nhận hợp đồng dữ liệu synthetic. `source` và nhãn là khai báo của manifest, vì vậy provenance, tính độc lập của phiên thu, độ chính xác của nhãn và việc duyệt profile vẫn cần bằng chứng riêng.

## Thu Windows và đánh giá sau này

- Chốt từng cấu hình patch, UI scale, DPI, geometry vật lý và backend trên máy được phép. Dùng [preflight #49](https://github.com/defu2005/TFT/blob/caad146f5bb5832d74bd496d97a8ff3df54629ad/docs/windows-live/README.md) để xác nhận cửa sổ và HUD. Dùng cùng ảnh nguồn và envelope cho OCR và detector, giữ hai mốc monotonic thật, time base, identity từng capture và SHA producer. Giữ ảnh và hồ sơ phiên cục bộ.
- Chia theo **session trước khi chọn anchor hoặc chỉnh ngưỡng**. Dùng session hiệu chỉnh cho ROI, signature, `max_error` và `min_correlation`. Khóa profile theo SHA trước khi đánh giá một session khác. Giữ ảnh kề nhau và cả chuỗi chuyển cảnh trong cùng split. Rà soát nguồn thu và các ảnh gần giống giữa hai tập.
- Với mỗi layout dự định hỗ trợ, cần một lượt Windows hiệu chỉnh và một lượt Windows độc lập để đánh giá. Mỗi lượt thu chuỗi self/planning có ít nhất hai capture riêng, scout khi HUD còn hiện, combat trên sân nhà, chuyển cảnh vào/ra planning, và che khuất kể cả khi dấu hiệu dương còn thấy. Ghi riêng blackout, mất focus, đổi geometry hoặc backend và hai frame sạch sau khi mở lại.
- Trong lượt đánh giá, chấm nhãn độc lập theo frame và báo số mẫu cùng false eligible, số frame tới lúc đóng, và số frame sạch tới lúc mở lại. Chặn nghiệm thu nếu có false eligible trên ca âm hoặc có xác nhận sớm sau gián đoạn. Chuyển báo cáo và profile SHA cho #47 review trước khi nối nguồn Windows. Trạng thái của lượt này vẫn `NOT_RUN`.
