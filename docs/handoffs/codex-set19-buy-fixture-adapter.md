# Adapter BUY Set 19 cho fixture

Base #63 `f3c7fb19783470fce1da394e0766e21a42289904`. Điểm nối tái dùng output của `replayHud()` và observation từ #56 `e234c265b60c82058dfcbdc4312980a90089f864`. Đối chiếu cổng nhận thẻ của #70 `a7b837929efe0b355fca56e0e4e11273e7ea8c25`. Live `NOT_RUN`.

Adapter đọc file JSONL fixture, nhận các bản ghi HUD/decider chuẩn hóa, kiểm một checkpoint trước input và ghi verdict tổng hợp. Kết quả `ready_in_fixture` có nghĩa dữ liệu fixture qua kiểm tra nội bộ. Runner #70 vẫn là cổng có thẩm quyền cho nguồn screen và việc gửi input.

## Contract

| Phần | Trường và quy tắc |
| --- | --- |
| Header và thứ tự | Dòng đầu `fixtureSession`, `schemaVersion: "tft.buy.fixture.v1"`, `source: "synthetic"`, `clock: "fixture_ms"`, `startedAtMs`, `target: {unitId,slot,stateRevision}`. Các event mang `fixtureAtMs` nguyên, tăng hoặc bằng nhau. Thứ tự dòng phân xử mốc bằng nhau. |
| Frame, PTS và nguồn | `hud.observation` dùng `tft.runtime.observation.v1`, `source: "replay"`, `at: {frame,pts,timeBase,mediaTimeMs}`. Giữ nguyên frame và PTS khi gắn suggestion. Context mang `at` riêng. Header và verdict ghi synthetic. Event được giữ mang `fixture: "synthetic"`. |
| Clock capture | Fixture gắn `fixtureCapture: {startedAtMs,capturedAtMs}` ngoài observation. Các mốc nằm cùng clock với `fixtureAtMs` và theo thứ tự bắt đầu capture → kết thúc capture → nhận HUD. Hai mốc capture của nguồn screen nằm ngoài contract fixture. `source: "screen"` bị từ chối. |
| BUY và context | Giữ `snapshotId` nếu có, `shopVersion` và `stateRevision`. Suggestion khớp target, revision, frame/PTS và `hud.capturedShopVersion`. Cần `eligible: true`, `phase: "planning"`, `view: "self"`, đủ vàng đã quan sát và đúng ô/tướng/giá đã quan sát. |
| TTL | `emittedAtMs` dùng cùng clock fixture và nằm giữa lúc bắt đầu session và thời điểm nhận suggestion. Hạn là giá trị nhỏ hơn của `emittedAtMs + validUntilMediaMs - emittedAtMediaMs` và `fixtureCapture.startedAtMs + 250`. Phần media còn lại phải dương và tối đa 250 ms. Đến đúng hạn là stale. |
| Thu hồi và thay đổi trước checkpoint | `invalidate.suggestionFrame` nhận diện thẻ. Nếu có `stateRevision` thì phải khớp. Sai identity trả `invalidate_identity_mismatch`. Invalidate đúng identity thu hồi thẻ với verdict `invalidated_before_input`, kể cả khi thiếu `reason`. Event xuất giữ reason hợp lệ từ 1–60 ký tự `a–z` hoặc `_`, và ghi `unspecified` khi reason thiếu hoặc sai định dạng. Sau khi nhận thẻ, HUD đổi, context event, shop event, abstain, refresh hay suggestion mới đều chặn checkpoint tương ứng với đường trước input của #70. Các dòng tiến độ, giữ hoặc loại OCR và tín hiệu phụ được dùng để giữ thứ tự clock, còn quyền thu hồi đi qua các dòng invalidate/control. |
| Checkpoint và verdict | Dòng cuối duy nhất `fixtureCheck`. Output cuối là `fixtureVerdict` với `ready_in_fixture` hoặc `blocked` và mã lý do. Cả hai là kết quả chấm hợp lệ qua CLI exit 0. Cú pháp sai, clock đi lùi, provenance screen hoặc event dispatch khiến CLI thoát lỗi. |

Fixture mẫu dùng observation do `runtimeObservation()` tạo. Khi nối output fixture của `replayHud()`, recorder fixture giữ nguyên từng event và bổ sung clock nhận `fixtureAtMs` cùng sidecar `fixtureCapture` cho HUD. Hợp đồng này chỉ cần phần JSONL đã chuẩn hóa.

## Chạy

```sh
node scripts/adapt-set19-buy-fixture.js --fixture src/data/fixtures/set19-buy-adapter/valid.jsonl
node --test src/replay/buyFixtureAdapter.test.js
npm test
```

Fixture mẫu cho `ready_in_fixture`, deadline 350 ms và snapshot `hud-7`. Đối chiếu cục bộ tại #70 bằng `BuyCase.read` với execute tắt và clock fixture, output bị chặn `matching_screen_hud_required` trước khi có attempt.

## Phụ thuộc còn lại

Nguồn capture Set 19 và detector context cho cùng ảnh chưa có trên #63. Để nối cổng live, PO cần chọn nguồn cung cấp capture bắt đầu/kết thúc thật, frame/PTS nhất quán theo cùng stream và thẩm định self/planning theo detector. Cần chốt với #44 cách giữ đúng nghĩa khi context heartbeat hoặc HUD frame mới đến trước lần kiểm cuối, vì #70 hiện dừng khi thẻ có dấu hiệu thay đổi. Prototype chưa xác minh đồng hồ cùng host, cửa sổ foreground, preroll hay xác nhận input của runner.
