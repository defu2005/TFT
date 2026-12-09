# Roadmap TFT AI · 08/12/2026

Đích đến là một AI tự chơi trọn trận TFT, đủ sức vượt người chơi mạnh nhất, sau đó dùng cùng policy cho coach realtime. Trong TFT có yếu tố ngẫu nhiên. Đánh giá sức chơi bằng thứ hạng qua nhiều trận, gồm khả năng cứu hạng trong thế xấu và chuyển lợi thế thành top 1 trong thế đẹp.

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
| M1 · Agent tự chơi phạm vi đã chốt | Tuần 2–6 | Chơi từ đầu đến cuối qua nhiều seed, ghi action hợp lệ, deadline và kết quả. Dùng replay thật để kiểm chuyển trạng thái. Ghi rõ phần giả lập giản lược. |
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
| **M2 · Tuần 6–12** | B3 tách dữ liệu theo trận/patch; B4 khóa nhóm thế xấu/đẹp và đối thủ; B5 so bot luật, clone có trí nhớ và search cùng deadline. Có thể dựng bài thi trước khi M1 đóng; bảng xếp hạng chính thức dùng bản sim đã nghiệm thu. | B4 báo bootstrap CI 95% theo lobby cho chênh hạng ứng viên trừ baseline. Đạt khi cận trên dưới 0, tỷ lệ hạng 7–8 ở thế xấu nằm trong dung sai đã khóa và quyết định kịp deadline. Báo top 1 ở thế đẹp, ca giữ bài đúng, ca pivot sai và chi phí mỗi cải tiến. |
| **M3 · 4–8 tuần sau M2** | B5 huấn luyện qua nhiều thế hệ; B1/B3 đối chiếu trạng thái mới do policy tạo với VOD; B4 thử đối thủ ngoài league; P2 đo lobby/giờ và GPU-giờ. Mỗi vòng giữ checkpoint có thể rollback. | So với policy M2 trên đối thủ giữ riêng, cùng thông tin và thời gian. Báo cải thiện theo từng phong cách lobby, CI, chi phí và lỗi khai thác sai lệch sim. Chỉ tăng compute khi kết quả tái lập trên seed mới và qua kiểm fidelity. |
| **M4 · Đấu đối chứng với cao thủ** | Sau M3 dành dự kiến 2–4 tuần thiết kế pilot, mời đối thủ và kiểm môi trường thi đấu được phép. Thời gian thu đủ trận phụ thuộc lịch người chơi và cỡ mẫu tính từ phương sai pilot. B4 khóa protocol trước khi thi; P1 giữ kết quả đánh giá riêng. | Orchestrator báo danh sách tiêu chí chọn đối thủ, patch, số lobby hợp lệ, chênh hạng, CI và deadline. Thiếu mẫu hoặc không vượt nhóm đối chứng thì ghi chưa chứng minh, lên lịch thử lại. Kết luận chỉ áp dụng cho nhóm đã đấu. |
| **M5 · Coach sau khi đạt cổng sức chơi** | Dự kiến 3–6 tuần cho bản thử trong simulator/replay: tuần đầu nối đúng phiên bản policy; tiếp theo tích hợp hiển thị, hủy gợi ý lỗi thời, đo trên Windows và thử với người chơi. | So quyết định của coach với cùng policy trên replay; đo p50/p95/p99 từ đổi màn hình đến hiển thị và tỷ lệ đến trước thao tác. Khóa ngưỡng bằng pilot trên máy đích. Nghiệm thu cả ca shop đổi liên tiếp và HUD bị che. |

**Khi đổi patch:** B1 lập diff cơ chế; B3 phân nhóm dữ liệu theo hotfix; B4 chạy lại bộ quyết định có nguy cơ đảo chiều. Orchestrator công bố phiên bản nào còn dùng được, ảnh hưởng đến thứ hạng và lịch nghiệm thu lại. Giữ baseline cũ để phân biệt hồi quy của model với thay đổi luật.

## Báo cáo bắt buộc khi kết thúc mỗi giai đoạn

Chief Architect kiêm Orchestrator chịu trách nhiệm ghi báo cáo tại `docs/handoffs/acceptance/<mốc>.md`, dẫn link trong backlog và handoff hiện hành, đồng thời gửi bản tóm tắt cùng link cho Product Owner trong chat. Khi kết quả chưa đạt vẫn phải báo. Công việc độc lập có thể tiếp tục; mốc phụ thuộc chỉ được đóng sau khi bằng chứng đạt đã được kiểm độc lập.

Mỗi báo cáo dùng bảng **Chỉ tiêu đã khóa | Thực tế | Cỡ mẫu và phạm vi | Đạt/chưa đạt | Bằng chứng**. Ghi ngày, commit/PR, patch, phiên bản model/simulator, nguồn real/synthetic/unknown, lệnh chạy lại, seed hoặc manifest, CPU/GPU-giờ và sai lệch thời gian so với ETA. Kèm tên seat thực hiện và seat kiểm độc lập, giới hạn kết luận, lỗi còn mở, người sửa, hạn thử lại và quyết định chuyển giai đoạn. Nếu không đủ bằng chứng, trạng thái là **chưa đủ dữ liệu**. M0 dùng báo cáo hiện có của PR #188 làm mốc lịch sử.
