# Roadmap TFT AI · 08/12/2026

## Cập nhật kiến trúc và đường nghiệm thu ngày 10/12/2026

- **M1 Live Normal.** Giữ checkpoint HUD làm đối chứng. Xác minh mua XP theo nhóm, nhặt orb và vàng rời, phát triển bàn và phục hồi trong cùng tiến trình. Audit xhigh sau trận dựa trên log và biên nhận. Goal kiểm thử đang tạm dừng. Xem ca mới nhất và phương án tiếp quản trong [handoff](../../handoffs/orchestrator-latest.md).
- **Luồng chạy song song.** So student HUD-only với HUD + ảnh và HUD + ảnh có lịch sử trên cùng tập giữ riêng. Song song, sửa độ sát simulator tám ghế theo patch, so policy luật với student rồi mở self-play với tập đối thủ đa dạng. Đo khả năng chơi flex qua phân bố hạng và độ trễ Live. [Kiến trúc đích](../../tft-ai-architecture-proposal.md) · [Kế hoạch vision](2026-12-09-vision-training.md).
- **Báo cáo theo mốc.** Ghi revision, cấu hình, dữ liệu, bằng chứng, kết quả và phần chưa xác minh. Dùng Gateway cho nhãn và audit. Orchestrator quyết định thay đổi kiến trúc khi có số đo đối chứng.

Đích đến là một AI tự chơi trọn trận TFT, đủ sức vượt người chơi mạnh nhất, sau đó dùng cùng policy cho coach realtime. Trong TFT có yếu tố ngẫu nhiên. Đánh giá sức chơi bằng thứ hạng qua nhiều trận, gồm khả năng cứu hạng trong thế xấu và chuyển lợi thế thành top 1 trong thế đẹp.

## Lịch điều phối được duyệt ngày 09/12/2026

Bảng này thay lịch khởi động tuần tự bên dưới. Các gói 1A–5B vẫn giữ điều kiện nghiệm thu. Ngày tính từ khi khởi động đợt mới, các khoảng chồng nhau. Thời lượng là ước tính khi đủ seat. Dựng thử sớm không tự mở quyền tăng compute.

| Cửa sổ | Chủ trì và đầu ra song song | Điều kiện chuyển bước |
|---|---|---|
| Ngày 1–7 | B1 lập ma trận luật theo hotfix. B2 tách API quan sát. B4 khóa quy tắc split 2A, tập đối thủ và quyền truy cập. P1 thử rò rỉ. P2 đo 1/2/4 worker. | Định danh trận và hotfix chưa rõ ở vùng cách ly. Có checksum và người giữ tập kín. Không dùng trận đã xem để đánh giá kín. |
| Ngày 5–10 | B3 dựng chuỗi hành động, nhặt thưởng, bán quân và chi phí từng bước. Gateway chạy Teacher và Critic độc lập. | Hai người đọc đối chiếu, ghi chỗ bất đồng và tách hậu kiểm khỏi prompt. Ca chưa rõ không vào loss hành động. |
| Tuần 1–2 | B5 dựng student snapshot và GRU nhỏ, đóng băng bot luật và random hợp lệ. B2 thử phân tầng chiến lược, chiến thuật, thực thi. | Smoke test trên dữ liệu tổng hợp. Chỉ học từ nhãn đã xác minh cho kết quả chính thức. |
| Tuần 2–4 | B1/B2 kiểm kinh tế, shop, unlock, pool, sát thương, board và combat theo từng phạm vi. P1 kiểm chuỗi đổi quyết định. | M1 cần cả lobby hoàn chỉnh và môi trường đáng tin trong phạm vi công bố. Lưu trước, thao tác, sau, phiên bản và nguồn đối chứng. Loại phần chưa xác minh. |
| Tuần 4–6 | B2/B5 so snapshot, memory, memory + belief. B3/B1 dựng nhánh phản thực. P2 đo chi phí và độ trễ. | So policy trực tiếp với search cùng trọng số, seed và deadline. Giữ phương án hợp lệ dự phòng. Không dùng nhánh chưa đạt fidelity để dạy student. |
| Tuần 6–8 | B4/B5 dựng league nhỏ thử nghiệm, checkpoint đóng băng, đối thủ tempo, ép bài và khai thác điểm yếu. P1 tìm lỗi simulator. | Chỉ thử kỹ thuật trên tập phát triển. Gửi trạng thái bất thường lại B1. Chưa tăng compute M3. |
| Tuần 8–12 | B4/P1 đánh giá độc lập. P2 tái lập và báo chi phí. Orchestrator ký biên bản M2. | Khóa checkpoint, cỡ mẫu, mức cải thiện có ý nghĩa thực tế và dung sai rủi ro trước khi mở tập kín. Chỉ scale M3 khi đạt M2. |

**Quy tắc thống kê.** Pilot riêng để ước lượng phương sai và tính cỡ mẫu theo MDE. Phân biệt MDE dùng thiết kế thử nghiệm với mức lợi ích tối thiểu để đầu tư. Ghép seed, đảo ghế, bootstrap cả cụm seed khi cùng seed có nhiều lượt xoay. Đạt khi cận trên CI 95% của chênh hạng ứng viên trừ baseline dưới 0, lợi ích đạt ngưỡng thực tế, hạng 7–8 không vượt biên đã khóa và đạt deadline. Báo cả lần bị từ chối trước fallback. Không tinh chỉnh trên tập đã mở.

**Đường găng.** Thu đủ trận độc lập cùng patch, kiểm chứng chuyển trạng thái, chạy các thế hệ phụ thuộc checkpoint trước và lịch người chơi M4. Mỗi mốc phải có biên bản kể cả khi chưa đạt, kèm commit, phạm vi, bằng chứng, chi phí, reviewer độc lập và bước tiếp. M3–M5 giữ lịch tương đối bên dưới. [Định hướng đã duyệt](../../technology-direction.md) · [Bàn giao pilot](../../handoffs/m1-interaction-contract.md)

## M1 · Thu thập và nhận thưởng trên bàn, cập nhật 10/12/2026

- Phạm vi gồm orb trắng/xám, xanh, vàng, kim cương, vàng rời cần nhặt và vàng cộng trực tiếp. Kiểm đường orb mở ra vật phẩm, tướng, đe, bảng chọn, nhiều đích và vàng rời cần nhặt tiếp.
- Khởi động song song bốn luồng dữ liệu, detector, runner/biên nhận và simulator/replay. Tích hợp qua hợp đồng quan sát và biên nhận chung. Rà bằng GPT Gateway xhigh rồi nghiệm thu theo loại trước khi tính vào khả năng tự chơi trọn trận.
- Chỉ cập nhật khả năng mua/roll từ vàng HUD đã đọc và xác nhận. Theo dõi vàng trên bàn để ưu tiên đường nhặt. Trong replay phải giữ thứ tự nhặt → xác nhận số dư → mua/roll, kể cả hai thao tác xảy ra giữa hai mẫu VOD.
- Báo cáo từng lớp với bằng chứng và phần chưa xác minh. Mốc dự kiến 2–3 ngày làm việc cho bản thử và 5–8 ngày cho phạm vi Set 19 đã cam kết nếu có đủ clip. [Kế hoạch loot và đường găng](2026-12-10-loot-pickup.md) · [Quyết định kỹ thuật](../../technical-decisions.md).

## Xuất phát điểm

Repo đã có arena tám ghế, baseline scripted, behavior cloning, tìm kiếm hành động kinh tế và đo thứ hạng theo seed. README của sim ghi resolver chiến đấu theo tick chủ yếu cho Set 17, phạm vi trang bị và vị trí còn hạn chế. Một clone từng ngang teacher trong mô phỏng; đây chưa phải bằng chứng về sức chơi Set 19. Tái chạy benchmark trên máy hiện tại, ghi commit, patch, resolver, seed, thời gian và RAM trước khi dùng lại bất cứ con số hiệu năng nào.

## Tuần đầu · Các gói việc có thể nhận đồng thời

| Gói / seat đề xuất | Phạm vi sở hữu | Đầu ra trong 2–5 ngày | Bàn giao |
|---|---|---|---|
| A / B1 | Luật, dữ liệu Set 19 và simulator | Ma trận cơ chế theo patch: shop/pool chung, kinh tế, vòng đấu, giao tranh, đồ, lõi, vị trí. Mỗi hàng có nguồn kiểm tra, mức hỗ trợ, ca replay và ảnh hưởng tới quyết định. | Cho B và D biết phần nào mô phỏng đáng tin. |
| B / B2 | Policy và interface quan sát | Bọc baseline hiện có thành agent nhận quan sát của đúng ghế và trả hành động hợp lệ trong thời hạn. Tái hiện một trận; liệt kê hành động bị thiếu hoặc không có hiệu lực. | Dùng fixture cố định trước khi A xong, sau đó nối simulator. |
| C / B3 | Replay, nhãn và kiểm tra dữ kiện | Pipeline tách theo trận/patch. Lưu trạng thái trước quyết định, hành động quan sát được và thời điểm; đánh dấu phần bị che. Lấy mẫu cả lobby thua, nhiều lối đánh; loại dữ liệu tương lai khỏi input. | Cấp tình huống thật cho A, D, E. |
| D / B4 | Arena đánh giá flex | Giữ riêng seed và nhóm đối thủ. Dựng cặp tình huống thay một yếu tố, có ca nên giữ bài và ca nên xoay. Chạy đối chứng policy với bản sao của chính nó để đo nhiễu. | Phát hành bộ đánh giá có version trước khi E tối ưu. |
| E / B5 | Học và tìm kiếm | Tái hiện clone cũ, đo trần của teacher. Dựng thử nghiệm xếp hạng vài hành động hợp lệ trong một trạng thái bằng nhiều diễn biến tiếp theo. | Có kết quả so với baseline ngay khi B và D sẵn sàng. |
| P1, P2 | Audit độc lập và đo hạ tầng | P1 kiểm rò nhãn, RNG ẩn, tách tập; P2 đo lobby/giờ, bộ nhớ, thời gian suy luận p95/p99 và tái chạy kết quả từ seat khác. | Điều chỉnh ETA và giới hạn số job để tránh nghẽn máy/GPU. |

Ngày 1 chốt schema quan sát/hành động/trace và owner cho file dùng chung; mock các trường chưa có. Ngày 2–3 ghép một replay và một lobby từ đầu đến cuối. Ngày 4–5 kiểm fixture, baseline, chi phí và chốt phạm vi milestone M1 theo cơ chế đã xác minh. Mỗi PR có người kiểm độc lập, mỗi mốc có bảng mục tiêu/thực tế và cập nhật handoff theo hợp đồng của repo.

## Đo khả năng chơi flexible

- Shop và đồ: cùng thế xuất phát, đổi offer hoặc đồ thấy được. Kiểm tra agent có tận dụng carry tạm, giữ lựa chọn rẻ, hoặc chốt đội hình khi lợi ích đủ lớn. Chấm chi phí bán/mua, ghế dự bị và tempo khi pivot.
- Scout và contest: cho thấy đối thủ tranh carry ở một tình huống; giữ shop, máu, vàng ban đầu như nhau. Chấp nhận cả giữ và đổi bài nếu rollout có căn cứ. Không cấp số quân hay trạng thái đối thủ chưa quan sát được.
- Máu và tempo: cùng cửa hàng, khác lượng máu/vàng. Đo khả năng dùng vàng để ổn định bàn và tránh bị loại, đồng thời giữ khả năng tích tiền khi bàn đã đủ mạnh.
- Mỗi tình huống có nhánh đối chứng chỉ đổi chi tiết không liên quan. Chấm chất lượng bằng kết quả của các hành động khả dụng trên nhiều diễn biến tương lai; tần suất pivot chỉ để chẩn đoán.
- Đặt nhóm thế khó/dễ theo tài nguyên và thông tin có trước quyết định, khóa cách chia trước khi chấm. Báo hạng trung bình toàn tập, tỷ lệ hạng 7–8 ở thế khó, top 1 ở thế đẹp, top 4, hạng theo archetype đối thủ và tỷ lệ quyết định đúng hạn. Báo số mẫu từng nhóm và CI 95% theo lobby.
- Sàng lọc bằng arena 4v4 hiện có, sau đó kiểm một ứng viên trước 7 đối thủ cố định hoặc lấy từ pool phiên bản cũ, xoay ghế và ghép seed. Dùng một tập riêng cho lần quyết định thăng phiên bản. Tiêu chí đề xuất: CI 95% của chênh lệch hạng trung bình (ứng viên trừ baseline) nằm dưới 0 và giới hạn xấu đi của tỷ lệ 7–8 ở nhóm khó đạt dung sai đã khóa từ pilot. Nếu thiếu mẫu, báo chưa kết luận.

## Mốc và đường găng

Ước lượng tuần lịch kể từ khởi động, các dải chồng lên nhau vì nhiều nhóm chạy đồng thời.

| Mốc | ETA | Nghiệm thu và điều kiện tiến tiếp |
|---|---|---|
| M0 · Baseline tái lập | Ngày 2–5 | Một lobby replay được, chạy đối chứng, số lobby/giờ và ma trận thiếu hụt Set 19. Xác định cơ chế có khả năng đảo thứ tự hai nước đi. |
| M1 · Môi trường đã kiểm và agent trọn trận | Tuần 2–6 | Chơi từ đầu đến cuối qua nhiều seed, ghi action hợp lệ, deadline và kết quả. Dùng replay thật để kiểm chuyển trạng thái. Ghi rõ phần giả lập giản lược. |
| M2 · Chứng minh chơi flex trong sim | Tuần 6–12 | So clone, tìm kiếm và baseline cùng ngân sách. Chạy ablation có/không scout, search và lịch sử. Báo hiệu quả các nhóm khó/dễ, bao gồm các trường hợp simulator và người kiểm bất đồng. |
| M3 · Học qua đối thủ đa dạng | Thử nghiệm 4–8 tuần sau M2 | Cho đấu pool đối thủ gồm baseline, policy cũ và các chiến thuật ép bài/tempo khác nhau; thử self-play nếu tốc độ sim đủ. Quyết định tiếp tục dựa trên tiến bộ khi gặp đối thủ mới và đối chiếu với trận thật. |
| M4 · Đối chứng với cao thủ | Chốt lịch sau M3 | Lobby đánh giá được phép, cùng patch/thông tin/thời gian, chốt trước đối thủ và cỡ mẫu. Công bố phạm vi của kết luận; lịch đạt trình độ vượt mọi người chơi còn mở. |
| M5 · Coach realtime | Sau cổng sức chơi | Dùng trực tiếp phiên bản policy đã kiểm chứng; đo thời gian từ màn hình đổi tới lời khuyên và hủy quyết định lỗi thời. |

Đường găng là xác minh luật/quan sát → môi trường có chuyển trạng thái đáng tin → arena độc lập → policy vượt baseline → kiểm chứng với người. Nếu thiếu dữ liệu xác minh Set 19, tiếp tục thử thuật toán trên set hỗ trợ tốt nhất và ghi rõ set; chưa chuyển kết quả đó thành tuyên bố cho Set 19. Nếu GPU thiếu, vẫn triển khai A–D, rollout CPU và policy nhỏ. Dự toán lại theo số lobby cần thiết chia cho throughput đo được; thêm thời gian cho train, chấm nhãn và kiểm tra độc lập.

## Nguồn lực

**GPT Chat thường (ChatGPT Web qua gpt-web-gateway)** là một kênh worker riêng trong kế hoạch. B3 gửi các batch khung hình VOD được phép dùng để lấy nhãn nháp dạng có cấu trúc; P1 ưu tiên đối chiếu ca bất đồng và kiểm mẫu ngẫu nhiên. Theo dõi số khung đạt sau kiểm mỗi giờ, tỷ lệ phải sửa và số job lỗi. Kiểm tra /health rồi chạy một mẫu trước khi tăng batch. Endpoint local theo runbook là 127.0.0.1:3030. Hạch toán riêng với Codex seat và pool Claude/GPT của ba tài khoản Google.

Theo Product Owner ngày 08/12: 3 tài khoản Google AI Pro gồm 1 trả phí đủ ưu đãi Colab và 2 trial, tổng Drive 15 TB. Tuần này pool Claude/GPT còn quota, Gemini đã hết. Theo bàn giao có 5 Codex Business seat và 2 Plus seat. Seat điều phối phát triển; ngân sách self-play tính riêng bằng tài nguyên máy, GPU và số lobby/giờ. Dùng log/manifest có version; tuân thủ quy tắc của repo về vùng cấm, dữ liệu thật và bí mật.

[Bàn giao Wave 27](../../../HANDOFF.md) · [Benchmark simulator](../../../tft-sim/README.md) · [Arena hiện có](../../../tft-sim/src/tft_sim/harness.py) · [Quy định bàn giao](../../agents/handoff.md).

## Khuyến nghị sau khảo sát công nghệ

1. M1/M2 dùng agent có trí nhớ, lọc hành động hợp lệ và học bắt chước làm baseline. Cho từng thí nghiệm cùng ngân sách thời gian. Search thử nhiều tương lai có thể xảy ra, tránh lộ seed. So trực tiếp với policy không search. [Stochastic MuZero, mô tả của tác giả](https://www.julian.ac/blog/2022/05/15/planning-in-stochastic-environments-with-a-learned-model/)
2. Khi combat là nút thắt tốc độ, thử dự đoán phân phối sát thương bằng model nhẹ, so với resolver và dữ liệu trận mới. Nếu model làm đảo thứ tự nước đi ở ca quan trọng thì dùng resolver cho ca đó. [Thực nghiệm TFT của Riot](https://www.gdcvault.com/play/1028851/Machine-Learning-Simulating-Teamfight)
3. Khi thành phần trên ổn định, huấn luyện với nhiều thế hệ và phong cách đối thủ. Giữ nhóm đối thủ ngoài giải huấn luyện để kiểm tra khả năng tổng quát. [AlphaStar của DeepMind](https://deepmind.google/blog/alphastar-grandmaster-level-in-starcraft-ii-using-multi-agent-reinforcement-learning/)
4. M5 triển khai coach trong simulator luyện tập và replay. Riot hiện liệt kê chỉ dẫn động dựa trên trạng thái trận live vào nhóm ứng dụng không được phê duyệt. [Quy định TFT của Riot](https://developer.riotgames.com/docs/tft#game-policy_general-teamfight-tactics-policy)

## Kế hoạch thực hiện và nghiệm thu dài hạn

Các tuần tính từ lúc bắt đầu M0. ETA là ngân sách thử nghiệm. Orchestrator cập nhật dự báo bằng throughput thật, thời gian chấm VOD và quota GPU sau mỗi mốc. Ngưỡng dưới đây cho các mốc tương lai là mục tiêu đề xuất; khóa trong backlog trước khi mở tập đánh giá. Đổi tiêu chí phải ghi lý do và phiên bản, giữ nguyên kết quả của lần đánh giá trước.

| Giai đoạn | Gói việc chạy song song và phụ thuộc | Người chịu trách nhiệm và điều kiện nghiệm thu |
|---|---|---|
| **M0 · Đã đóng ở PR #188** | Tái hiện arena tám ghế; đo CPU; đối chiếu nhãn HP với nguồn thật; kiểm tài nguyên. | Orchestrator tổng hợp, P1 kiểm độc lập. [Báo cáo M0](../../agents/m0-resource-check.md) ghi 32/32 lobby tổng hợp, replay 430 bước, 160 frame thật và giới hạn về patch. |
| **M1 · Tuần 2–6, đang làm** | Tuần 2: B1 khóa bảng luật theo hotfix, B3 gắn nguồn VOD; B2 hoàn thiện quan sát riêng từng ghế. Tuần 3–4: nối mua/bán, roll, XP và pool chung; lưu lịch sử scout và thời gian. Tuần 5–6: chạy full lobby, kiểm giao dịch thật và thử đổi trạng thái ẩn. | B1/B2 bàn giao agent và bảng cơ chế được hỗ trợ. P1 kiểm không lộ seed tương lai; P2 tái lập từ checkout sạch. Mọi loại chuyển trạng thái trong phạm vi phải có ca đối chứng, mọi lobby nghiệm thu phải kết thúc với thao tác hợp lệ. Ghi riêng cơ chế còn giản lược. |
| **M2 · Tuần 6–12** | B3 rà lại split đã khóa từ tuần 1 theo trận/patch; B4 xác nhận nhóm thế xấu/đẹp và đối thủ; B5 so bot luật, clone có trí nhớ và search cùng deadline. Có thể dựng bài thi trước khi M1 đóng; bảng xếp hạng chính thức dùng bản sim đã nghiệm thu. | B4 báo bootstrap CI 95% theo lobby cho chênh hạng ứng viên trừ baseline. Đạt khi cận trên dưới 0, tỷ lệ hạng 7–8 ở thế xấu nằm trong dung sai đã khóa và quyết định kịp deadline. Báo top 1 ở thế đẹp, ca giữ bài đúng, ca pivot sai và chi phí mỗi cải tiến. |
| **M3 · 4–8 tuần sau M2** | B5 huấn luyện qua nhiều thế hệ; B1/B3 đối chiếu trạng thái mới do policy tạo với VOD; B4 thử đối thủ ngoài league; P2 đo lobby/giờ và GPU-giờ. Mỗi vòng giữ checkpoint có thể rollback. | So với policy M2 trên đối thủ giữ riêng, cùng thông tin và thời gian. Báo cải thiện theo từng phong cách lobby, CI, chi phí và lỗi khai thác sai lệch sim. Chỉ tăng compute khi kết quả tái lập trên seed mới và qua kiểm fidelity. |
| **M4 · Đấu đối chứng với cao thủ** | Sau M3 dành dự kiến 2–4 tuần thiết kế pilot, mời đối thủ và kiểm môi trường thi đấu được phép. Thời gian thu đủ trận phụ thuộc lịch người chơi và cỡ mẫu tính từ phương sai pilot. B4 khóa protocol trước khi thi; P1 giữ kết quả đánh giá riêng. | Orchestrator báo danh sách tiêu chí chọn đối thủ, patch, số lobby hợp lệ, chênh hạng, CI và deadline. Thiếu mẫu hoặc không vượt nhóm đối chứng thì ghi chưa chứng minh, lên lịch thử lại. Kết luận chỉ áp dụng cho nhóm đã đấu. |
| **M5 · Coach sau khi đạt cổng sức chơi** | Dự kiến 3–6 tuần cho bản thử trong simulator/replay: tuần đầu nối đúng phiên bản policy; tiếp theo tích hợp hiển thị, hủy gợi ý lỗi thời, đo trên Windows và thử với người chơi. | So quyết định của coach với cùng policy trên replay; đo p50/p95/p99 từ đổi màn hình đến hiển thị và tỷ lệ đến trước thao tác. Khóa ngưỡng bằng pilot trên máy đích. Nghiệm thu cả ca shop đổi liên tiếp và HUD bị che. |

**Khi đổi patch:** B1 lập diff cơ chế; B3 phân nhóm dữ liệu theo hotfix; B4 chạy lại bộ quyết định có nguy cơ đảo chiều. Orchestrator công bố phiên bản nào còn dùng được, ảnh hưởng đến thứ hạng và lịch nghiệm thu lại. Giữ baseline cũ để phân biệt hồi quy của model với thay đổi luật.

## Báo cáo bắt buộc khi kết thúc mỗi giai đoạn

Chief Architect kiêm Orchestrator chịu trách nhiệm ghi báo cáo tại `docs/handoffs/acceptance/<mốc>.md`, dẫn link trong backlog và handoff hiện hành, đồng thời gửi bản tóm tắt cùng link cho Product Owner trong chat. Khi kết quả chưa đạt vẫn phải báo. Công việc độc lập có thể tiếp tục; mốc phụ thuộc chỉ được đóng sau khi bằng chứng đạt đã được kiểm độc lập.

Mỗi báo cáo dùng bảng **Chỉ tiêu đã khóa | Thực tế | Cỡ mẫu và phạm vi | Đạt/chưa đạt | Bằng chứng**. Ghi ngày, commit/PR, patch, phiên bản model/simulator, nguồn real/synthetic/unknown, lệnh chạy lại, seed hoặc manifest, CPU/GPU-giờ và sai lệch thời gian so với ETA. Kèm tên seat thực hiện và seat kiểm độc lập, giới hạn kết luận, lỗi còn mở, người sửa, hạn thử lại và quyết định chuyển giai đoạn. Nếu không đủ bằng chứng, trạng thái là **chưa đủ dữ liệu**. M0 dùng báo cáo hiện có của PR #188 làm mốc lịch sử.

## Sổ giao việc M1–M5 · bản 09/12/2026

**Điểm bắt đầu.** PR #188 đã có pilot tám ghế, nhãn HP của 160 frame và phép thử flex tổng hợp. PR #190 đã chốt quyền ghi và thủ tục nghiệm thu. Các gói dưới đây là việc dự kiến. Tuần tính từ đầu M0; số ngày trong bảng là công thực hiện ước tính của một seat, có thể chồng lấn. Các cỡ mẫu pilot dùng để phát hiện lỗi và ước lượng phương sai. Chỉ khóa cỡ mẫu đánh giá sức chơi sau pilot.

### M1 · Lịch giao việc sáu tuần đầu

| Gói, chủ trì, công dự kiến | Đầu vào và phạm vi | Đầu ra giao cho ai | Cách chấp nhận hoặc trả về |
|---|---|---|---|
| 1A · B1 · 2–3 ngày | Đọc contracts/rulesets/set19, đối chiếu từng phiên bản live, hotfix, PBE với bằng chứng trong VOD. | Bảng patch × shop odds, pool, unlock, vàng, XP, sát thương; mỗi hàng có nguồn và trạng thái xác minh. Giao B2/B4. | P1 chọn một ca sát ranh giới mỗi cơ chế. Trường thiếu bằng chứng vẫn là unknown; loại khỏi phạm vi tuyên bố. |
| 1B · B3 · 3–5 ngày | Bắt đầu ở 10 segment M0. Lấy thêm VOD có nguồn xác minh khi thiếu thao tác mua, bán, roll, lên cấp hoặc thay unit. | Manifest gồm trận, hotfix, thời điểm trước/sau, hành động nhìn thấy, giá trị cũ/mới và mức chắc chắn. Giao B1/B4. | Hai người đọc độc lập các ca gây đảo quyết định. Ca bất đồng ghi riêng; mỗi trận thuộc duy nhất một tập dữ liệu. |
| 1C · B2 · 3–5 ngày | Từ giao diện policy trong arena, xác định trường riêng từng ghế, lịch sử quan sát và mask hành động. Có thể dùng fixture trước khi 1A hoàn tất. | Bản ghi mẫu một lượt chọn gồm thời gian, quan sát, hành động hợp lệ, lựa chọn và chi phí. Giao B5/P1. | Đổi thông tin đối thủ chưa nhìn thấy và RNG tương lai; với cùng lịch sử và RNG của policy, hành động hiện tại phải giữ nguyên. |
| 1D · B1 + B2 · 5–10 ngày | Sau 1A/1C, kiểm chuỗi mua–bán, roll trừ tiền, XP vượt ngưỡng cấp, pool giảm và hoàn trả khi bán. B1 giữ luật, B2 giữ adapter. | Trước/sau của mỗi thao tác, phiên bản patch, test hồi quy cho lỗi thực sự phát hiện. | P1 đối chiếu với 1B. Kiểm biên thiếu tiền, bench đầy, tướng khóa, quân cuối pool. Nếu ca thực chưa có, thu hẹp phạm vi M1 và ghi lý do. |
| 1E · B4 · 3–5 ngày | Tạo cặp quan sát cùng opening, lần lượt đổi HP, mức tranh bài, đồ và shop. Có đối chứng đổi chi tiết trung tính. | Bộ phát triển và bộ đánh giá do B4 giữ riêng; ghi biến thay đổi, biến giữ nguyên và tập hành động có ý nghĩa. | Bao gồm cả ca giữ bài và ca có thể pivot. Không dùng tần suất pivot hoặc kết quả của một round làm nhãn tối ưu. |
| 1F · B5 · 4–7 ngày | Chạy baseline chỉ thấy quan sát từ 1C; so với bot scripted cũ trên fixture đã định phiên bản. | Một policy luôn cung cấp hành động hợp lệ trong thời hạn; trace giúp phân biệt lỗi đọc trạng thái, luật, policy và timeout. | P2 chạy từ checkout sạch, kiểm cùng seed tái lập, không thao tác bất hợp lệ. Bot có thông tin đặc quyền chỉ dùng để chẩn đoán. |
| 1G · P2 · 2–3 ngày | Chạy arena một worker rồi thử 2 và 4 khi RAM cho phép, trên cùng máy và nhóm matchup. | Bảng lobby/giờ tổng, RAM đỉnh, p95/p99 thời gian chọn nước, lỗi và cấu hình máy. | Chọn cấu hình ổn định có throughput tốt nhất; lặp lại mẫu đủ lâu để tách chi phí khởi động. Không ngoại suy từ số seat. |

**Thứ tự ghép.** Tuần 1 đã có baseline M0. Tuần 2 khởi động 1A/B/C/E/G; B5 chạy lại bot cũ. Tuần 3 ghép 1C với 1F và đưa ca đầu từ 1B cho B1. Tuần 4 chạy 1D theo từng cơ chế và cho B4 phân loại các quyết định có thể đảo chiều. Tuần 5 chạy lại full lobby, so sai lệch trên replay và sửa nhóm lỗi lớn nhất. Tuần 6 P1 audit bằng chứng, P2 tái lập và orchestrator đóng phạm vi thực tế. Nếu chỉ xác minh được kinh tế, báo rõ phần shop/board/combat còn mở.

**Lệnh kiểm nhanh.** Từ gốc repo, trong môi trường đã cài dependency theo [README simulator](../../../tft-sim/README.md) và revision TFT_GOAT ghi trong [receipt M0](../../../tft-sim/results/fixed/m0-local-arena-20261209.json):

~~~powershell
$env:PYTHONPATH = @((Resolve-Path 'tft-sim/src').Path, $env:PYTHONPATH) -ne '' -join [IO.Path]::PathSeparator
python -m pytest tft-sim/tests/test_macro_flex_pairs.py tft-sim/tests/test_belief_search.py
python tft-sim/scripts/local_arena_pilot.py --first-seed 193000 --lobbies 16
~~~

Hai lệnh tái lập mốc tổng hợp cũ. P2 ghi SHA, phiên bản engine, hash trace, số ván kết thúc, số hành động sai và thời gian. M1 cần bổ sung phép đối chiếu VOD thật theo [ma trận fidelity](../../agents/set19-m0-fidelity.md).

### M2–M5 · Gói việc kế tiếp và quyết định đầu tư

| Gói / cửa sổ | Chủ trì, phụ thuộc | Bàn giao và phép quyết định |
|---|---|---|
| 2A · Từ tuần 1 | B3/B4, rà lại sau 1B/E | Khóa split theo trận/hotfix, đối thủ chưa dùng để học và định nghĩa thế khó/đẹp từ dữ kiện trước quyết định. P1 thử phát hiện trùng frame, trận và nhãn tương lai. |
| 2B · Prototype tuần 1–2, đánh giá tuần 4–9 | B5, sau 1C/F | Train clone có/không lịch sử trên cùng dữ liệu. Báo số hành động từng loại, chất lượng ở trạng thái do chính policy tạo ra, thứ hạng và latency. Nếu chỉ tăng mức giống teacher, giữ baseline trước. |
| 2C · Prototype tuần 4–6, đánh giá tuần 8–10 | B2/B5, sau 1D | Thử search chỉ ở roll/level/pivot. Ghi số nhánh, số diễn biến ngẫu nhiên, ngân sách thời gian và nước dự phòng khi hết hạn. So với policy không search trong cùng deadline. |
| 2D · Tuần 10–12 | B4/P2, sau 2A/B/C | Pilot đối chứng để ước lượng phương sai theo lobby. Trước lần chấm chính thức, ghi hiệu ứng tối thiểu đáng dùng, dung sai tăng hạng 7–8, số lobby và seed. Báo CI toàn tập và từng nhóm. P1 xác nhận không chọn checkpoint bằng tập chấm. |
| 3A · Hai tuần đầu sau M2 | B4/B5 | Lập pool gồm bot ép bài, tempo, baseline mạnh và checkpoint cũ. Khóa thêm nhóm đối thủ ngoài league. Chạy một vòng train–đấu–lưu checkpoint–rollback trước khi cấp thêm GPU. |
| 3B · Tuần thứ 3–6 sau M2 | B5/P2/B1 | So từng thế hệ với policy M2; đo hạng trước đối thủ mới, GPU-giờ, lobby/giờ và lỗi khai thác simulator. B1 lấy trạng thái do policy mới tạo để đối chiếu replay. Nếu lời giải dựa vào sai luật, sửa sim và chạy lại đối chứng. |
| 3C · Tối đa 2 tuần kế | B4/P1 | Tái đấu ứng viên với nhiều seed và ghế. Bàn giao checkpoint, phiên bản luật, ngân sách suy luận, cách rollback và báo cáo chi phí cho mức cải thiện. Nếu không qua gate M3, chọn thí nghiệm bằng lỗi cụ thể. |
| 4A · Pilot 2–4 tuần | Orchestrator/B4 sau M3 | Xác nhận môi trường được phép, đối thủ phù hợp, patch, giới hạn thông tin và thời gian. Chốt cách xử lý disconnect, patch đổi giữa đợt và lobby bị loại trước khi biết điểm. |
| 4B · Theo lịch đối thủ | B4/P1 | Ước lượng số trận từ phương sai pilot; thời gian lịch = số lobby cần / số lobby hợp lệ tổ chức được mỗi tuần. Chấm độc lập, báo CI và nhóm người thực sự đã đấu. Thiếu mẫu thì ghi ngày xem xét lại, giữ nguyên checkpoint. |
| 5A · Tuần 1–2 sau gate sức chơi | B2/B5 | Nối policy được nghiệm thu vào simulator luyện tập/replay. Một snapshot chuẩn phải dẫn đến cùng hành động như khi AI tự chơi, gồm ca dữ liệu thiếu và hết thời gian. |
| 5B · Tuần 3–6 | B3/B4/P2 | Pilot Windows với replay shop đổi nhanh và HUD bị che. Đo thời gian màn hình→khuyến nghị, tỷ lệ còn kịp thao tác, số lời khuyên cũ còn hiển thị. Chốt ngưỡng từ thử nghiệm người dùng và nghiệm thu lại trên tập riêng. |

### Điều phối khi thiếu nguồn lực

Mỗi đầu tuần orchestrator cập nhật **gói đang chạy, seat chính/phụ, phụ thuộc, ETA mới và nguyên nhân đổi**. Khi thiếu Colab, B5 chuẩn bị dữ liệu, chạy clone nhỏ và rollout CPU; đưa lượt train GPU về hàng chờ. Khi gateway lỗi, B3 ưu tiên kiểm tay ca quyết định quan trọng, tách backlog nhãn số lượng lớn. Khi nguồn VOD chưa xác minh hotfix, vẫn kiểm kỹ thuật trên set được hỗ trợ nhưng ghi đúng phạm vi. Hai gói chỉ ghép khi schema và test giao nhận đã thống nhất.

### Phiếu nghiệm thu để orchestrator dùng trực tiếp

Lưu một bản theo từng mốc vào `docs/handoffs/acceptance/<mốc>.md`. M0 tham chiếu báo cáo lịch sử. Mỗi chỉ tiêu giữ cùng mẫu số với mục tiêu đã khóa.

| Chỉ tiêu đã khóa / ngày khóa | Thực tế / mẫu số | Set, hotfix, real/synthetic | Pass, fail hoặc thiếu mẫu | Receipt, lệnh, commit |
|---|---|---|---|---|
| Ví dụ M1: 0 hành động không hợp lệ trong batch đã đăng ký | Điền số action sai / tổng action và số lobby hoàn tất / dự kiến | Điền phiên bản thực chạy | Điền sau kiểm | Link JSON, seed, PR |

Cuối phiếu ghi: **quyết định chuyển mốc**, phạm vi được phép tuyên bố, giờ CPU/GPU thực dùng, ETA dự kiến/thực tế, seat thực hiện và seat audit. Mỗi mục chưa đạt có nguyên nhân đã kiểm, việc sửa, owner, ngày thử lại. Orchestrator cập nhật backlog/handoff và gửi PO trong chat tóm tắt kết quả cùng link phiếu; không phải chờ PO hỏi tiến độ.

## Xác định patch từ VOD và thời điểm dùng dữ liệu người chơi

B3 tự thu URL/ID bản livestream gốc, thời điểm bắt đầu cùng múi giờ, offset trận và bằng chứng về server đang chơi (gồm live/PBE hoặc tournament realm). Tính thời điểm trận rồi đối chiếu cửa sổ triển khai patch/hotfix đúng server bằng nguồn Riot. Lưu cả hai nguồn và ghi mức xác minh. Ngày đăng highlight, nơi ở của streamer hoặc ngày công bố patch chỉ là manh mối. Nếu thiếu giờ triển khai, trùng cửa sổ cập nhật hoặc có nhiều patch phù hợp, lưu danh sách ứng viên và để hotfix unknown. Ưu tiên xác nhận bằng build trên màn hình hoặc phiên bản của đúng trận nếu có.

M1 có thể thu demonstration được phép dùng và phản hồi của người chơi ngay. Lần học bắt chước đầu tiên cần ca có quan sát trước hành động, thao tác xác nhận được và tách tập theo trận. M2 so policy đã học với baseline trên tập giữ riêng. Pilot tương tác người–AI trong simulator có thể chạy khi cả hai có cùng quan sát, bộ hành động, thời hạn và replay tái lập. Đấu cao thủ để công bố sức chơi vẫn theo protocol M4. Với client chính thức, chỉ triển khai điều khiển khi có môi trường và quyền tự động hóa tương ứng từ Riot.

## Client Riot · chuẩn bị thao tác cho M1

Theo PO, client test/PBE là đích tích hợp đầu tiên, sau đó hướng tới thi đấu có tổ chức với tuyển thủ trong môi trường chính thức. Theo giả định giao diện chung của PO, ưu tiên tái sử dụng layout PBE cho môi trường thi đấu. Kiểm nhanh các điểm neo trên ảnh đích; chỉ hiệu chỉnh khi phát hiện lệch do bố cục, viewport hoặc HUD scale. Lưu server thi đấu thật và thời điểm trận khi đối chiếu patch. PBE và live có thể chạy build khác nhau trong cùng ngày.

Đầu vào CLI là layout JSON hiệu chuẩn trên **một ảnh**, ví dụ tổng hợp: `{"size":[100,60],"targets":{"bench:2":[12,40],"hex:2,1":[40,20],"opponent:3":[90,15]}}`. Chạy `python tools/windows-coach/client_gesture.py layout.json drag bench:2 hex:2,1` để xuất chuỗi down/move/up. Kết quả dùng cho replay; chưa gửi input vào client. Seat vision cần cấp layout trên frame hiện hành. Gói tích hợp tiếp theo phải kiểm viewport còn mới và quan sát hậu điều kiện (vị trí quân hoặc danh tính bàn sau scout). Ghi riêng kết quả dry-run, thao tác thật và thao tác đã xác nhận. Kích hoạt backend gửi lệnh trên client Riot khi có quyền thử automation cho môi trường đó. Đối chứng với tuyển thủ dùng checkpoint đóng băng và protocol M4.

## Teacher ban đầu và hiệu chỉnh chuyên nghiệp

B5 dùng một LLM mạnh làm teacher ngoại tuyến ngay từ M1. Cho teacher xem quan sát trước quyết định và danh sách hành động hợp lệ; yêu cầu chọn một nước, một phương án thay thế và dấu hiệu khiến nó đổi ý. Cho phép trả về thiếu dữ kiện. Lưu phiên bản model/prompt cùng câu trả lời. Tách đề xuất của teacher khỏi thao tác thật trong replay và khỏi tập đánh giá. Đo student bằng kết quả trong arena trước baseline. Sang giai đoạn chuyên nghiệp, dùng các ca bất đồng để tuyển thủ hiệu chỉnh; giữ riêng trận đối chứng cuối.

## Teacher quan sát xuyên suốt trận

B3 lưu sự kiện mà chính ghế đã thấy theo thứ tự thông tin đến: shop/board, thay đổi tài nguyên, scout kèm thời điểm, hành động đã quan sát và kết quả các round trước. B5 tạo prompt từ tất cả sự kiện đã ghi đến quyết định hiện tại. Không trộn trường kết quả cuối trận, nhãn chọn nước hoặc dữ kiện biết sau vào payload quan sát. Yêu cầu teacher dẫn số thứ tự sự kiện và ghi điều kiện đổi ý. Khi chấm tác dụng của lịch sử, giữ nguyên snapshot cuối, model, tập hành động và ngân sách. Nếu log dài vượt cửa sổ model, thử tóm tắt phần cũ chỉ từ prefix, giữ chi tiết round gần nhất và đánh giá so với full prefix trước khi áp dụng.

### M1 — Pilot distillation, 09/12/2026

Run two identical small macro policies on matched examples, initialization, updates and seat-local features. A imitates the demonstrator. B mixes the same labels with a blind GPT Web Extra High ranking. Cache verified teacher responses by prompt hash. Compare training-only and teacher-inclusive time. The first engineering pilot uses a synthetic demonstrator because the Robin windows lack training approval. Start with hold/roll/XP and use the same scripted execution for the remaining actions. Pivot and full-match VOD distillation require richer verified data.

Freeze checkpoints at 0/4/16/64 full-batch updates. Measure first measured checkpoint at mean placement <=4.5 versus fixed tempo in the same eight development lobbies per arm. Evaluate the fixed final checkpoint in 24 additional paired seeds and bootstrap the paired placement difference by lobby. Report top four, bottom two, uncertainty and rejects. Disjoint seeds within this synthetic experiment. No promotion on this pilot alone. Next replicate with independent training seeds and patch-verified streamer matches.

Pilot result: 24 synthetic examples from four training lobbies, with 23 XP and one hold demonstration. The verified GPT Extra High teacher ranked a different action first in 22 examples. Neither student met the 4.5 development threshold. At 64 updates, both had 42.71% top-four and 34.38% bottom-two on the 24 paired final seeds. B minus A mean placement +0.0104 (paired bootstrap 95% interval 0 to +0.03125); 23 paired lobby means tied. Each arm recorded one rejected candidate. No evidence to promote B. The student sees coarse public economy features and the previous round summary. Full trajectory memory, pivot and streamer labels remain open. Next collect diverse roll/hold/XP situations and approved player demonstrations, then repeat with multiple training seeds and fresh evaluation lobbies. [Run data](../../../tft-sim/results/fixed/m1-distill-pilot.json).

Direct-teacher follow-up: C matched 22/24 teacher top choices on the training examples (A and B 2/24). On 24 new paired synthetic seeds C placed 6.396 versus 4.854 for either control. Paired difference +1.542 places, bootstrap 95% interval [+1.188,+1.906]. Keep C experimental. Next add chronological public context and acquire diverse decisions, then compare teacher actions against alternatives using validated mechanics before scaling. [Report](../../../tft-sim/results/fixed/m1-distill-direct.json).

### Simulator Set 19 — triển khai theo audit 09/12/2026

Ưu tiên độ sát luật trước khi dùng thứ hạng để tăng ngân sách distillation. Mỗi gói báo riêng revision, fixture, lệnh tái hiện, kết quả và giới hạn. Các gói bằng chứng, shop và thao tác có thể triển khai độc lập. Combat cần bàn và phiên bản dữ liệu đã xác minh.

| Gói | Việc và điều kiện nghiệm thu | Trạng thái |
|---|---|---|
| S1 · Inventory | Mua bản cuối từ shop, ghép 2/3 sao, bảo toàn số lượng và ID đồ, tràn về kho, giữ đồ khi bán, bench đầy nhưng ghép ngay. Kiểm replay và cài lại trên pin sạch. | Đạt regression trong arena tổng hợp. Chưa chốt thứ tự ưu tiên đồ tràn đúng patch. |
| S2 · Shop | Ghim nguồn 19.1, tách shop tier khỏi giá mua. Kiểm 6/7 vàng, pool và số dư sau mua. Tách nghiệm thu giá khỏi xác suất roll. | Đạt fixture giao dịch 19.1 cho 4 tướng 7 vàng; odds chưa xác minh. |
| S3 · Unlock/pool | Dựng ca chưa mở → hoàn thành nhiệm vụ → shop kế; kiểm bị tranh bản sao, điều kiện theo ghế và khóa shop. | Cần fixture chuyển trạng thái cùng patch. |
| S4 · PvE/loot | Ghi vật thưởng chưa nhặt, xử lý nhặt đúng một lần trước roll; đối chiếu quái, vòng chung và phân phối loot. | Mở. |
| S5 · Điều khiển | Scout có thời điểm, chọn ô và người cầm đồ, giữ ngân sách vẫn thao tác được, kiểm deadline và thiếu dữ liệu. | Mở. |
| S6 · Combat và toàn trận | Đối chiếu đối thủ, trait/lõi, bên thắng, số quân sống, HP mất; tách trận đánh giá, báo sai lệch theo stage và số trận bị cắt. | Mở. |

Nghiệm thu S1: hai regression đỏ trên pin gốc; ba regression xanh sau bản vá, 93 test pass và 1 skip trong suite, 4 lobby và replay khớp. Hai worker GPT gateway Extra High đã review độc lập bộ ca inventory và tiêu chí Set 19. [Audit](../../agents/set19-full-match-audit.md).

Nghiệm thu S2: fixture shop-only đọc 94 tướng từ lexicon 19.1 có SHA-256 kiểm tra. Tất cả bốn tướng giá 7 đều ở pool tier 5; public mask, engine mask, giao dịch bị từ chối ở 6 vàng và giao dịch ở 7 vàng đã đối chiếu. Bảy regression S1/S2 chạy lại trên checkout engine sạch có hai patch. Bộ test dự án 97 pass, 1 skip. Trong 41 test upstream chọn lọc, 40 pass; test roster Set 17 đòi 15 tướng 1 vàng nhưng dữ liệu cho 16, tái hiện cả trên pin nguyên bản.

Bàn giao S3: worker gateway đã lập ma trận hai ghế để kiểm việc mở khóa và tính cô lập, trường hợp 8/9 vàng trước khi trả 2 để roll một tướng giá 7. Cần bằng chứng cùng patch cho thứ tự refresh và tranh pool. S4: seq 9 trong VOD Robin có loot biến mất và vàng tăng ở các frame sau. Seq 14 có hai lần bench giảm cùng lúc vàng tăng 1→4→8, sau đó shop đổi và vàng còn 6. Giữ hai chuỗi riêng; nguyên nhân pickup tài trợ lượt roll trong seq 14 chưa được xác minh. [Cửa sổ VOD](../../../manifests/evidence/m1-robin-action-windows.json). Hai phần này đang ở bước thiết kế ca kiểm và rà bằng chứng.

### Đích nghiệm thu PBE
Nghiệm thu cuối theo điều kiện PO cập nhật: chạy một checkpoint qua HUD và bộ thao tác trong một trận PBE thật được phép, lưu phiên bản client, kết quả và số lần can thiệp. Tiến độ hiện tại: skill roll đã qua ca dựng; checkpoint ghép đã chạy tám trận synthetic, chưa chạy client. Việc độc lập tiếp theo là kiểm bộ đọc shop/bench/board trên frame thật và nối vào policy; cần phạm vi cấp phép và chỉ dẫn môi trường đích trước khi vận hành trên client.
