# Audit arena TFT tám ghế so với một trận Set 19

Ngày 09/12/2026. Đường chạy được kiểm là `distill_macro_pilot.py → local_arena_pilot.new_env → TftEnv + EngineResolver`, trên checkout dự án 74fcd3a3 và TFT_GOAT d5358e9402569f745bea81b61c5aed0500c57d66. Phạm vi là một trận TFT tiêu chuẩn tám ghế. Các module đọc VOD, coach và bộ tính xác suất macro riêng chỉ được tính khi arena thực sự gọi chúng.

| Phần của trận | Hiện trạng trên đường chạy | Hệ quả khi đánh giá AI |
|---|---|---|
| Lobby và kết thúc | Tám ghế, RNG theo seed, loại khi hết máu, phân hạng 1–8. Khi chạm giới hạn vòng, xếp ghế còn sống theo HP. | So được hai policy trong cùng môi trường. Cần ghi riêng trận kết thúc do giới hạn. |
| Nội dung và cơ chế set | Runtime nạp synth-fullrecipe với 8 tướng, 2 tộc/hệ, 14 mục vật phẩm, 13 lõi. Set 19 được Riot giới thiệu có 94 tướng và 32 tướng cần mở khóa bằng nhiệm vụ. | Arena chưa tái tạo điều kiện mở khóa theo ghế hay tướng vừa mở xuất hiện trong shop kế tiếp. Không thể chấm pivot trên roster thật. |
| Shop và kinh tế | Có pool chung, shop năm ô, mua/bán, roll, XP, lợi tức và chuỗi. Shop rút theo tier và số bản còn lại. Bản trong ô shop chỉ bị trừ khỏi pool khi mua. Thiếu lệnh khóa shop. | Phải kiểm độc lập odds, bản sao, giá bán, thu nhập, ngoại lệ và thứ tự giao dịch đúng patch. Công thức remaining + 24 nằm ở belief_search riêng. |
| Sân, bench và ghép sao | Có đưa quân lên/xuống, bán và ghép sao. Mua cần chỗ ở bench. Harness thử ghép ba quân cùng tên, quân trên sân đang mang một món hoàn chỉnh. Quân hai sao mới tạo có danh sách đồ rỗng và túi linh kiện giữ nguyên. | Lỗi mất đồ đã tái hiện. Giá trị nâng sao carry bị chấm sai. |
| Trang bị | EQUIP tự ghép hai linh kiện đầu rồi chọn quân đắt nhất còn chỗ. Bộ đồ tổng hợp dùng hiệu ứng AD chung. | Không chọn được công thức, người cầm đồ, hay thử chuyển đồ cho carry bằng lệnh tương ứng. |
| Scout và xếp cờ | Quan sát công khai có board, bench và shop của bản thân. Danh sách 43 mã hành động không có scout, đổi ô hex tùy chọn hay di chuyển linh thú. Engine tự sắp vị trí theo vai trò. | Không dựng được chuỗi scout → đổi góc carry để né đối thủ. |
| PvE, loot và vòng chọn chung | Vòng PvE bỏ qua resolver. Đầu vòng có thể cấp thẳng linh kiện. Vòng x-4 có logic Realm of the Gods từ Set 17. Không có orb nằm trên bàn, thao tác nhặt hoặc thứ tự nhặt rồi mới tiêu vàng. | Không đánh giá được mất loot khi đánh quái yếu hay tình huống nhặt vàng rồi roll. |
| Lõi và hiệu ứng đặc biệt | Có offer, pick và reroll. Bảng tier và lịch cơ chế dùng dữ liệu set cũ; bộ đang chạy chỉ chứa 13 lõi. | Cần xác minh offer, tác động tức thời, điều kiện kích hoạt và tương tác với kinh tế/combat theo patch. |
| PvP, ghép cặp và sát thương | Combat theo tick, có ghost nếu lẻ người. Đối thủ được xáo ngẫu nhiên mỗi vòng. Sát thương dùng bảng stage Set 17 và số quân sống. | Chưa có đối chứng đủ để xác nhận phân phối đối thủ, người thắng hoặc lượng HP mất ở Set 19. |
| Thời gian và ranh giới pilot | Arena nhận một micro-action/ghế/step, kết thúc planning khi tất cả pass hoặc sau 50 step. Student chỉ được chọn một nước kinh tế mỗi vòng; hold ánh xạ thành pass. | Chưa đo được roll-down dưới deadline thật hoặc vừa giữ tiền vừa scout/đổi vị trí. |

## Kiểm chứng đã chạy

- Khởi tạo môi trường với seed 8100 và đếm trực tiếp nội dung nạp. Thay resolver bằng đối tượng phát lỗi nếu bị gọi ở vòng PvE mở màn. Vòng kết thúc hàm bình thường, xác nhận không đánh quái ở bước này.
- Cùng seed, tạo một quân mang it_cmp_a_cmp_b trên sân và hai bản một sao trên bench rồi gọi combine. Trước ghép có một món; sau ghép quân hai sao không mang đồ và túi linh kiện không đổi.
- Chạy public_policy_pilot.pilot(): bốn lobby hoàn tất và lần chạy lại seed đầu khớp bản tóm tắt. Bộ test tft-sim: 90 pass, 1 skip, 28 subtest pass.
- Mức độ bao phủ được kiểm theo mã và các phép thử trên. Chưa replay một trận Set 19 đã xác minh patch từ đầu đến cuối. Tỉ lệ cơ chế giống game thật chưa được đo.

## Thứ tự nghiệm thu đề xuất

1. Kiểm bảo toàn đồ và quân qua mua, ghép sao, bán; chốt patch và thử unlock → shop → mua → cập nhật pool/vàng trên replay độc lập.
2. Thêm các quyết định có thể đảo nước đi: nhặt loot và thời điểm nhận vàng, khóa shop, chọn người cầm đồ, scout và xếp ô. Kiểm lại trạng thái ngay sau từng thao tác.
3. Kiểm PvE, vòng đặc biệt, augment và combat trên bàn cùng patch. Đo người thắng, phân phối HP mất, ghép cặp và loại người. Sau đó mới dùng hạng arena để chọn policy cho Set 19.

Nguồn: [pilot](../../tft-sim/scripts/distill_macro_pilot.py), [môi trường](../../tft-sim/scripts/local_arena_pilot.py), [quan sát và hành động](../../tft-sim/src/tft_sim/public_policy.py), [nội dung tổng hợp](../../tft-sim/src/tft_sim/content.py), [đối chiếu luật](m1-set19-rule-reconciliation.md), [bằng chứng VOD](set19-m0-fidelity.md), [Riot giới thiệu Set 19](https://teamfighttactics.leagueoflegends.com/en-gb/news/media/tft-set-19-prismatic-tour-overview/). Trong checkout TFT_GOAT đã ghim, các file cần đối chiếu là src/tft_goat/env/{actions,rounds,shop,tft_env}.py.
