# Kiến trúc đích: TFT Coach data-first (đề xuất 2026-11-30)

## North star

Hiểu trạng thái trận TFT quan sát được, tái hiện diễn biến, đánh giá các lựa chọn và dự đoán hệ quả bằng mô hình được kiểm chứng trên trận thật; thích ứng set/patch. Phân tích offline là cổng đầu tiên. Bất kỳ tính năng in-match nào chỉ mở sau khi nguồn và chức năng được phép, có validation thực tế và đáp ứng quy định áp dụng. Không tự động thao tác game, không truy cập dữ liệu riêng bị bảo vệ.

## Vì sao đổi kiến trúc

- `src/ingest/ramSource.js` nhận JSON state, còn RAM Lab tại 0286a5b ghi archive fixture hoặc thống kê metadata; hai phần chưa tạo thành nguồn game state.
- OCR có kết quả hồi quy nhưng không chứng minh đủ trường toàn trận. Báo cáo 26/11 ghi 1.026 ván/12.488 fight và không slot VOD nào đạt cổng. Hai loại dữ liệu khác nhau: log kinh tế và fight-v1.
- Simulator và clone V5 có kiểm tra nội bộ, không có bằng chứng đủ trên trận thật. PRIMARY thiếu hiệu ứng riêng của 617/731 item trong báo cáo; patch CDragon còn chưa xác minh.
- `replay-real-match.js` giả lập vàng và shop từ snapshot; không được coi là ground truth. Legacy adapter có fallback, không đưa dữ liệu giả định vào corpus chuẩn.

## Một hệ thống, nhiều adapter

```
Nguồn được phép: screen/video | official API | client log | authorized export
   -> adapter riêng theo môi trường, không phụ thuộc engine
   -> evidence store + source ledger (ngoài Git)
   -> observation v1 / hợp đồng mở rộng có version
   -> validation + quality audit + clock alignment (chưa có fusion)
   -> Timeline snapshot kinh tế V1 offline (đã có reducer theo đồng hồ)
      -> offline replay / dataset / fight-v1
      -> cổng replay Decision Engine offline theo patch và ngữ cảnh có bằng chứng
      -> combat predictor và policy (cùng game content version)
      -> evaluator với nhãn độc lập
      -> product; live chỉ khi được phép và đã đạt cổng
```

Luồng phụ `tools/mobile-capture/ram-workbench`: nghiên cứu thiết bị, fixture, metadata, archive; không được tuyên bố là nguồn game state. Giữ nguyên trên nhánh RAM cho đến khi đủ điều kiện merge; chỉ nhận export được cấp phép với schema và provenance. Không xây UI thứ hai. Không coi root, số mapping hay số byte là tiêu chí thành công.

## Trách nhiệm và hướng phụ thuộc

| Vùng hiện có | Trách nhiệm đích | Không làm |
|---|---|---|
| scripts/hud* và mobile-capture | Thu bằng chứng, source/time/profile/version, báo thiếu | Quyết định gameplay, tự điền |
| src/ingest | Hợp đồng, kiểm schema, chuẩn hóa, audit, timeline; dùng lại nguồn hiện có | Chỉnh luật game; giả định giá trị thiếu |
| src/data | Chủ roster, patch bundle (ID, cost, traits, XP, pool, odds) có nguồn/hash và trạng thái xác minh | Trộn patch theo tên file |
| src/engine, src/core | Thuần tính toán, input đã kiểm tra, trả caveat/abstain | Đọc thiết bị/ảnh trực tiếp |
| tft-sim | Combat model, policy learning, đánh giá thực nghiệm | Tự tuyên bố đạt từ synthetic |
| src/mcp và CLI | Giao diện phân tích, giải thích, trạng thái dữ liệu | Gọi capture trên tick hoặc tự thao tác |
| docs/agents | Một chủ mỗi dataset, claim, hợp đồng, audit, gate | Merge mù toàn nhánh |

Không thêm dependency mới trong phase nền. Các adapter cũ chạy như trước; việc thay mặc định/retire legacy chỉ làm sau nghiệm thu. Tách capture rate khỏi engine tick; đo thời gian capture, decode, publish, consumer lag riêng. Phân tách acquisition từ model để thu một lần, replay lại không cần thiết bị.

## Dữ liệu đích

A: kinh tế (gold/HP/level/XP/shop price/stage/round/phase/streak). B: board và bench, ID/sao/item/augment, vị trí quan sát được. C: đối thủ đã quan sát, kết quả round và hành động có bằng chứng. D: dữ liệu combat có nguồn cho phép, tối đa phạm vi quan sát. Không giả định dữ liệu máy chủ hoặc thông tin không công khai có thể thu.

Bản ghi có mã trận giả danh, set/patch, trục thời gian, sequence, phiên bản producer, tham chiếu bằng chứng và trạng thái trường. Một record V1 có một stream. Reducer offline giữ provenance cho từng trường, đánh dấu dữ liệu hết hạn và phát hiện các nguồn không khớp trên trục match đã được căn chỉnh. Việc căn chỉnh clock, sinh event/delta và tái dựng board/combat vẫn mở. [Timeline replay](handoffs/codex-observation-timeline.md)

## Storage / privacy

Raw ảnh/export hợp pháp lưu local, giới hạn dung lượng/thời gian giữ, không đưa vào Git. Index evidence có hash, source/terms, version, timestamp, đường dẫn tương đối local và quy tắc xóa. Chỉ fixture tổng hợp nhỏ và báo cáo tổng hợp được commit. Kiểm tra nguồn và quyền sử dụng trước khi thu; giảm dữ liệu cá nhân và bí mật. Không thu dump tùy ý hoặc thông tin ẩn. Có thể ghi lại trận sau đó phân tích offline.

## Migration và quyết định chưa chốt

Bước 0 này đặt contract `docs/agents/contracts/game-observation-v1.md`, validator/audit `src/ingest/observations.js`, audit CLI và replay opt-in trong `sources.js`. Không đổi hot path, không đổi log schema, không kích hoạt nguồn live mới. Không giả định V1 đủ để chấm combat hoặc huấn luyện. Tiếp theo: chuyển một producer hợp lệ trên mẫu thật, build fixture/reference labels và test parity, sau đó mới timeline; xử lý adapter legacy stale/defaults khi có claim. Không merge các nhánh lớn chứa dữ liệu thô; lấy thay đổi code và manifest đã duyệt theo PR nhỏ. Gate và thứ tự xem `roadmap-data-first.md`.

Nguồn nội bộ đã đọc: master 013450a; roadmap cập nhật ba387bf; sản phẩm/STATUS và model plan b89b2af; dữ liệu HUD 1b4c468; RAM 0286a5b; Set18 sources bcf9ebe. Chi tiết vẫn ở từng workstream. Các đề xuất mới không thay thế quyết định người dùng chưa duyệt.
