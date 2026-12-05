# Bàn thử người chơi synthetic

**Live `NOT_RUN`.** Mở **TFT Coach.pyw** bằng File Explorer. Chọn **Mô phỏng thao tác người chơi** → **Bắt đầu**. Kịch bản `tabletop-standard-fixture-1` dùng tám ghế, lưới 3×3, dãy dự bị và hình tự vẽ. Mốc đối chiếu là Set `19.1`, mode `standard-8-seat-fixture`. Giá, bàn, tên quân, vật phẩm, nhịp lượt và bảng điểm là luật fixture cục bộ. Chế độ **Mô phỏng** cũ vẫn chạy proof BUY #70/#64.

## Các mốc đã chạy qua giao diện

| Mốc / thao tác | Đầu vào và điều kiện | Thay đổi quan sát | Khi từ chối |
| --- | --- | --- | --- |
| Kinh tế / khóa và mở shop | Nút khóa trong planning, trên bàn mình | Cờ khóa giữ offer qua lần làm mới tự động giữa vòng. Roll trả phí vẫn đổi offer | Đang scout, sai bàn, sai pha |
| Kinh tế / mua, bán, roll, XP | Mua ô có offer và bench trống; bán ô có quân; đủ vàng để roll hoặc mua XP | Quân/vàng, tập offer, cấp và XP đổi theo fixture. Giá mua/roll là 2, XP là 4, bán trả 1 | Ô trống, bench đầy, thiếu vàng, cấp 4 là trần fixture |
| Bàn / kéo, hoán đổi và hủy | Kéo từ ô có quân sang ô board/bench khác. Escape hủy kéo | Ô nguồn/đích đổi hoặc hoán đổi; hủy giữ vị trí. Bàn cho tối đa số quân bằng cấp | Sai ô, sai bàn, đang scout, quá sức chứa, stale hoặc duplicate |
| Kho / gắn, tháo, dùng và loot | Chọn quân để gắn/tháo Lens; dùng Tonic từ kho; nhặt loot đã xuất hiện | Lens đổi giữa kho và quân; Tonic cho 2 vàng; loot chuyển thành Tonic | Ô trống, quân đã gắn, chưa có Lens/Tonic/loot, sai pha |
| Lựa chọn / augment và armory | Lần lượt mở ở vòng 2, chọn offer hiện hành; có một lượt đổi augment | Đổi tập offer một lần, chọn tạo thưởng và chuyển sang lựa chọn tiếp theo | Hết lượt đổi, sai loại offer, chọn ngoài lượt |
| Lựa chọn / carousel và sự kiện mẫu | Vòng 3, chọn một quân carousel khi còn bench; chọn giao dịch mẫu hoặc bỏ qua | Quân vào bench, giao dịch đổi 1 vàng lấy Lens | Bench đầy, thiếu vàng, sai lượt |
| Lựa chọn / phần thưởng | Vòng 4 chọn vàng hoặc Tonic | Kho/vàng đổi và quay lại planning | Thưởng đã chọn hoặc sai lượt |
| Quan sát / scout và quay về | Chọn một trong bảy ghế còn trong trận, hoặc ghế 01 để về | Đổi snapshot ghế đang xem; các board giữ nguyên | Ghế sai, đã bị loại, chọn lại ghế hiện tại |
| Quan sát / đọc ô, camera, ping, bảng điểm | Chọn ô đang xem để đọc hoặc ping; camera tổng quan/chi tiết; mở bảng điểm từ bàn mình | Chi tiết ô, chữ chi tiết và dấu ping xuất hiện. Bảng điểm hiện HP fixture và thứ tự ghế | Sai board/ô, ô trống khi đọc, yêu cầu bảng điểm lúc scout |
| Nhịp trận / chờ, loại ghế và kết thúc | **Chờ / chuyển pha** đi qua planning và pha kết quả mô phỏng; giải quyết các lượt chọn trước khi tiếp tục | Fixture trừ HP, loại ghế 0 HP, cấp loot/vàng giữa vòng; cuối vòng 5 hiện bảng kết quả. **Kết thúc trận** xác nhận kết quả | Còn lựa chọn, đang scout, hoặc kết thúc khi chưa có kết quả. **Dừng** vẫn lưu một ca kết thúc do người vận hành |

**Sau các mốc này:** kịch bản đã đi qua nhiều vòng bằng UI. Ma trận nguồn Riot Set 19.1 do #47 chuẩn bị vẫn cần cho các quyết định đối chiếu từng mode/patch. Các phần còn thiếu gồm pool, odds, lãi, sao, sức chứa theo hiệu ứng, mọi loại vật phẩm và luật ghép đồ, catalog và eligibility augment/armory/carousel, các cơ chế theo patch, đồng hồ tự chạy và kết quả giao chiến. Bảy đối thủ dùng snapshot tĩnh; HP và loại ghế là hệ quả định sẵn của fixture. Luật kết quả fixture không dùng để suy ra xếp hạng TFT thật.

## Bằng chứng và kiểm lại từ UI

**Dừng** hoặc **Kết thúc trận** lưu PNG, `timeline.jsonl` và `manifest.json` trong `%LOCALAPPDATA%\TFTCoach\sessions`. Dùng **Mở bằng chứng** để xem. Dùng **Kiểm ảnh bằng chứng…** và chọn thư mục bundle đã lưu để tạo `audit.json`. Audit dùng replay để xác minh quan sát trỏ đúng frame trước và sau dispatch, rồi đối chiếu SHA-256 và pixel PNG với ảnh dựng lại từ trạng thái frame. Tham chiếu sai, ảnh thiếu, hash sai, PNG không đọc được hoặc pixel không khớp chuyển thao tác bị ảnh hưởng sang `unknown` và có mục riêng trong `integrityErrors`. Audit giữ số lần dispatch, ghi verdict ban đầu trong `recordedVerdict` và giữ nguyên timeline cùng manifest. Dùng cùng phiên bản Pillow như khi lưu bundle để so pixel. SHA-256 đối chiếu với manifest của bundle và không cung cấp chữ ký nguồn.

Timeline `tft.player.sim.v1` có `actor`, `target`, intent, dispatch, frame trước/sau và quan sát. `seq` phân xử các event cùng `tUs`. Replay dùng cùng intent/thời điểm và kiểm trạng thái xác định. Frame scout chỉ có board hiện tại và điều khiển quan sát công khai của chính view đó. `tabletop-1` và `tabletop-8-seats` cũ vẫn replay/audit được. Scorer #64 chỉ nhận BUY, roll, XP trong contract thẻ gợi ý; bàn thử dùng replay riêng. Proof BUY cũ giữ nguyên.

Audit chọn cách dựng PNG theo `scenario` đã được replay xác minh. `tabletop-1` dùng tiêu đề cũ và dòng vòng/pha trong ảnh scout. Archive fixture `fixtures/tabletop-audit-history.zip` chứa nguyên byte PNG, JSONL và manifest synthetic do hai bản gốc ghi, gồm 26 frame từ `65aa00d24b86a032a0aad224799e8a3452c6c2d6` và 6 frame từ `3a12d19ea3265b5e9ba98e6bd45389f263047052`. Từ checkout có hai commit này và Pillow 13.0.0, chạy `python -B tools/windows-coach/fixtures/generate_tabletop_history.py` để tái tạo archive bằng mã gốc.

### Đầu trận và economy

Chọn **Mô phỏng thao tác người chơi**, **Bắt đầu**, rồi bấm **Đồng hồ fixture** để đi qua tải và PvE. Shop nhận thao tác khi vào pha chuẩn bị. Mỗi pha chuẩn bị có hai tick, pha combat fixture có một tick. Đồng hồ dừng tại lượt chọn. Timeline ghi `fixture_clock` và `effect` với actor `fixture` cho phần tự động, cùng frame trước và sau. Chỉ thao tác của người chơi có `dispatch`.

| Mã nội bộ | Hành vi fixture và tiêu chí kiểm |
| --- | --- |
| M2-01 | Tám ghế, seed mặc định 19 được ghi trong session và manifest. Thao tác khi đang tải hoặc PvE bị chặn. Hai tick mở vòng 1 với 12 vàng, một loot và shop theo seed. |
| M2-02 | Nhặt loot là thao tác riêng. Vào vòng kế tiếp cộng 3 vàng và một loot. Lựa chọn, loại ghế và vòng combat theo lịch fixture. |
| M2-03 | Lock giữ tên, ID và revision offer qua refresh tự động. Unlock cho phép refresh vòng sau. Roll trả phí tạo revision mới; Buy dùng ID/revision của offer đã hiển thị. |
| M2-04 | Buy, sell, roll và XP kiểm chi phí và thay đổi trạng thái. Từ chối hết hạn, trùng ID, offer cũ, sai bàn, sai pha, thiếu vàng và hết chỗ. Kiểm trạng thái trước/sau cùng replay. |
| M2-05 | Board giới hạn theo cấp, bench có ba ô. Kéo giữa hai ô có quân hoán đổi; đến ô trống phải còn sức chứa. Bản sao 1 sao thứ ba tạo một quân 2 sao theo thứ tự ô cố định. |

Mục tiêu hành vi Set 19.1 dùng theo tóm tắt bàn giao của phiên. Các giá trị tiền, roster, vòng chọn và quy tắc nâng sao là luật của fixture. Trang bàn giao riêng và quy tắc nguồn Riot 19.1 chưa đối chiếu trực tiếp. Lát này kiểm hợp đồng tương tác và audit. PvE, sát thương và kết quả các ghế chạy theo dữ liệu định sẵn. Nâng sao kiểm 1 → 2. Các cấp cao hơn, giao tranh đầy đủ, RNG của client và dữ liệu patch Riot còn ngoài coverage này.

Kiểm thử bằng `python -B -m unittest discover -s tools/windows-coach -v` với display Tk và các checkout ghim như [hướng dẫn](README.md). Base #81 `3a12d19ea3265b5e9ba98e6bd45389f263047052` trên #80 `c3bca9a77530c1cc828e8d84f1ab5d1fc1100ce1`.
