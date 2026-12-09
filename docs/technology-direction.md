# Định hướng công nghệ TFT AI

**Quyền ghi** thuộc riêng Chief Architect kiêm Orchestrator được Product Owner giao nhiệm vụ. [Quy tắc sở hữu](agents/ownership.md).

**Ngày 09/12/2026 · Đề xuất kiến trúc cho giai đoạn sau M0**

Mục tiêu là xây AI tự chơi trọn trận TFT và hướng tới sức chơi vượt những người chơi mạnh nhất. Coach là ứng dụng sau của cùng bộ chọn hành động (policy). Câu hỏi đầu tiên cần trả lời là liệu AI có chọn nước giúp cải thiện thứ hạng trên nhiều thế trận, trong thời gian một người chơi thực sự có để hành động.

## 1. Mô phỏng đúng các cơ chế có thể làm đổi nước đi

Dùng arena tám ghế và Python trong `tft-sim` làm nền nghiên cứu. Mỗi trận cố định phiên bản luật, hotfix, resolver chiến đấu và seed, ghi lại chuỗi hành động để tái hiện lỗi. Ưu tiên kiểm shop và pool chung, điều kiện mở khóa tướng, chi phí kinh tế, sát thương người chơi, trang bị và vị trí. Đây là các cơ chế có thể khiến cùng một bàn nên roll ở phiên bản này nhưng nên giữ tiền ở phiên bản khác.

M0 chạy đủ 32 lobby tổng hợp, tái lập replay 430 bước và đo khoảng 4.633–7.602 lobby/giờ trên một worker trong pilot ngắn. Đây là lý do tái sử dụng arena. Resolver giao tranh hiện được mô tả chủ yếu cho Set 17 và xác suất shop còn dùng xấp xỉ. Trước khi đánh giá chiến thuật Set 19, cần đối chiếu các chuyển trạng thái với replay cùng patch. Chỉ chuyển đoạn tính nóng sang Rust/C++ khi profiling chỉ ra nút thắt và hai bản cho kết quả tương đương trên cùng ca thử. [Kết quả M0](../tft-sim/results/fixed/m0-local-arena-20261209.json) · [Ma trận cơ chế cần xác minh](agents/set19-m0-fidelity.md)

## 2. Tách những gì game biết khỏi những gì người chơi thấy

Simulator giữ trạng thái đầy đủ để phân xử. Policy chỉ nhận quan sát của ghế đang chơi, lịch sử scout đã thấy, thời gian còn lại và danh sách thao tác hợp lệ. Mỗi trường quan sát có thời điểm và trạng thái thiếu dữ kiện. Ví dụ, thấy một đối thủ mua carry cách đây hai round là bằng chứng cũ có ích, nhưng chưa đủ để biết hiện tại họ còn giữ bao nhiêu bản.

Dùng cùng định dạng quan sát cho simulator, VOD và coach luyện tập. Gắn nguồn real/synthetic/unknown, chia tập theo trận và phiên bản patch. Chạy một phép thử chống rò: giữ nguyên toàn bộ lịch sử quan sát, đổi seed tương lai và thông tin đang ẩn. Với cùng trạng thái ngẫu nhiên của policy, quyết định tại thời điểm đó phải giữ nguyên. Bot mẫu hiện có dùng thông tin đặc quyền nên kết quả đấu với nó cần được ghi rõ. [Biên bản M0](agents/m0-resource-check.md)

## 3. Cho policy học flex qua kết quả cả trận

Giữ một bot luật cố định làm mốc. Khởi đầu bằng học bắt chước (behavior cloning) từ các hành động xác minh được. Đề xuất mô hình nhỏ có trí nhớ để giữ thông tin qua nhiều round, lọc hành động theo luật và ước lượng phân phối thứ hạng cuối trận. Chạy đối chứng với bản chỉ thấy trạng thái hiện tại để đo riêng giá trị của trí nhớ. Nếu VOD chỉ cho thấy kết quả, dùng mẫu đó để đánh giá trạng thái hoặc combat; nhãn hành động cần có thao tác quan sát được.

Tối ưu hạng cuối trận. Báo thêm hạng 7–8 ở thế xấu, top 1 ở thế đẹp, top 4 toàn tập và tỷ lệ hành động kịp thời. Khóa nhóm thế xấu/đẹp bằng thông tin trước quyết định. Ví dụ, ở cùng 32 vàng với một carry tạm đã lên hai sao, agent cần cân nhắc khác nhau khi còn 18 HP so với 68 HP. Tuy nhiên, nếu shop chỉ đổi một quân không liên quan, chiến thuật nên ổn định. Bài thử theo cặp kiểm độ nhạy; arena đo cái giá thực sự của mỗi lựa chọn, kể cả chi phí bán quân, chuyển đồ và mất lợi tức. [Bài thử flex hiện có](../tft-sim/tests/test_macro_flex_pairs.py)

## 4. Thử search trước khi mở rộng self-play

Ở quyết định tốn tài nguyên như roll sâu, lên cấp hay pivot, cho policy đề xuất ít phương án hợp lệ rồi mô phỏng nhiều diễn biến shop và đối thủ phù hợp với điều đã thấy. So với policy chọn trực tiếp trong cùng ngân sách thời gian. Khi chỉ còn đủ thời gian thực hiện một thao tác, luôn có nước hợp lệ sẵn từ policy. Chỉ giữ search ở nhóm quyết định mà lợi ích về thứ hạng bù được độ trễ p95/p99.

Khi simulator đạt yêu cầu, cho policy đấu một tập đối thủ gồm bot luật, các phiên bản policy trước và nhiều phong cách chơi. Giữ riêng đối thủ, seed và tình huống để thi. Sàng lọc bằng arena hiện có rồi thử một ứng viên trước bảy đối thủ với ghế luân phiên. Báo chênh hạng trung bình, khoảng tin cậy theo lobby và lỗi theo từng kiểu đối thủ. Cách tổ chức league của AlphaStar là tiền lệ cho việc học qua nhiều đối thủ. Áp dụng vào TFT vẫn là giả thuyết cần đo. [Nghiên cứu AlphaStar của DeepMind](https://deepmind.google/blog/alphastar-grandmaster-level-in-starcraft-ii-using-multi-agent-reinforcement-learning/)

## 5. Dùng GPU, gateway và vision ở nơi đo được lợi ích

- **CPU** chạy nhiều lobby độc lập và replay. **GPU** dùng cho huấn luyện policy và, nếu combat chiếm phần lớn thời gian, thử model dự đoán phân phối HP mất. Riot từng dùng mô hình dự đoán kết quả để tăng tốc học trong TFT. Với dự án này, cần đo cả tốc độ, sai lệch sát thương và số ca model làm đảo thứ tự hai nước đi. Kiểm tra lại trên trạng thái mới do policy tự tạo ra. [Nghiên cứu mô phỏng TFT của Riot](https://www.gdcvault.com/play/1028851/Machine-Learning-Simulating-Teamfight)
- **Vision và GPT Chat qua gateway** hỗ trợ trích trạng thái, đề xuất nhãn và tìm ca khó trong VOD. Kiểm thủ công một mẫu và đo số nhãn đúng mỗi giờ. Giữ đường ra quyết định local để mỗi nước đi có độ trễ đo được và có thể chạy lại khi gateway hoặc hạn mức thay đổi. So sánh LLM như một policy đối chứng nếu đo được cùng ngân sách thông tin và thời gian.
- **Drive** giữ VOD, checkpoint và archive; **Git** giữ schema, fixture dẫn xuất, manifest, checksum, mã và báo cáo. Seat phát triển phụ trách các phần độc lập. Tính chi phí học bằng lobby/giờ, GPU-giờ và mức tăng thứ hạng mỗi vòng thử. [Bằng chứng tái lập từ Git và Drive](agents/set19-m0-fidelity.md)

## 6. Điều kiện để đầu tư tiếp và đưa ra coach

| Quyết định | Bằng chứng cần có |
|---|---|
| Tăng ngân sách huấn luyện | Policy vượt baseline cùng thông tin và deadline trên lobby chưa dùng để học. Kiểm riêng nguy cơ tụt hạng 7–8 ở thế khó. |
| Tuyên bố sức chơi cao | Có đối chứng trong môi trường được phép với người chơi mạnh, cùng patch, cùng thông tin và giới hạn thao tác; báo số trận, tập đối thủ và độ bất định. |
| Xây coach | Chọn đúng phiên bản policy đã kiểm chứng. Đo từ lúc trạng thái đổi đến khi lời khuyên hiện, tỷ lệ lời khuyên đến kịp và số lần hiển thị nước đã lỗi thời. Ưu tiên simulator luyện tập và replay theo phạm vi sản phẩm được phép. [Chính sách TFT của Riot](https://developer.riotgames.com/docs/tft#game-policy_general-teamfight-tactics-policy) |

**Ưu tiên đầu tư tiếp theo** là làm đúng một chuỗi ra quyết định có thể kiểm chứng: xác minh shop/pool và kinh tế theo patch → dựng thế roll/giữ/pivot → cho policy và baseline đấu cùng điều kiện → đo chênh thứ hạng. Chuỗi này sẽ cho biết nên dành vòng phát triển kế tiếp cho dữ liệu, simulator hay thuật toán học. [Roadmap và phân công](superpowers/plans/2026-12-08-tft-coach-roadmap.md)
