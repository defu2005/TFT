# Nhật ký quyết định kỹ thuật

## 2026-12-08 · TFT Coach realtime và AI chiến thuật

Product Owner xác nhận hai đích: tư vấn nhanh nhất có thể trong trận và phát triển AI chơi TFT mạnh. Roadmap đề xuất đo độ trễ từ thay đổi màn hình tới lời khuyên hiển thị cùng chất lượng nước đi, dùng chung biểu diễn trạng thái/hành động giữa coach live và đánh giá offline. Thay phạm vi roadmap ngày 08/12 vốn lấy tư vấn kinh tế làm trọng tâm 90 ngày. Kinh tế vẫn là bài thử đầu tiên. [Roadmap và cách kiểm chứng](superpowers/plans/2026-12-08-tft-coach-roadmap.md).

## 2026-12-08 · AI tự chơi trước, coach sau

Theo chỉ đạo mới của Product Owner, mục này thay quyết định “TFT Coach realtime và AI chiến thuật” ở trên về thứ tự phát triển. Ưu tiên xây agent tự chơi trọn trận, hướng tới vượt người chơi mạnh nhất, đo sức chơi trong môi trường đánh giá độc lập rồi dùng quyết định của cùng policy cho coach realtime. Cách này cho phép kiểm chứng năng lực chiến thuật trước khi đầu tư vào giao diện. [Roadmap và các mốc đánh giá](superpowers/plans/2026-12-08-tft-coach-roadmap.md).

## 2026-12-08 · Đánh giá flex và phát triển song song

Bổ sung quyết định AI tự chơi trước: đo hạng tổng thể, khả năng cứu hạng ở thế xấu và chuyển lợi thế ở thế đẹp. Tái sử dụng arena tám ghế và clone, kiểm chứng Set 19 trước khi suy rộng kết quả. Chia nhóm mô phỏng, policy, dữ liệu, đánh giá, huấn luyện và audit độc lập. Đề xuất thử search và league theo từng mốc sau khi đo tốc độ và độ sát thực tế của sim. [Cơ sở, đối chứng và ETA](superpowers/plans/2026-12-08-tft-coach-roadmap.md).

## 2026-12-09 · Bổ sung GPT Chat thường vào phân bổ nguồn lực

Theo xác nhận của Product Owner, B3 dùng ChatGPT Web qua gpt-web-gateway cho nhãn nháp trên VOD; P1 kiểm chất lượng. Theo dõi công suất thực tế của gateway riêng để dự toán tốc độ tạo dữ liệu. [Kế hoạch](superpowers/plans/2026-12-08-tft-coach-roadmap.md) · [Runbook gateway](../HANDOFF.md).

## 2026-12-09 · Lựa chọn nền công nghệ cho TFT AI

Ưu tiên arena có thể tái lập, quan sát riêng từng ghế và benchmark thứ hạng trên thế khó/dễ trước khi tăng compute. Đề xuất thử policy có trí nhớ, search có ngân sách và league self-play theo từng phép đối chứng. Viết lại simulator hoặc đưa LLM vào mỗi nước đi sẽ được cân nhắc khi profiling và đối chứng có bằng chứng tương ứng. [Định hướng, lý do và điều kiện đánh giá](technology-direction.md).

## 2026-12-09 · Quyền ghi định hướng công nghệ

Theo Product Owner, quyền ghi `docs/technology-direction.md` thuộc riêng Chief Architect kiêm Orchestrator để định hướng công nghệ có một đầu mối chịu trách nhiệm. Các workstream gửi đề xuất qua review. [Quy tắc sở hữu](agents/ownership.md) · [Định hướng](technology-direction.md).

## 2026-12-09 · Nghiệm thu mỗi giai đoạn

Product Owner yêu cầu orchestrator báo nghiệm thu từng giai đoạn theo kế hoạch. Mỗi kết luận phải gắn với chỉ tiêu khóa trước, kết quả đo, audit độc lập và quyết định có chuyển mốc. [Kế hoạch và mẫu báo cáo](superpowers/plans/2026-12-08-tft-coach-roadmap.md).

## 2026-12-09 · Đích thao tác là giao diện Riot test/PBE

Theo PO, dùng chung mô tả click/drag/scout, hiệu chuẩn từng build từ ảnh và kiểm hậu điều kiện ở lần quan sát kế tiếp. Bước đầu xuất gesture theo layout trong replay. Quyền gửi input thật và độ tương thích live cần xác minh riêng. [CLI](../tools/windows-coach/client_gesture.py) · [Roadmap](superpowers/plans/2026-12-08-tft-coach-roadmap.md).

## 2026-12-09 · Teacher ban đầu và layout dùng chung

Theo PO, dùng LLM mạnh làm teacher trước khi hiệu chỉnh với tuyển thủ. Ưu tiên tái sử dụng layout đã kiểm trên PBE, chỉ chỉnh các điểm neo sai trong môi trường đích. [Roadmap](superpowers/plans/2026-12-08-tft-coach-roadmap.md).

## 2026-12-09 · Teacher nhận diễn biến trận đến thời điểm quyết định

Theo PO, dùng chuỗi quan sát của một ghế; snapshot đơn làm đối chứng. Lý do là hai bàn có cùng HP/vàng nhưng khác lịch sử ổn định hoặc mất máu có thể cần nước khác nhau. [Bộ dựng prompt](../tft-sim/src/tft_sim/teacher_context.py) · [Pilot tổng hợp](../tft-sim/results/fixed/m1-teacher-history-pilot.json).

## 2026-12-09 · Đo tác dụng của lịch sử trận với teacher

Dùng cùng model và cùng mốc cho hai nhánh. Chỉ gửi quan sát của ghế POV đến thời điểm quyết định. Tách nhãn đối chiếu khỏi prompt. Lưu phản hồi đã kiểm theo SHA-256 của phiên bản runner, model và prompt ở ngoài Git, cho phép phát lại bằng `--cache-only`. Khi đo dao động phải dùng thư mục cache mới. Giữ snapshot làm đối chứng vì lần đổi lệnh ở 5-2 chưa lặp lại ổn định. [Runner](../tft-sim/scripts/teacher_vod_compare.py) · [Kết quả và bàn giao](handoffs/m1-interaction-contract.md).

## 2026-12-09 · Teacher v2 giải thích quyết định và dẫn dữ kiện

Thay mặc định của pilot v1 bằng [prompt v2](../tft-sim/src/tft_sim/teacher_context.py). Bổ sung shop, số quân trên sân và ghế, hệ, số quân mang đồ, thời gian và số người còn sống ở chín mốc. Cho mua theo ô và đưa quân vào sân để tránh ép teacher chọn giữ vàng khi còn ô trống. Yêu cầu nêu lý do so với phương án khác, rủi ro, kế hoạch và điều kiện dừng, điều kiện đổi ý, dữ liệu thiếu và độ tin cậy tự đánh giá. Kiểm giá trị và mốc trích dẫn trước khi lưu và khi đọc cache. V1 chỉ dùng phát lại. [Dữ liệu](../manifests/evidence/m1-teacher-robin-rich.json) · [18 quyết định](../tft-sim/results/fixed/m1-teacher-robin-rich-ab.json) · [Kiểm thử](../tft-sim/tests/test_teacher_context.py).

## 2026-12-09 · Đối chiếu hành động streamer với trạng thái sát thao tác

Tách [kiểm tra điều kiện](../tft-sim/src/tft_sim/vod_legality.py) khỏi bộ chọn hành động của teacher. Một nước khác khuyến nghị có thể hợp lệ. Khi thấy xung đột, đối chiếu giá, HUD cùng góc nhìn, biến động trung gian và kết quả ngay sau thao tác. Một lần bấm bị từ chối khác với một hành động thành công nhưng sai với mô hình luật. Giữ giả thuyết mục tiêu, cách giải thích khác và bằng chứng cần kiểm tra riêng. Không dùng dữ liệu hậu kiểm làm đầu vào teacher hay tự động duyệt nhãn huấn luyện. [CLI](../tft-sim/scripts/vod_action_audit.py) · [Báo cáo](../tft-sim/results/fixed/m1-robin-action-audit.json) · [Kiểm thử](../tft-sim/tests/test_vod_legality.py).

## 2026-12-09 · Phân biệt nhặt thưởng và bán quân trên VOD

[Hậu kiểm](../tft-sim/src/tft_sim/vod_legality.py) dùng dấu hiệu quả cầu biến mất khi linh thú tiếp cận, thay đổi ghế, con trỏ và vàng rơi. Giới hạn 1 giây cho chuyển tiếp và 2 giây cho vàng tăng trễ là giả định phân tích. Không suy nguồn chỉ từ vàng hoặc hiệu ứng đồng xu. Chỉ dùng số vàng HUD trước thao tác để kiểm điều kiện. [Mẫu](../manifests/evidence/m1-robin-action-windows.json) · [Kiểm thử](../tft-sim/tests/test_vod_legality.py).

## 2026-12-09 · Phê duyệt kiến trúc và thử ranh giới policy

PO duyệt [kiến trúc](technology-direction.md) và [lịch song song](superpowers/plans/2026-12-08-tft-coach-roadmap.md). Lịch này thay thứ tự khởi động 2A–2C trước đây. Giữ điều kiện nghiệm thu M1–M5. Ưu tiên kiểm luật và split, sau đó đo từng thay đổi bằng đối chứng. Tách vai Teacher và Critic, đánh giá phương án thay thế, huấn luyện policy phân tầng có trí nhớ và đo rủi ro theo hạng. Chỉ tăng compute khi đã chứng minh lợi ích.

[Adapter pilot](../tft-sim/src/tft_sim/public_policy.py) dựng ứng viên từ dữ liệu công khai vì mask mua của TFT_GOAT d5358e94 đọc số bản còn trong pool. Kiểm mask thật sau khi policy trả lời. Ghi riêng từ chối trước khi chuyển PASS, dừng nếu không có PASS. Dùng RNG policy độc lập, trí nhớ mới theo ghế và trận. Giữ runner cũ cho benchmark chẩn đoán. Ranh giới API cùng process chưa cách ly mã không tin cậy. [Test](../tft-sim/tests/test_public_policy.py) · [Pilot](../tft-sim/results/fixed/m1-public-policy-pilot.json).

## 2026-12-09 · Điều phối worker và kiểm soát nguồn dữ liệu M1

Theo PO, OmniRoute dùng nguồn sopen qua các combo tft-sopen-coder, tft-sopen-architect, tft-sopen-vision và tft-sopen-fast theo nhiệm vụ. Chỉ dùng đường sopen-lan của cùng nguồn khi kiểm được kết nối. Nếu cả hai lỗi, báo lỗi nguồn và dùng công việc độc lập đã được phân cho GPT Web. Astra giữ vai trò điều phối. GPT Web gửi extra_high theo mặc định. Critic dùng phiên hội thoại mới, kiểm mức thực tế và đối chiếu dữ kiện trước khi lưu cache riêng. [Client](../tools/swarm-factory/web_gateway_client.py) · [Critic](../tft-sim/scripts/teacher_critic.py) · [Thử nghiệm](../tft-sim/results/fixed/m1-robin-web-critic.json).

Policy hồi quy khởi tạo callable theo ghế và trận. Lưu lại API cũ cho hàm stateless. Siết nhóm dữ liệu theo trận, nguồn và checksum. Dữ liệu đã xem hoặc chưa rõ hotfix được đánh dấu trong [ledger](../manifests/evidence/m1-split-policy.json). B1 đã đối chiếu [sáu ruleset](agents/m1-set19-rule-reconciliation.md). Cần đối chiếu replay cùng bản để xác nhận pool, unlock và chi phí thực tế.

### 2026-12-09 — M1 GPT policy distillation pilot
Compare demonstration-only supervision with a 50/50 mixture of demonstration and ranked GPT Extra High action targets. Keep architecture, public information, training budget, execution and opponents fixed. Prefer this comparison over scaling self-play immediately because it isolates the marginal value of teacher labels. Use synthetic demonstrations while observed Robin actions lack training approval. [Protocol](superpowers/plans/2026-12-08-tft-coach-roadmap.md) · [Runner](../tft-sim/scripts/distill_macro_pilot.py).

### 2026-12-09 — Direct GPT supervision versus mixed labels
Add a third arm with teacher weight 1.0 to isolate how much of the cached ranking a student can learn. Keep demonstration-only and 50/50 controls, features, initialization, training states and updates fixed. Report top-choice agreement on training inputs separately from placement on new paired seeds 748000–748023. This experiment measures the effect of the supervision objective under synthetic rules. [Runner](../tft-sim/scripts/distill_macro_pilot.py) · [Results](../tft-sim/results/fixed/m1-distill-direct.json).

### 2026-12-09 — Bản vá inventory trên engine đang ghim
Áp bản vá có phiên bản vào TFT_GOAT d5358e94 qua cloud_setup; dùng cùng đường mua/ghép của arena. Giữ đồ hoàn chỉnh tràn ở kho riêng với linh kiện, bảo toàn cả slot không rõ ID từ trạng thái cũ. Trong pilot, ưu tiên đồ trên bàn trước khi tràn; thứ tự này còn cần bằng chứng đúng patch. [Patch](../tft-sim/patches/tft-goat-inventory.patch) · [Regression](../tft-sim/tests/test_star_up_inventory.py).

### 2026-12-09 — Shop Set 19.1 có tier và giá mua riêng
Dùng fixture shop riêng đọc lexicon ghim checksum, gán cost theo giá giao dịch và shop_tier theo tier của tướng. Pool dùng shop_tier; dữ liệu các set cũ mặc định về cost. Dùng fixture để kiểm giao dịch độc lập với combat, unlock và odds. [Loader](../tft-sim/src/tft_sim/set19_shop.py) · [Test](../tft-sim/tests/test_set19_shop.py).

### 2026-12-09 — Pipeline distillation từ GPT gateway
Tách tập theo seed lobby trước khi thu mẫu; lưu cache Teacher Extra High theo hash prompt từng lobby để tiếp tục sau lỗi và chạy offline. So ba mức trọng số teacher bằng checkpoint được nạp lại, báo riêng độ khớp teacher trên validation và thứ hạng arena. [CLI](../tft-sim/scripts/gateway_distillation.py) · [Hướng dẫn](../tft-sim/README.md).

### 2026-12-09 — Kiểm tra giao dịch mua qua replay HUD
Bước đầu dùng trace một ghế đã đánh dấu, đối chiếu shop ngay trước khi lập gesture và chỉ xác nhận qua ô trống, vàng, tổng số bản tướng sau thao tác. Đếm bản tương đương một sao để bao gồm trường hợp ghép ngay. Khi các dấu hiệu chưa đủ, giữ kết quả chưa xác nhận. [Replay](../tools/windows-coach/purchase_replay.py) · [Test](../tools/windows-coach/test_purchase_replay.py).

### 2026-12-09 — Student đầu tiên gọi công cụ trong arena
Dùng MLP chấm các lệnh pass, reroll, XP, buy(slot, unit) và field(bench slot, unit) từ trạng thái công khai. Kiểm lại mục tiêu, dịch click/drag của layout mô phỏng thành hành động, rồi đối chiếu trạng thái sau env.step. Lõi và lựa chọn cưỡng bức đi qua script. Dùng bot tempo tạo 1.660 mẫu cùng 12 mẫu GPT Extra High. Bản thêm đặc trưng kinh tế đạt hạng 4,75 so với 7,50 cho bản đầu trên cùng tám seed mới trước bảy bot tempo; cả hai chưa tự chọn reroll. Chưa có chấm trên VOD hoặc PBE. [Runner](../tft-sim/scripts/tool_student.py) · [Kiểm mục tiêu cũ](../tft-sim/tests/test_tool_student.py).

### 2026-12-09 — Goal PBE và checkpoint ghép kỹ năng
PO chốt nghiệm thu cuối là checkpoint tự chơi trọn trận trên client PBE trong phạm vi Riot cho phép. Lưu build, checkpoint, lobby, log HUD → quyết định → thao tác → kết quả và mọi can thiệp. PO xác nhận có quyền và sẽ gửi phạm vi. Metadata máy hiện thấy bản live; chưa xác nhận cài đặt PBE.
Mốc trung gian dùng policy tuyến tính học bắt chước trên 64 seed fixture. Trên 24 seed giữ riêng với đủ lựa chọn, policy roll rồi mua bản hoàn tất cặp, 24/24 giao dịch xác nhận; kiểm giữ/XP đạt 48/48. Router chọn kỹ năng khi có cặp và shop đã có bản mua được, hoặc máu thấp và còn ngân sách. Router là quy tắc viết tay; đầu ra là lệnh từ weight. Trong 8 lobby tổng hợp riêng, bản ghép hạng 1 ở cả tám nhưng không tự roll. Kết quả chuỗi roll chỉ được nghiệm thu ở fixture. [Skill](../tft-sim/scripts/roll_tool_skill.py) · [Runner](../tft-sim/scripts/combined_tool_student.py).

### 2026-12-09 — Nối observation HUD vào bộ kiểm giao dịch
purchase_replay nhận trực tiếp tft.runtime.observation.v1 qua runtime_frames. Ô chưa đọc được được bỏ khỏi bản đồ; chỉ kind=empty mới biểu diễn ô trống. Bằng chứng inventory/layout phải cùng frame, PTS và time base, context phải là planning trên bàn người chơi. Kiểm thực tế bằng hai frame 1080p đã ghim SHA trong báo cáo M0: tại 4s không phát hiện HUD; tại 8s nhận đúng 52 vàng, cấp 10, Kayn ô 3 giá 1. Ảnh hiển thị đủ năm quân, OCR chỉ đọc được một tên. Phát lại cả hai qua adapter cho replan, chưa có xác nhận mua hoặc dữ liệu bench/board đồng bộ. [Adapter](../tools/windows-coach/purchase_replay.py) · [Ảnh và hash tham chiếu](agents/set19-m0-fidelity.md).

### 2026-12-09 — Lecture des titres de shop Set 19
CLI HUD dùng catalog do profile chọn và gắn đúng set. Khi vàng, cấp và ít nhất một quân đã nhận diện, thử lại ô chưa rõ bằng hai biến thể grayscale; yêu cầu tên khớp roster, hai lần đọc cùng tên và đủ confidence. Không suy giá từ tier. Trên frame W26 8s dùng để phát triển, số tên đúng tăng từ 1/5 lên 3/5 (Kayn 1, Yorick 4, Ziggs giá chưa rõ). Ở 4s vẫn trả unknown. Đây là kiểm tra ca cụ thể; độ chính xác trên lobby độc lập chưa đo. [Bộ đọc](../packages/hud-ocr/tft_hud_ocr/hud_ocr.py) · [Ảnh đối chiếu](agents/set19-m0-fidelity.md).

### 2026-12-09 — Kiểm số bản qua lần mua và ghép sao
Bộ kiểm giao dịch có thể nhận roster đồng bộ của bàn mình, đếm bản theo sao và theo dõi đúng quân kể cả khi ô shop trống sau mua. Ô che hoặc danh tính thiếu khiến tổng chưa xác minh; sao chưa rõ của quân khác không làm mất bằng chứng cho mục tiêu đã xác định. Sửa producer runtime để chuyển timeBase thực của context cùng PTS/frame đến consumer. Kiểm trên hợp đồng HUD và roster tổng hợp. Chưa nghiệm thu nhận diện roster tự động trên client. [Bộ kiểm](../tools/windows-coach/purchase_replay.py).

### 2026-12-09 — Kiểm nhận diện tướng bằng crop trên bàn từ nhiều VOD
Chạy descriptor icon hiện có lên crop thân tướng được định vị sẵn trong ba batch W24–26. Kiểm SHA-256 ảnh, chia theo video gốc, loại hash trùng giữa tham chiếu và kiểm tra. Trên 428 crop, 182 có nhãn tên ứng viên; chỉ 20 có lớp tương ứng trong tập tham chiếu và nearest-neighbour khớp 0/182. Nhãn từ phân tích VOD chưa xác minh; đây là phép thử chọn kỹ thuật, không phải kết quả detector có ground truth. Không nối dự đoán này vào quyết định mua. [Phép thử](../packages/local-vision/scripts/benchmark_board_crops.py).

### 2026-12-09 — Nhận biết thanh máu trên bench ở cửa sổ giao dịch thật
Bộ đọc crop theo layout trả các ô có chuỗi pixel thanh máu trên ít nhất hai hàng liền kề. Kết quả là bằng chứng hiện diện, không suy ra danh tính, sao hay ô trống. Đối chiếu clip Robin x_6RT4-gby0 (1280×720), đường nhìn bench first_x=.213, spacing=.063, top=.63, bottom=.74. 102s: OCR thấy Senna giá 3 ở ô shop thứ ba và 5 vàng; 103s: 2 vàng, OCR chưa đọc được ô đó. Kiểm mắt thấy bench tăng 3→4 quân. Detector trả ô zero-based [0,1,8]→[0,3,4,8]. Cửa sổ 10 fps có hai mẫu chỉ thấy ô 8 trước khi ba thanh xuất hiện, nên không thể tự gán một ô mới cho Senna. Còn cần dữ liệu độc lập cho layout khác. [Bộ đọc](../packages/local-vision/tft_local_vision/bench_bars.py) · [Giao dịch đối chiếu](../manifests/evidence/m1-robin-action-windows.json).

### 2026-12-09 — Đọc bảng thông tin quân Set 19
Thêm --unit-panel cho CLI ảnh/video/full window. Dùng thanh HP trong panel làm mốc và hai lần OCR tên khớp catalog. Đọc glyph sao đơn màu đồng, đôi màu bạc trên bố cục đã kiểm. Khi panel không rõ trả unknown. So sáu frame 1080p có panel đọc được bằng mắt: đúng Olaf 1, Aphelios 1, Yorick 1, Aurora 1, Mel 2; bỏ qua Gwen. Đây là tập phát triển; nội dung panel chưa chứng minh slot hay chủ sở hữu. Chỉ dùng để quan sát, chưa gán vào bench tự động. [Bộ đọc](../packages/hud-ocr/tft_hud_ocr/unit_panel.py).

### 2026-12-09 — Chạy checkpoint trên replay trước khi gửi thao tác
Dùng cùng encoder, bộ lọc lệnh và trọng số như trong arena. Adapter chỉ đề xuất trên frame có dữ liệu bàn/ghế đầy đủ cùng timestamp, shop và kinh tế đọc được, có xác nhận các nút planning tiêu chuẩn và không có hộp chọn. Lệnh field giữ vị trí ghế vật lý kể cả khi giữa các quân có ô trống. Trace thực real-hud-trace.json gồm hai frame, cho 0 đề xuất vì còn thiếu thông tin; fixture xác nhận có đề xuất khi đủ dữ liệu và bỏ qua roster cũ. [Adapter](../tft-sim/scripts/replay_tool_student.py) · [Kiểm thử](../tft-sim/tests/test_replay_tool_student.py).
### 2026-12-09 — Đọc danh tính khi quyết định phụ thuộc đôi tướng
Trên frame Robin 100 s (2-2), đủ 4/4 quân, 3 quân ghế, 5 vàng và 5 ô shop đọc được. Chạy checkpoint với cùng kinh tế và số quân, thay riêng danh tính một đôi một sao trong đầu vào giả định. Đôi ngoài shop trả pass, đôi Senna trả mua ô 3, Camille ô 2, Varus ô 5, Yunara ô 1. Các phép thay này chẩn đoán độ nhạy, không phải nhãn cho quân trong video. Trên năm frame thỏa điều kiện bàn đầy, giá roll chuẩn, bench còn chỗ, khoảng bao trên các đặc trưng chưa quan sát không xác định được một nước duy nhất. Chọn thêm thao tác inspect-unit chuột phải trên quân có vị trí quan sát được để lấy panel tên/sao cho bước kế tiếp. Kiểm thử offline tại frame 100 s tạo đúng cặp sự kiện trên tâm quân; chưa xác nhận panel trong client. [Phân tích](../tft-sim/scripts/bound_hud_actions.py) · [Layout đã đối chiếu](../manifests/evidence/m1-robin-inspect-layout.json) · [Planner](../tools/windows-coach/client_gesture.py).

### 2026-12-09 — Tạo mục tiêu inspect trực tiếp từ ảnh HUD
Với layout Robin 16:9 và ảnh planning đang nhìn bàn mình, định vị thanh máu xanh có kích thước tương ứng quân qua nhiều hàng pixel. Chiếu tâm xuống thân quân rồi ghép duy nhất qua hai ảnh kế tiếp; bench còn yêu cầu khớp cùng ô. Tại 100 s và 106 s, quan sát thủ công thấy 7 và 9 quân; khoảng cách lớn nhất từ điểm đề xuất đến tâm đánh dấu lần lượt khoảng 19 và 21 px tại 1280×720. Chuỗi 12 ảnh dày cho 74 lượt ghép qua 11 cặp, đã lập được lệnh inspect offline. Đây là bằng chứng định vị, chưa đo tỷ lệ panel mở đúng. Mục tiêu theo thanh máu có thể mất hoặc dương tính giả khi quân di chuyển. [Bộ đọc](../packages/local-vision/tft_local_vision/inspection_layout.py) · [Kiểm thử](../packages/local-vision/tests/test_inspection_layout.py).

### 2026-12-09 — Truyền kết quả inspect từ HUD sang runtime
Bộ đọc gắn timestamp theo đồng hồ đơn điệu cho phiên capture Windows và theo timeline đầu ra đã lấy mẫu cho video. Schema nhận trường selectedUnit tùy chọn cùng timeBase của context. Có thể nối stdout của hud-reader.py vào node scripts/hud-runtime-stream.js; context để trống cho đến khi có bằng chứng planning/self cùng thời điểm. Chạy CLI qua Tesseract trong WSL trên ảnh VOD Robin (chunk_01_f03_t008s), nhận Olaf 1 sao với titleBox và bản ghi hợp lệ theo schema Draft 2020-12. Kiểm riêng bản ghi giả lập capture Windows không có client và context đồng bộ; 28 test hudPlayback đạt. Chưa xác định Olaf thuộc vị trí nào trên bàn. [Bộ đọc](../scripts/hud-reader.py) · [Luồng runtime](../scripts/hud-runtime-stream.js) · [Schema](../schemas/tft.runtime.observation.v1.schema.json).

### 2026-12-09 — Đối chiếu thời điểm mở panel với viền sáng trên quân
Video Robin clip_mid60s.mp4 (SHA-256 9cff6624ff13426f6151ba7b1f067ee17926add3baa3ba40b88938bc726f32d7). Lấy 30 mẫu/giây từ giây 5. Ảnh 001 chưa có panel, ảnh 006 và 007 OCR cùng thấy Olaf; số sao chưa đọc đủ ở hai ảnh này. So ảnh 001 với 006 cho đúng một mục tiêu đã ghép thanh máu có tỷ lệ pixel viền xanh tăng hơn 3,5 điểm phần trăm. Vị trí (1104,663) ở ảnh 1920×1080, mức tăng 5,35 điểm phần trăm. Kiểm bằng mắt thấy quân trên bàn sáng viền khi con trỏ đi qua, rồi panel mở. Khi panel đã mở và chuột di chuyển, cặp ảnh 006–007 không cho gán mới. Đây là ứng viên thị giác từ một lần mở; ngưỡng chọn trên đoạn phát triển, thiếu telemetry click và điều kiện xác nhận panel trên client. [Bộ đối chiếu](../packages/local-vision/tft_local_vision/inspection_evidence.py) · [Kiểm thử](../packages/local-vision/tests/test_inspection_evidence.py).

### 2026-12-09 — Gắn log tọa độ inspect với panel của bàn thử local
Canvas của kịch bản match nhận cặp nhấn/thả chuột phải, lưu tọa độ ở target của intent và kiểm lại slot, revision, deadline. Thử qua sự kiện Tk trên Windows ở P1 (114,120), P5 (272,187), B1 (114,365); OCR từ ảnh panel đã render nhận đúng 3/3 tên ô và 2/3 mã quân nguyên văn (Spark-0 bị đọc thành Spark-O). Khi roll giữa nhấn và thả, intent bị từ chối stale. Thử nghiệm đo vòng thao tác trong app fixture; kết quả không chứng minh đường gửi chuột cho Riot. [Bàn thử](../tools/windows-coach/player_table.py) · [Kiểm thử](../tools/windows-coach/test_player_sim.py).

### 2026-12-09 — Student HUD học trên trạng thái do chính nó đi tới
Giữ bản học bổ sung làm ứng viên cho arena. Teacher là checkpoint combined cố định, student chỉ dùng kinh tế, số quân và giá shop. Sau 2.889 nhãn ban đầu, ba vòng rollout thu thêm 2.372 nhãn dùng được; bỏ 304 nhãn ngoài tập nước student biểu diễn được. Trên 8 seed mới, student đầu hạng trung bình 5,25; bản học bổ sung 1,125; teacher 1,0. Mức đồng ý theo nước giảm từ 894 xuống 863 trên 954 quyết định. Hai student cùng khớp 0/7 nước gắn nhãn từ một VOD. Lựa chọn bắt buộc ngoài bộ công cụ vẫn dùng script; chưa có cơ sở triển khai thi đấu. Đã nạp lại hai checkpoint và tái lập thứ hạng ở seed 956003. [Pipeline](../tft-sim/scripts/distill_hud_student.py) · [Báo cáo theo seed](../tft-sim/results/fixed/hud-count-student-pilot.json).

Bổ sung tùy chọn --shop-controls đọc XP và giá roll từ ảnh HUD Set 19 16:9. Trên clip Robin ở 100, 102, 106 s, đọc 2/10 XP cả ba lần. Giá roll đọc được 2 ở hai ảnh đầu, trả unknown ở ảnh cuối. [OCR](../packages/hud-ocr/tft_hud_ocr/shop_controls.py).

### 2026-12-09 — Từ ảnh VOD gốc tới quyết định student
Dùng nhận diện huy hiệu HP mở rộng, OCR shop/XP và các tâm thanh máu trên ảnh planning Robin. CLI kiểm SHA-256 để ghép đúng OCR với ảnh, dùng chung encoder với pipeline train. Ở 100 s tự đọc HP 100, 5 vàng, cấp 4, XP 2/10, 4 ứng viên trên bàn, 3 ở bench; checkpoint chọn mua ô 1 (Yunara). Ở 102 s HP chưa đọc chắc; vét đủ 100 giá trị HP dương vẫn chỉ ra ô 1. Streamer mua Senna ô 3. Ở 103 s thiếu offer và pipeline bỏ qua. Phạm vi là frame do người đánh giá chọn đúng self-planning; số quân dựa trên thanh máu, chưa có xác nhận đầy đủ cho mọi bố cục. [CLI](../tft-sim/scripts/propose_hud_image.py) · [Bộ đọc HP](../packages/hud-ocr/tft_hud_ocr/player_hp.py).

### 2026-12-09 — Tiếp tục suy luận khi shop có ô đã bán
Kênh shop-controls chỉ đánh dấu empty cho ô chưa nhận dạng có nền tối, viền trong và họa tiết giữa phù hợp ảnh shop trống. Ảnh tối đều hoặc bị che vẫn unknown. Checkpoint dùng mặt nạ mua theo giá từng offer và bỏ ô trống khỏi danh sách lệnh. Trên clip Robin 103 s, ô 3 được quan sát trống; model chọn mua ô 1 với mọi HP từ 1 đến 100. Ở 106 s, thấy hai ô trống nhưng các trường kinh tế chưa đủ. Kiểm mắt thêm 12 ảnh từ bộ unit-info (mỗi ảnh thứ 12 theo paths.json): phát hiện 4/6 ô trống nhìn thấy, không thấy báo nhầm ô có tướng hoặc màn che; hai ô còn lại thuộc ảnh có nhiễu hoặc layout dịch ngang. Đây là kiểm tra trên tập nhỏ. [Bộ đọc](../packages/hud-ocr/tft_hud_ocr/shop_controls.py) · [Checkpoint inference](../tft-sim/scripts/propose_hud_image.py).

### 2026-12-09 — Lập click mua từ hai lần suy luận liền nhau
Trên clip tự quan sát trong planning đã đánh dấu, chạy lại checkpoint trên mỗi ảnh và chỉ lập click khi đề xuất mua, offer, kinh tế, số quân và độ phân giải còn khớp. Lấy tọa độ từ vùng tên shop trong profile Set 19. Với 12 ảnh Robin liên tiếp (10 mẫu/s), 11 cặp cho 2 kế hoạch mua Yunara ô 1 ở (417,706), 5 lần bỏ qua kế hoạch trùng, 2 lần yêu cầu quyết định lại và 2 cặp không có quyết định mua từ ảnh trước. Hai ảnh 100 và 103 s đều đề xuất mua ô 1 nhưng so HUD phát hiện slot 3 đã bán và vàng đã đổi, trả replan. Mọi thao tác trong phép thử đều dry-run; chưa xác nhận input hoặc mua thành công trên client. [Luồng replay](../tft-sim/scripts/replay_hud_purchase.py) · [Test](../tft-sim/tests/test_replay_hud_purchase.py).

### 2026-12-09 — Đối chiếu giao dịch trên HUD sau đề xuất mua
Giữ một đề xuất mua đang chờ trong luồng replay. Đối chiếu các frame liên tiếp: chỉ ghi nhận dấu hiệu mua khi đúng một ô có tướng chuyển sang trống, các ô khác giữ nguyên và số vàng giảm đúng giá. Không dùng kết quả đó để xác nhận quân đã vào đội hình hoặc chuột đã được gửi. Kiểm chuỗi Robin 12 ảnh: đề xuất ô 1 ở frame 2, frame 8 thấy Senna ô 3 biến mất và vàng 5→2; đề xuất kế tiếp mất bằng chứng ở frame 12. [Bộ đối chiếu](../tft-sim/scripts/replay_hud_purchase.py) · [Kiểm thử](../tft-sim/tests/test_replay_hud_purchase.py).

### 2026-12-09 — Kiểm tra roll và mua XP trên HUD
Luồng replay lập click control khi checkpoint chọn cùng nước qua hai frame và đọc được giá hiển thị (roll 2, XP 4 trên profile hiện tại). Với clip Robin mid60s lấy 4 mẫu/s, frame 9→10 có 6→4 vàng, cùng level 8 và XP 0; shop đổi ít nhất ba offer quan sát được. So với giả thuyết roll, checker trả matches_proposal. Đây là kiểm tra hậu quả trên dữ liệu streamer; chưa ghi nhận checkpoint chọn roll tại frame đó. Mua XP cần mức vàng giảm đúng giá, shop giữ nguyên, XP hoặc cấp tăng khớp, gồm cả XP dư sau lên cấp; đã kiểm bằng fixture. [Replay](../tft-sim/scripts/replay_hud_purchase.py) · [Test](../tft-sim/tests/test_replay_hud_purchase.py).

### 2026-12-09 — Capture Windows theo đúng HWND và PID
Phát hiện lỗi thật: backend PrintWindow tạo ảnh rồi ném AttributeError khi dọn PyCDC.Detach trên pywin32 của máy thử. Chuyển sang DC tương thích, GetDIBits top-down và giải phóng handle GDI tường minh. Thêm --window-handle; khi tự tìm yêu cầu đúng một tên cửa sổ phù hợp, giữ HWND và PID suốt phiên. Kiểm trên Windows với cửa sổ Tk: ảnh đúng màu, ẩn thì mất ảnh, mở lại có ảnh, hủy cửa sổ thì không tự chuyển sang cửa sổ khác. Hiển thị ảnh Robin 100 s trong cửa sổ local, chụp 32 lần; ảnh cuối trùng toàn bộ pixel 1280×720 với ảnh nguồn. OCR qua WSL đọc HP 100 và checkpoint đề xuất mua ô 1 từ ảnh chụp. Chưa kiểm render GPU của client Riot hoặc chạy PBE. [Capture](../scripts/hud-reader.py) · [Test Windows](../scripts/test_hud_window_capture.py).

### 2026-12-09 — Chạy checkpoint trực tiếp trên ảnh từ cửa sổ Windows
Thêm CLI window-student.py nhận HWND, checkpoint, số mẫu và --self-planning do người vận hành xác định. Worker OCR giữ reader qua nhiều frame; dùng Python native hoặc --wsl-distro Ubuntu-24.04 cho máy hiện tại. Frame đi trong pipe và bộ suy luận dùng trực tiếp cùng ảnh PIL. JSONL ghi HWND, PID, hash checkpoint, HUD, đề xuất và độ trễ, không phát input. Chạy trên cửa sổ local 1280×720 hiển thị lại VOD: 5/5 mẫu tĩnh đề xuất mua ô 1, mẫu đầu 808 ms; bốn mẫu ấm 96–182 ms. Trong lượt riêng đổi ảnh từ giây 100 sang 103, log đổi vàng 5→2 rồi window_lost khi đóng cửa sổ; mẫu cuối không có đề xuất. Chưa đo trên trận Riot có hoạt ảnh liên tục. [Runner](../scripts/window-student.py) · [Suy luận](../tft-sim/scripts/propose_hud_image.py).

### 2026-12-09 — Lập và đối chiếu thao tác ngay trong vòng capture Windows
Runner cửa sổ và replay dùng chung bộ giữ kế hoạch shop đang chờ. Trước khi xuất kế hoạch mới, runner chụp lại sau OCR và so vùng shop/kinh tế/HP cùng số quân, hủy nếu có thay đổi. Trên cửa sổ local 12 mẫu, hai mẫu đầu ổn định lập kế hoạch mua Yunara; sau khi đổi sang frame Robin 103 s ghi nhận Senna ô 3, vàng 5→2 và different_purchase. Khi hết mẫu, kế hoạch còn chờ ghi unknown. Test riêng đổi pixel shop sau quyết định thứ hai cho hud_changed_during_ocr, không lưu kế hoạch cũ. Kiểm vùng ảnh cố ý chặt; chưa đo tỷ lệ bỏ qua trên HUD động của PBE. [Runner](../scripts/window-student.py) · [Bộ theo dõi](../tft-sim/scripts/replay_hud_purchase.py) · [Test](../scripts/test_window_student.py).

### 2026-12-09 — Kiểm lại HUD có hoạt ảnh trước khi lập click
Khi vùng shop/kinh tế/HP đổi pixel trong lúc OCR, đọc lại đúng ảnh vừa chụp, so offer, vàng, level, XP, giá nút, số quân và quyết định checkpoint. Chỉ xuất kế hoạch khi phép kiểm còn trong giới hạn tuổi ảnh (mặc định 250 ms, có thể cấu hình). Đối chiếu 9 cặp trong đoạn Robin có đề xuất mua từ ảnh đầu: cách so pixel hủy 9/9; sau khi kiểm lại giá trị HUD và policy, 7/9 đủ bằng chứng, 2/9 yêu cầu tính lại. Chạy cửa sổ Windows phát lặp 12 frame ở 10 fps trong 20 mẫu: 3 kế hoạch dry-run, tuổi ảnh kiểm cuối tương ứng 48, 30 và 149 ms; 1 lượt bị hủy do HUD đổi ngay trong lúc OCR. Đây là số đo trên một clip local. [Runner](../scripts/window-student.py) · [Test](../scripts/test_window_student.py).

### 2026-12-09 — Context evidence for window dry runs
The window observer requires a labeled own-board planning screenshot and two operator-selected HUD regions for view and phase. Both must match before inference and again on refresh before a plan. A mismatch at observation resets the history across views. Exact pixels favor conservative abstention while no validated Set 19 phase/view classifier is available. Two fixed crops can also match in the wrong context if poorly selected. Real PBE indicator selection, false acceptance and coverage remain unverified. Implementation and regression: [observer](../scripts/window-student.py), [tests](../scripts/test_window_student.py).

### 2026-12-09 — Harvest observed shop purchases during labeled VOD replay
The replay emits a humanExample independently of pending student plans. Use the preceding image hash as the input identifier and label a buy only when exactly one identified offer becomes empty and its price matches the gold decrease. This preserves examples during policy abstention and leaves roster confirmation unresolved. On the twelve-frame Robin clip the 7→8 transition yielded buy_3 (Senna, 5→2 gold). The student's earlier plan targeted shop:1. This clip has been used in development. See [observer](../tft-sim/scripts/replay_hud_purchase.py) and [regressions](../tft-sim/tests/test_replay_hud_purchase.py).

### 2026-12-09 — Keep the price-only HUD checkpoint as the control
Tested ten optional pairwise shop identity matches on top of the existing fifteen inputs. Both arms used the same combined teacher, seeds, training routine and aggregation schedule. On eight paired synthetic games the price control placed 1,1,1,2,1,1,1,1 and pairs placed 1,1,1,1,1,1,1,7. Teacher agreement was 863/954 versus 874/954. Both matched 0/7 observed VOD actions and proposed slot 1 before the streamer bought Senna from slot 3. Keep pairs as an experiment. The features encode repeated offers only; champion identity, owned copies and composition are still absent from the HUD policy. [Training entry point](../tft-sim/scripts/distill_hud_student.py) (enable with --shop-pairs); [image inference](../tft-sim/scripts/propose_hud_image.py).

### 2026-12-09 — Preserve visible roster targets around purchases
Use the frame-local health bar targets in the HUD student replay and window freshness checks. A changed target set invalidates a pending gesture even when bench and board counts remain equal. Purchase evidence records added/removed bench candidates and whether board candidates changed. Do not infer owned copies from this alone. In the Robin dense clip, the shop and spend show Senna but frames 7→8 expose three additional bench bars (0, 3 and 4). The location remains ambiguous. Exact target comparison may also discard a plan when a health bar moves slightly. [Replay](../tft-sim/scripts/replay_hud_purchase.py), [window observer](../scripts/window-student.py), [regression](../tft-sim/tests/test_replay_hud_purchase.py).

### 2026-12-09 — Resolve FIELD proposals on a calibrated window
The arena's FIELD action indexes the compact bench and auto-places a unit. On a window, resolve that ordinal against the ordered visible bench slots, then plan a drag to the center of an operator-marked empty cell in the planning reference. Recheck the cell crop, endpoints, HUD, planning indicators, pinned window and refresh age before reporting a dry-run plan. Example regression: field_2 on occupied slots 1 and 8 targets slot 8. This supports one calibrated cell, can miss obscured units, and has no drag execution or placement receipt yet. [Window observer](../scripts/window-student.py), [regression](../scripts/test_window_student.py).

### 2026-12-09 — Observe first frame after a field plan
Match the expected bench-source disappearance with a single new board bar centered inside the calibrated destination. Preserve other targets and report identity as unverified. Missing context, unchanged roster, ambiguous movement and sample termination remain distinguishable. This checks only the first subsequent observation and cannot attribute a change to a particular actor. Windows fixture exercise: captured a local Tk canvas, supplied synthetic economy and shop values to the aggregated HUD checkpoint, obtained field_1 for bench:8, dispatched the gesture through Tk events, recaptured the canvas and matched [500,350]. No Riot client participated. [Window runner](../scripts/window-student.py), [tests](../scripts/test_window_student.py).

### 2026-12-09 — Wait for bench-to-board feedback across animation frames
Supersedes the first-frame-only observation in the previous entry. After planning a field drag, use the original roster as the baseline across subsequent captures. Unchanged roster, source-only loss and destination-only appearance keep the plan pending. Suppress new plans and skip OCR while observing. Stop on matching movement, ambiguous changes, context loss, sample limit or elapsed timeout. The configurable 1500 ms default is provisional. The runner test exercises a checkpoint, a delayed source disappearance, and a later landing with one plan across four synthetic frames. [Runner](../scripts/window-student.py), [tests](../scripts/test_window_student.py).

### 2026-12-09 — Reduce Set 19 HP badge scan latency
Profiling the persistent reader on Robin's dense clip identified the repeated seven-point chevron scan as a CPU cost. Precompute dilated gold-pixel masks per row and evaluate the eight horizontal candidates together, preserving the original six-of-seven edge and dark-padding tests. No new frame cache is needed for this optimization. On 22 captured frames the old/new HP bounding boxes were identical (two positive readings). Median isolated Windows scan: 23.61 to 1.75 ms. WSL persistent full HUD reader on the 12 dense frames: one paired run, median 102.45 to 76.70 ms with identical serialized HUD outputs. Timings exclude capture and transport. [Implementation](../packages/hud-ocr/tft_hud_ocr/player_hp.py).

### 2026-12-09 — Preserve a dry-run session ending for review
The optional --evidence-dir argument writes one JSONL event per sample, a summary and up to twelve window captures sampled half a second apart including the last available image. Flush the log during observation and encode images on exit to reduce decision latency. Keep placement, interventions and fallback counts unknown for this dry-run observer. The final seven seconds of Robin's edited clip yielded 28 input frames at 4 Hz, 12 saved frames including index 27, and no explicit placement screen. An interrupted process killed before cleanup can lose buffered images. [Runner](../scripts/window-student.py), [regression](../scripts/test_window_student.py).

### 2026-12-09 — Evaluate paired planning cues across a full edited POV
Added optional normalized grayscale correlation and additional labeled planning references; both cues must agree with the same reference. Retain exact matching by default. For the 1280×720 Robin clip, used the arena edge (900,181,982,315) and capacity helmet (500,146,590,209) at seconds 100, 640, 725. Threshold 0.85 selected during inspection accepted all six other labeled planning samples, versus zero for exact matching. FFmpeg fps=1 over the edited video accepted 439 of 1543 frames, with 379 adjacent accepted pairs. This measures coverage of the filter on a development clip. Neither cue proves the player owns the board on a shared arena skin or that menus are closed. [Window observer](../scripts/window-student.py), [tests](../scripts/test_window_student.py).

### 2026-12-09 — Reject the current HUD checkpoint for autonomous shop use
Evaluated checkpoint SHA256 eacef290322e4f30dea096454bd9bd4852022e3d057e9ebfc6add5c9b82e47b3 on the 439 Robin frames selected above at 1 Hz. Median worker round trip plus policy and replay planning was 114.7 ms excluding decode. The 101 proposals were 97 buy_1, two field_1, one roll and one level. Missing offer ID/price blocked 149 frames, shop/reroll detection 108, missing economy 39 and HP-sensitive disagreement 42. Five shop plans survived at sample indices 97, 386, 443, 549 and 1223, all targeting slot 1. The replay sampling interval is much longer than live refresh.
Reversing the shop for 95 buy proposals with distinct affordable offers at both ends kept the original slot 68 times, abstained 26 times and selected another action once. None followed the same offer to its mirrored slot. Samples are correlated within one edited game. Retain this model for diagnostic dry runs only. Evaluate slot permutation robustness before selecting a replacement. [Input representation](../tft-sim/scripts/hud_policy.py), [inference](../tft-sim/scripts/propose_hud_image.py), [observer](../tft-sim/scripts/replay_hud_purchase.py).

### 2026-12-09 — Share offer scoring parameters across shop positions
The --shared-offers student uses a global context row and five offer rows with a shared purchase output. Offer features are the visible price and same-unit multiplicity. Ties use the unit ID in lexical order, a deterministic heuristic with no strategic meaning. Legacy widths 15/25 remain readable. A test permutes all 120 positions of a fixture. On the 143 evaluable states of the 439-frame Robin log, the new checkpoint made 22 buy proposals, 51 field proposals and 70 abstentions. All 17 purchases whose mirrored position held another identity followed the original champion under reversal. Nineteen of the 22 purchases had another offer at the same price. The old model followed 0/97 under this broader reversal test (includes unaffordable mirrored slots).
With unchanged training seeds and teacher the new student won 8/8 synthetic games, agreed with 768/954 teacher actions and matched 0/7 human actions. It chose Varus rather than Senna in the dense clip. Keep experimental pending roster and board capacity validation. [Policy](../tft-sim/scripts/hud_policy.py), [training](../tft-sim/scripts/distill_hud_student.py), [regression](../tft-sim/tests/test_replay_hud_purchase.py).

### 2026-12-09 — Require visual capacity evidence before FIELD
The 51 proposed field actions in the shared-scorer replay mostly coincide with dark capacity icons on full boards. Only sample 1216 shows a highlighted helmet with 8/9. Require the Robin 16:9 highlight before drag planning and on endpoint refresh, in addition to the empty-cell check. A missing highlight leaves capacity unknown. At least 4% cyan pixels within the calibrated helmet box is a development heuristic. The same filter retained the three manually labeled under-capacity frames (640, 710, 1100) and rejected the six full boards. The sample 1216 health-bar detector reported only five board candidates, so unit counts still need correction. [Detector](../packages/local-vision/tft_local_vision/inspection_layout.py), [runner](../scripts/window-student.py), [regression](../scripts/test_window_student.py).

### 2026-12-09 — Recover segmented health bars before policy inference
A one-pixel divider at 720p split the bars of several champions into segments shorter than the minimum width. Bridge bounded horizontal gaps scaled to the viewport before testing bar width and neighboring rows. On the nine manually labeled Robin planning frames both board and bench counts now agree in 9/9 cases (previously 1/9). Replayed the same 439 RGB frames with per-frame SHA256 checks and cached OCR on the shared scorer. FIELD proposals fell from 51 to 5. Only sample 1216 passed the separate capacity cue, with eight detected units for 8/9. This is one development video. Four other proposals still undercounted on visually full boards. [Detector](../packages/local-vision/tft_local_vision/inspection_layout.py), [scaled divider regression](../packages/local-vision/tests/test_inspection_layout.py).

### 2026-12-09 — Delegate engineering through the connected GPT gateway
Project gateway chat requests default to GitHub and Google Drive with Extra High reasoning. Explicit tools lists still override the defaults. Request source paths and revision links for GitHub work and use TFT-Evidence for Drive context. Local checkout changes become visible through GitHub after pushing. Gateway implementation worker produced the local shop pilot CLI and a separate chat reviewed the runner. Adapted receipt field names to the real schema and ran the worker CLI on Windows. Five captures, two accepted widget clicks, two matching OCR transitions (slot 5 then 1, gold 5→4→3). Session mode is local_fixture. The reviewer also identified unresolved pending/timeout and failure-accounting issues; this pilot does not qualify as PBE acceptance. [Client](../tools/swarm-factory/web_gateway_client.py), [pilot](../scripts/local-shop-pilot.py).

### 2026-12-09 — Account separately for skipped final-sample dispatches
The gateway implementation worker supplied the pending-state correction and the independent gateway reviewer specified the regression matrix. Drop only the newly skipped local plan and count dispatchSkipped. Four Windows fixture runs with 2, 3, 4 and 5 captures produced 0, 1, 1 and 2 actual purchases, respectively, with the same number of matching HUD confirmations. Runs of length 2 and 4 each had one skipped dispatch and no unknown result. [Runner](../scripts/window-student.py), [fixture](../scripts/local-shop-pilot.py).

### 2026-12-09 — Bound feedback after a dispatched shop gesture
The implementation worker proposed an acknowledgement deadline. Scope it to actual local fixture dispatches so offline observations still run to completion. On timeout, lost context or contradictory feedback, finalize evidence and stop sending input. A Windows fixture dropping all releases recorded one dispatch, zero accepted clicks and one timeout; the normal run still produced two matched purchases. Default 3000 ms is provisional, evaluated per capture. [Runner](../scripts/window-student.py).

## 2026-12-09 · Hạn chờ OCR của runner pilot

Vòng thao tác giữ tiến trình OCR dùng chung giữa các frame. Mỗi yêu cầu có hạn chờ bao gồm ghi và đọc pipe. Khi đang đợi phản hồi shop, dùng thời gian còn lại của thao tác làm giới hạn chặt hơn. Runner ghi kết quả chưa xác nhận, dừng ca và kết thúc worker nếu OCR treo. Giữ subprocess dùng chung để tránh khởi động OCR lại theo từng frame. Kiểm bằng hai tiến trình con thật, một tiến trình bỏ đọc input và một tiến trình đọc input nhưng bỏ trả phản hồi. Fixture shop dùng WSL xác nhận hai lần mua qua năm mẫu. [Runner](../scripts/window-student.py) · [Kiểm thử](../scripts/test_window_student.py).

## 2026-12-09 · Kiểm thử một thao tác PBE qua cửa sổ foreground

Runner có cờ --pbe-single-action để kiểm bước đầu của vòng điều khiển. Chỉ bật sau khi vào bàn thử PBE. Chỉ định HWND của cửa sổ gameplay, tham chiếu HUD cần hiệu chuẩn trên cùng layout và thư mục bằng chứng mới. Giữ cửa sổ foreground để runner chụp ảnh màn hình và xác minh focus, kích thước cùng mục tiêu trước khi gửi input. Runner giới hạn một click/kéo, kết thúc sau biên nhận hoặc ghi rõ lý do chưa xác nhận. Chế độ này cần pywin32 và psutil trên Windows. Phương án dùng lại Tk chỉ phù hợp fixture sở hữu cục bộ. [Runner](../scripts/window-student.py) · [Adapter](../scripts/pbe_mouse.py) · [Kiểm thử](../scripts/test_window_student.py).

## 2026-12-09 · Nhiều thao tác PBE có biên nhận từng nước

Runner hỗ trợ --pbe-max-actions N để đo một chuỗi nước do checkpoint điều khiển. Chỉ có một thao tác đang chờ và mỗi biên nhận được ghép với frame đã gửi. Runner thu lại frame lập kế hoạch sau biên nhận, dừng nếu thiếu hoặc mâu thuẫn, rồi ghi số nước đã xác nhận. Fixture xác nhận hai lần mua tại hai ô với frame quan sát xen giữa. [Runner](../scripts/window-student.py) · [Kiểm thử](../scripts/test_window_student.py).

## 2026-12-09 · Bằng chứng màn hình kết quả

Runner nhận ảnh kết quả đã gắn hạng và hai vùng riêng cho dấu hiệu màn hình kết quả cùng hạng hiển thị. Chỉ ghi hạng khi hai frame liên tiếp khớp cùng một hạng. Dừng gửi thao tác khi thấy ứng viên kết quả. Lưu cả hai frame cuối kèm hash trong summary. Frame mất cửa sổ, hạng mơ hồ hoặc chỉ xuất hiện trong một mẫu để hạng ở trạng thái chưa xác định. Phương án này dùng hình ảnh giao diện, cần ảnh kết quả thật cùng độ phân giải để hiệu chuẩn. VOD đang dùng cắt ở hoạt cảnh cuối; chưa có ảnh hạng phù hợp để kiểm trên PBE. [Runner](../scripts/window-student.py) · [Kiểm thử](../scripts/test_window_student.py).

## 2026-12-09 · Quyết định khi OCR thiếu giá một ô shop

Khi nhận đủ danh tính shop nhưng thiếu đúng một giá, policy thử mọi giá nguyên từ 0 đến 7, bao phủ giá cơ sở trong lexicon Set 19. Chỉ xuất đề xuất nếu checkpoint chọn cùng một nước cho mọi giá giả định và nước mua chọn ô đã đọc giá. Biên nhận vẫn yêu cầu ô mua trống và số vàng giảm đúng giá quan sát, đồng thời ghi các ô khác thiếu giá. Không dùng giá champion làm giá hiển thị. Đối chiếu 439 mẫu phát triển cùng hash ảnh, số frame có đề xuất đi từ 113 xuống 112. Thêm một đề xuất field tại giây 1287, loại hai đề xuất mua tại 997 và 1430 vì OCR đọc giá bất thường 33 và 23 ở ô khác. Thay đổi làm chặt đầu vào, chưa cho thấy tăng độ phủ hay sức chơi. [Policy](../tft-sim/scripts/propose_hud_image.py) · [Biên nhận](../tft-sim/scripts/replay_hud_purchase.py) · [Kiểm thử](../tft-sim/tests/test_replay_hud_purchase.py).

## 2026-12-09 · Xử lý phát hiện từ audit tích hợp PBE

Audit GPT gateway kiểm revision 1b311860 và xác nhận một thao tác chờ tại một thời điểm, cùng liên kết từ biên nhận tới frame đã gửi. Sửa hai điểm trước ca multi-action. Biên nhận roll yêu cầu nhận diện đủ shop trước/sau, nhận đúng thay đổi giá vàng và giữ nguyên XP. Khi nhận dấu hiệu màn hình kết quả nhưng hạng chưa đọc được hoặc khớp nhiều hạng, giữ bằng chứng và dừng phát thao tác trong frame đó. Còn mở kiểm tra timeout trong quá trình chụp thật, xác nhận danh tính quân sau kéo và đối chiếu môi trường qua lobby đã được PO xác nhận. [Audit](https://chatgpt.com/c/6b195564-c90c-83ec-820c-9107a0192a61) · [Runner](../scripts/window-student.py) · [Biên nhận roll](../tft-sim/scripts/replay_hud_purchase.py).

## 2026-12-09 · Hạn chờ chụp HUD trong phiên PBE

Runner PBE chờ tối đa một giây cho từng ảnh desktop và rút ngắn theo hạn xác nhận hành động đang chờ. Khi capture hết hạn, runner ghi biên nhận chưa xác nhận và kết thúc phiên thay vì gửi tiếp. Dùng thread riêng để một lời gọi capture đang treo không giữ vòng điều khiển. Thread chụp đặt DPI vật lý như thread chính. Bài kiểm thử gây stall có kiểm soát và xác nhận không có lần gửi thứ hai. Vẫn cần đo trên phiên PBE thật. [Runner](../scripts/window-student.py) · [Kiểm thử](../scripts/test_window_student.py).

## 2026-12-09 · Bằng chứng cho từng thao tác đã gửi

Phiên PBE lưu ảnh được dùng để xác minh lại trước khi gửi và ảnh biên nhận tương ứng, kèm SHA256, thời điểm chụp và frame của hành động. Khi mất hình, log giữ lý do và không giả lập ảnh xác nhận. Biên nhận kéo quân yêu cầu hai frame liên tiếp cho thấy ô ghế nguồn trống và cùng một vị trí đáp bên trong ô đích. Kết quả vẫn ghi rõ chưa xác minh danh tính champion. Fixture kiểm chuỗi hai lần mua, liên kết ảnh với từng thao tác và kiểm checksum. [Runner](../scripts/window-student.py) · [Kiểm thử](../scripts/test_window_student.py).

## 2026-12-09 · Tọa độ loot xanh từ ảnh quan sát

BlueLootOrb dùng mẫu màu của quả cầu từ một ảnh hiệu chuẩn và chỉ tìm trong vùng bàn đã đánh dấu. Khi có nhiều ứng viên tách biệt, trả trạng thái chưa xác định. Runner nhận ảnh mẫu qua --loot-reference cùng hai crop và ghi lootCandidate trong frame tự xem bàn ở pha chuẩn bị. Kiểm VOD 4-1 tại giây 631 và 631,5 tìm thấy cầu ở hai vị trí khác nhau. Giây 631,5 dùng làm mẫu hiệu chuẩn. Sáu ảnh 632 đến 634,5 không có kết quả, gồm lúc hiệu ứng nhặt che vùng bàn. Độ trễ 55–68 ms tại 1280×720 trên máy thử. Đây là đầu vào quan sát để nối thao tác đi nhặt và xác nhận vàng/đồ sau đó. Cần đo trên nhiều skin bàn cùng PBE trước khi chạy tự động. [Detector](../packages/local-vision/tft_local_vision/loot_orb.py) · [Runner](../scripts/window-student.py) · [Kiểm thử](../packages/local-vision/tests/test_loot_orb.py).

## 2026-12-09 · Đi nhặt loot như một thao tác fallback có biên nhận

Chế độ tùy chọn --pbe-pickup-loot chỉ áp dụng khi runner chưa có thao tác checkpoint khả thi. Yêu cầu nhận lại cùng một quả cầu trong frame mới, vàng/cấp/XP giữ nguyên và vị trí còn đủ mới trước khi gửi click chuột phải. Biên nhận yêu cầu hai frame liên tiếp có cầu vắng và cùng mức tăng vàng với cấp/XP không đổi. Nước này được ghi riêng với nguồn loot_fallback và đếm vào hạn thao tác của phiên. Ca vật phẩm thiếu tăng vàng kết thúc ở trạng thái chưa xác nhận sau thời hạn, chưa có bộ đọc túi đồ. Trong VOD 4-1, tại giây 631,5 thấy quả cầu và 100 vàng. Lúc 633,30 và 633,40, OCR WSL đọc 104 vàng, cấp/XP giống ảnh đầu và detector thấy cầu vắng. Đây là xác minh biên nhận trên thao tác người chơi trong replay. Fixture tích hợp đã kiểm chuỗi từ phát hiện tới một click và biên nhận hai frame. [Runner](../scripts/window-student.py) · [Adapter](../scripts/pbe_mouse.py).

## 2026-12-09 · Đọc pha nâng cấp trên client

Runner dùng các vùng tiêu đề trên ảnh Set 19 English 16:9 để nhận ứng viên màn chọn. OCR xác nhận dòng Choose One và đọc riêng từng ô. Ghi text quan sát và tọa độ, giữ ô OCR yếu ở trạng thái chưa xác định. Tạm dừng thao tác shop trong frame có bố cục chọn, kể cả lúc chưa đọc được tiêu đề. Trên 96 frame VOD đã lưu có sáu ứng viên qua bước hình học và bốn qua tiêu đề OCR. Đọc được lần reroll từ Heroic Grab Bag sang Stats On Stats II, cùng ba lựa chọn ở màn sau. OCR có thể đọc II thành Il, nên chưa dùng tên để định danh hay tự chọn. [OCR](../packages/hud-ocr/tft_hud_ocr/augment_choices.py) · [Runner](../scripts/window-student.py).

## 2026-12-09 · Đề xuất nâng cấp từ teacher GPT Extra High

Teacher qua gateway gắn nhãn ba bộ lựa chọn từ VOD theo thông tin nhìn thấy lúc chọn. Runner nhận cache qua --augment-teacher-cache. Chỉ tra khi hai cách OCR đồng ý về stage và cả ba tiêu đề khớp bộ lựa chọn đã lưu, cho phép thứ tự ô thay đổi. Chuẩn hóa lỗi OCR đuôi Il thành II. Báo tọa độ, nguồn, lý do và SHA256 cache. Ba bộ lựa chọn đã replay qua WSL OCR và trả đúng nhãn lưu. Đây là tra cứu offline phạm vi nhỏ và chưa dùng để bấm chọn. Checkpoint HUD hiện tại chỉ ra quyết định shop và field, còn model augment của simulator dùng tập đặc trưng khác. [Cache](../manifests/evidence/m1-augment-teacher-robin.json) · [Tra cứu](../tft-sim/scripts/augment_teacher_cache.py) · [Phiên teacher](https://chatgpt.com/c/6b1958ab-b788-83ec-b077-96c6f99f110e).

## 2026-12-09 · Checkpoint điều khiển trên TFT Live Normal

PO xác nhận phạm vi Riot cho phép bao gồm Normal trên TFT Live. Dùng cờ riêng --live-normal-single-action hoặc --live-normal-max-actions. Runner xác minh đường dẫn executable của TFT Live riêng và giữ mặc định PBE. Trên trận Live, sau lần chờ OCR chậm, thêm ảnh kiểm ngay trước thao tác để xác minh vùng chữ vàng/cấp/XP và tên/giá của mục tiêu. Kết quả thực tế gồm một lần mua Elise và chuỗi ba lần mua Kayn, Kennen, Ziggs. Mỗi lần mua nối đúng frame gửi với biên nhận ô shop trống và vàng giảm một, kèm hash ảnh. Chưa chạy trọn trận, chưa thay thế mốc PBE. [Biên bản kỹ thuật](../manifests/evidence/m1-live-normal-checkpoint-pilot.json) · [Runner](../scripts/window-student.py).

## 2026-12-09 · Xác nhận biểu tượng nâng cấp đã nhận

Runner nhận tùy chọn hiệu chuẩn badge nâng cấp PBE. Khi có nhãn teacher khớp stage, ba ô và ảnh badge cho chính lựa chọn, kiểm lại màn lựa chọn trước khi gửi rồi chờ hai frame lên bàn có badge tương ứng. Trên VOD, badge Radiant Rascal không khớp ở giây 700/704 trước lựa chọn và khớp ở 708/712/716 sau lựa chọn. Chưa gửi thao tác nâng cấp trên client thật. [Runner](../scripts/window-student.py).

## 2026-12-09 · Đợi HUD hết hiệu ứng sau khi mua shop

Trong lượt Live mở rộng, runner xác nhận ba lần mua, rồi giữ nước tiếp khi ảnh biên nhận của lần mua Ezreal còn thiếu nhận diện. Ảnh người xem thấy ô Ezreal trống và vàng 81 xuống 79, nhưng hiệu ứng hover làm detector ô trống bỏ qua. Adapter dời con trỏ về nền sau click mua. Observer giữ nguyên dữ liệu trước hành động và chờ frame hợp lệ trong hạn có sẵn nếu OCR thiếu. Khi biên nhận đọc rõ nhưng mâu thuẫn, runner kết thúc phiên. Không gửi mua lại trong khi chờ. [Biên bản Live](../manifests/evidence/m1-live-normal-checkpoint-pilot.json) · [Observer](../tft-sim/scripts/replay_hud_purchase.py) · [Kiểm thử](../tft-sim/tests/test_replay_hud_purchase.py).

## 2026-12-09 · Nhận hạng từ màn kết quả Live bằng OCR

Màn kết quả chuẩn 16:9 tiếng Anh có tiêu đề You Finished và dòng thứ hạng. Runner kiểm độ sáng vùng dòng hạng trước, dùng OCR với xử lý tương phản cho tiêu đề và ngưỡng sáng cho hạng. Chỉ ghi kết quả khi hai ảnh liên tiếp đồng ý. Replay ảnh Live xác nhận hạng 7 ở mốc 4-3. Chạy runner trực tiếp trên màn kết quả cũng dừng sau hai ảnh, hạng 7, không gửi thao tác. Đây là kết quả của trận có các đợt checkpoint tự thao tác xen giữa thời gian runner đứng ngoài. Không dùng để đánh giá sức chơi trọn trận. [OCR](../packages/hud-ocr/tft_hud_ocr/match_result.py) · [Biên bản Live](../manifests/evidence/m1-live-normal-checkpoint-pilot.json).

## 2026-12-09 · Hiệu chuẩn nhiều ô đích cho thao tác đưa quân lên bàn

Runner nhận nhiều ô trống đã đánh dấu trên cùng ảnh tham chiếu. Khi ô ưu tiên không còn trống, thử ô tiếp theo. Kiểm lại chính ô đã chọn trước khi gửi và chờ biên nhận tại đó. Có thể gắn thêm vùng màu nhận diện bàn còn chỗ theo layout đang thử. Trên frame Live 1-3 thật, HUD 1/2 nhưng bộ nhận màu của VOD streamer trả về chưa xác minh. Hiệu chuẩn lại vùng mũ xanh của frame Live cho phép lập đường kéo từ bench:0 tới điểm ô đích 812,427 ở 1280×720. Đây là kiểm thử lập thao tác trên frame đã lưu. Chưa gửi cú kéo và chưa xác nhận một cú kéo trên client. [Runner](../scripts/window-student.py) · [Kiểm thử](../scripts/test_window_student.py).

## 2026-12-09 · Dùng TFT Live Normal để nghiệm thu tự chơi

PO cho phép chủ động chạy các lượt Normal trên TFT Live để hoàn thiện goal. Một trận đạt khi checkpoint điều khiển từ đầu đến màn kết quả và có log nối các bước quan sát, hành động và xác nhận. Ghi riêng fallback, can thiệp và thứ hạng. Đầu vào là ảnh HUD công khai mà người chơi nhìn thấy. Khi thử đọc lại ảnh Live, OCR một dòng bỏ sót 77 HP. Giữ ngưỡng tin cậy hiện tại và chỉ thử nhận dạng như một từ ở giữa badge khi cách đọc đầu chưa xác nhận được. Kết quả trên ảnh đã lưu đọc đúng 30, 72, 77 và để trống ở hai ảnh bị che bằng cả backend Tesseract native và CLI. [Mã OCR](../packages/hud-ocr/tft_hud_ocr/player_hp.py) · [Kiểm thử](../packages/hud-ocr/tests/test_player_hp.py).

## 2026-12-09 · Đọc biên nhận mua tướng khi HUD đổi pha

Trong lượt Normal chạy từ màn tải trận, checkpoint mua Elise và dừng vì frame tiếp theo mất dấu hiệu của pha chuẩn bị. Đọc lại cặp ảnh gốc xác nhận đúng ô shop số 2 trống và vàng giảm 2 xuống 1. Cho phép kiểm biên nhận mua đang chờ trong hạn khi vẫn xác minh được bàn của mình và shop đủ rõ. Vòng lặp bỏ qua lập hành động mới ở frame đó. Nếu mất dấu hiệu bàn của mình, biên nhận vẫn là chưa xác nhận. [Runner](../scripts/window-student.py) · [Kiểm thử](../scripts/test_window_student.py).

## 2026-12-09 · Tiếp tục đọc kết quả sau khi dừng chuột

GPT Gateway xhigh đề xuất tách thời điểm dừng chuột khỏi thời điểm dừng thu bằng chứng. Chọn chế độ Live Normal có cờ `--live-normal-observe-after-stop`. Khi runner còn ảnh hợp lệ nhưng gặp biên nhận mâu thuẫn, không đủ bằng chứng, lỗi gửi đầu vào hoặc hết giới hạn hành động, khóa gửi chuột cho phần còn lại của phiên. Tiếp tục lấy ảnh đến khi hai frame xác nhận cùng thứ hạng hoặc hết số mẫu. Trường hợp mất cửa sổ và lỗi OCR nghiêm trọng vẫn kết thúc phiên. Trên ảnh trận mới, Tesseract đọc nhầm `5TH` thành `STH`. Khi tiêu đề hợp lệ và hậu tố còn nguyên, cho OCR đọc riêng chữ số rồi kiểm tra lại hậu tố theo thứ hạng. Hai ảnh Live đã lưu cho hạng 5, hai ảnh trận cũ cho hạng 7. [Runner](../scripts/window-student.py) · [OCR](../packages/hud-ocr/tft_hud_ocr/match_result.py) · [Biên bản Live](../manifests/evidence/m1-live-normal-checkpoint-pilot.json).

## 2026-12-09 · Tự ghép trận Normal, ghi video và audit theo từng lượt chạy

Runner mới xác minh cửa sổ TFT Live 1920×1080 và nhãn Normal trước khi bắt đầu ghép trận hoặc bấm Accept. Các nút Play, Play Again và Exit Now được xử lý từ ảnh giao diện. Sau khi chấp nhận, giao quyền chơi cho checkpoint. Mỗi lượt lưu riêng video MP4 960×540 ở 4 FPS, mốc lấy mẫu, nhật ký lobby, quyết định, biên nhận và kết quả. Lượt đầu tự bấm Play Again, Start và Accept, tạo MP4 55,25 giây rồi dừng khi chụp ảnh màn tải quá hạn. Vì vậy bộ quay nhận cùng ảnh từ runner qua hàng đợi giới hạn để không thực hiện thêm lượt chụp độc lập cùng lúc. Khi thiếu mẫu, video giữ ảnh trước theo thời gian thực và ghi khoảng giữ trong log.

Sau khi xác nhận hạng, gửi số liệu rút gọn lên GPT Gateway xhigh làm audit vòng một. Video, ảnh, OCR thô và danh tính người chơi nằm ở máy local. Dùng báo cáo Gateway để quyết định case nào đáng chuyển lên model mạnh hơn. Lượt chưa xác nhận hạng giữ log và báo cáo chờ, trừ khi gọi audit chẩn đoán thủ công. [Luồng Normal](../scripts/live_normal_runner.py) · [Kiểm thử](../scripts/test_live_normal_runner.py).

Trong lượt chạy nối tiếp, tám cú mua tướng có biên nhận. Cú mua XP kế tiếp hết hạn đọc biên nhận. Khi đọc lại hai ảnh trước và sau, vàng vẫn là 28 và bộ kiểm tra không thấy chuyển đổi phù hợp, nên trạng thái thao tác là chưa xác nhận. Khi bật theo dõi sau khi dừng, runner ghi thao tác đang chờ là chưa xác nhận, giữ khóa chuột và mở tiến trình OCR riêng chỉ để đọc kết quả. Có thể chạy lại phần quan sát với log chấp nhận Normal của cùng cửa sổ và tiến trình. Audit gộp bằng chứng các đoạn qua `--audit-segment` và ghi rõ trận có khoảng gián đoạn. [Runner](../scripts/window-student.py) · [Kiểm thử](../scripts/test_window_student.py).

Khi khóa chuột, cho phép lấy ảnh pixel của cùng cửa sổ nếu capture tiền cảnh mất ảnh. Đường gửi chuột tiếp tục yêu cầu cửa sổ đúng tiêu điểm. Trên màn hạng 3, OCR toàn dòng đọc nhầm `3RD` thành `35RD` với độ tin cậy thấp. Bản sửa thử đọc riêng chữ `PLACE` và chữ số khi tiêu đề `YOU FINISHED` đã hợp lệ. Runner đọc đúng hạng 3 qua hai ảnh TFT Live liên tiếp ở vòng 4-1. Trong trận này, runner nhận trận tự động và đã khôi phục ghi hình qua nhiều phiên. [Mã đọc kết quả](../packages/hud-ocr/tft_hud_ocr/match_result.py) · [Biên bản Live](../manifests/evidence/m1-live-normal-checkpoint-pilot.json).

## 2026-12-09 · Gửi lệnh mua XP và tiếp tục quay khi mất ảnh ngắn

Cặp ảnh của cú XP cũ có cùng 28 vàng, cấp 4, XP 6/10. Cú click trước đó dùng nhịp 20 ms và để chuột trên nút, làm hiện tooltip. Cú XP mới đợi con trỏ ổn định 80 ms trước khi nhấn, giữ 90 ms và dời chuột khỏi vùng điều khiển sau khi nhả. Trong lúc còn biên nhận Live đang chờ, runner ưu tiên đọc biên nhận từ HUD và bỏ qua lập nước mới. Điều này áp dụng cả khi thấy bàn của mình và shop nhưng mất dấu hiệu pha chuẩn bị. Khi mất ảnh trên cùng cửa sổ, Live Normal chờ tối đa 30 giây. Nếu đang có thao tác chưa xác nhận, runner khóa chuột và tiếp tục quan sát khi ảnh trở lại. Log ghi thời gian mất ảnh tới lúc phục hồi. [Adapter chuột](../scripts/pbe_mouse.py) · [Runner](../scripts/window-student.py) · [Kiểm thử](../scripts/test_window_student.py).

Trên lượt thử lại, client hiện `Match Accepted` rồi trả về lobby. Cách nhận diện trước dùng sự biến mất của hộp thoại nên giao quyền chơi quá sớm. Luồng mới yêu cầu hai ảnh liên tiếp có chỉ số ping trong màn tải hoặc HUD vòng 1-1 trước khi chạy checkpoint. Nếu hiện thông báo lượt xác nhận bị bỏ lỡ, runner đọc chính thông báo, đóng hộp thoại và chỉ ghép lại khi xác minh Normal. [Điều phối sảnh](../scripts/live_normal_runner.py) · [Kiểm thử](../scripts/test_live_normal_runner.py).

Trong lượt Normal tiếp theo, đã qua khâu tải và có một cú mua tướng có biên nhận trước khi mất ảnh tiền cảnh. Runner mở rộng capture cửa sổ sang cả lúc đang điều khiển để video vẫn nhận ảnh khi TFT mất tiêu điểm. Frame từ đường này được ghi rõ là chỉ quan sát. Chỉ frame tiền cảnh mới được dùng để lập và gửi thao tác. Việc nối lại trong cùng cửa sổ được cho phép khi phiên cũ chỉ dừng do mất capture và mọi cú bấm đều có biên nhận. Nếu còn kết quả nhập liệu chưa xác minh, chỉ tiếp tục quay để thu kết quả. [Runner](../scripts/window-student.py) · [Điều phối Normal](../scripts/live_normal_runner.py).

Cú mua Olaf trong lượt nối lại có bảy lần đọc HUD liền nhau giữ nguyên 20 vàng, cùng cấp, XP và shop trước khi hết hạn. Thêm kết quả `no_observed_effect` khi có ít nhất hai ảnh đủ dữ liệu, giữ nguyên các giá trị đó, có ảnh xác nhận gần hạn. Trường hợp này không tính là mua thành công. Runner giữ dấu vết của nước vừa gửi để không gửi lại từ cùng trạng thái và tiếp tục đọc bàn cho quyết định sau. Thiếu ảnh, sai HUD hoặc dữ liệu mâu thuẫn vẫn khóa đầu vào theo luồng cũ. [So sánh HUD](../tft-sim/scripts/replay_hud_purchase.py) · [Kiểm thử](../tft-sim/tests/test_replay_hud_purchase.py).

Nếu client đã đóng banner kết quả và hiện bảng tổng kết, runner có thể đọc thứ hạng từ bảng Normal. Phải thấy cả `Normal`, `Play Again` và thứ hạng hợp lệ. Vòng lặp vẫn cần hai ảnh đồng ý. Đã thử trên bảng Live ghi hạng 1 của lượt có đoạn nối và đoạn chỉ quan sát. [Đọc kết quả](../packages/hud-ocr/tft_hud_ocr/match_result.py) · [Kiểm thử](../packages/hud-ocr/tests/test_match_result.py).

Đoạn video của lượt nối lại mất chỉ mục MP4 khi recorder bị dừng trước khi đóng file. Đã khôi phục được 3.372 frame ở 4 FPS từ các gói H.264 hoàn chỉnh, thử giải mã đầu và cuối đoạn. Runner mới ghi MP4 phân mảnh theo keyframe mỗi hai giây để các đoạn đã ghi có thể mở được ngay cả khi tiến trình dừng đột ngột. [Bộ ghi](../scripts/live_normal_runner.py) · [Kiểm thử](../scripts/test_live_normal_runner.py).

Lượt Normal sau bản sửa đã xác minh hai nước mua XP. Lần đầu vàng 19 xuống 15, XP cấp 4 từ 2/10 lên 6/10. Lần sau vàng 16 xuống 12, XP 6/10 ở cấp 4 thành 0/20 ở cấp 5. Cú mua Olaf tiếp theo giữ nguyên các giá trị trên hai ảnh shop rồi chuyển sang cảnh không xác minh được bàn. Runner mới giữ bằng chứng các ảnh shop sát trước chuyển cảnh để ghi `no_observed_effect`, đợi nhận ra bàn trước khi lập nước mới. Với dữ liệu thiếu hoặc mâu thuẫn, runner tiếp tục khóa chuột. Phiên này quay một video từ lobby đến hạng 1 nhưng chuyển sang chỉ quan sát trước khi có kết quả. [Vòng lặp Live](../scripts/window-student.py) · [Kiểm thử](../scripts/test_window_student.py).

Ở lượt kế tiếp, Gnar biến mất khỏi ô shop số 2 và vàng giảm 9 xuống 8 ngay trên ảnh mà runner báo `view_unverified`. Biên nhận mua tướng được phép dùng shop hiển thị trong ảnh tiền cảnh cùng cửa sổ khi đây là đúng thao tác còn chờ và còn trong thời hạn. Vẫn yêu cầu giá, số vàng mất và ô shop khớp bằng chứng gốc. Frame thiếu dấu hiệu bàn chỉ dùng để nhận biên nhận. Trường hợp biến mất sai ô vẫn khóa đầu vào. [Runner](../scripts/window-student.py) · [Kiểm thử](../scripts/test_window_student.py).

## 2026-12-10 — Dashboard điều khiển runner và huấn luyện

Dùng HTTP loopback và giao diện tĩnh trong repo cho trang điều khiển trên máy Windows. Giữ runner sở hữu việc xác minh cửa sổ và thao tác. Dashboard gọi đúng CLI đã có với tham số cố định, kiểm SHA-256 checkpoint Live, giữ khóa theo loại phiên và gửi tín hiệu dừng bằng file riêng cho từng phiên. Huấn luyện dùng simulator và teacher checkpoint sẵn có. Mỗi lượt lưu trọng số và báo cáo riêng để kiểm tra trước khi chọn checkpoint mới.

Phương án triển khai dashboard trên máy chủ đã được cân nhắc. Runner cần đọc và thao tác đúng cửa sổ Windows trên máy hiện tại, nên dùng loopback cho bản đầu và giới hạn yêu cầu thay đổi trạng thái bằng Origin cùng token của phiên dashboard. GPT Gateway xhigh rà thiết kế, tập trung vào chống chạy trùng, dừng an toàn và giữ checkpoint đang dùng. [Dashboard](../tools/project-dashboard/README.md) · [Runner](../scripts/live_normal_runner.py) · [Pipeline train](../tft-sim/scripts/distill_hud_student.py).

## 2026-12-10 — Phục hồi điều khiển theo bằng chứng trong TFT Live Normal

Giữ log và nhận định của policy khi mất tiền cảnh, bàn hoặc pha lập kế hoạch. Chỉ mở lại chuột sau hai ảnh tiền cảnh liên tiếp có HUD cùng trạng thái và khác dấu vết ngay trước thao tác chưa có biên nhận. Lập lại quyết định từ frame mới, rồi dùng kiểm tra sát thời điểm gửi chuột như trước. Biên nhận cũ vẫn mang trạng thái chưa xác nhận. Mất cửa sổ, người dùng dừng, cạn giới hạn thao tác hoặc cử chỉ có tín hiệu xuống chuột dở dang vẫn dừng gửi chuột.

Màn augment dùng đường dự phòng có nhãn riêng nếu đọc được ít nhất hai tiêu đề từ giao diện chọn. Gửi một lựa chọn hiện diện sau khi khung tiêu đề vẫn khớp trên ảnh mới. Hai ảnh quay lại bàn chỉ xác minh màn chọn đã đóng. Bằng chứng này chưa xác minh tên augment đã nhận, nên giữ thao tác ở nhóm chưa xác nhận danh tính trong audit. GPT Gateway xhigh đã rà kế hoạch phục hồi và các tình huống cần kiểm thử. [Runner](../scripts/window-student.py) · [Kiểm thử](../scripts/test_window_student.py).

Ảnh Live cho thấy Teemo đổi nút Reroll từ giá 2 sang 0, làm ảnh xác nhận cũ rớt ngưỡng. Hai vùng đối chiếu có tương quan khoảng 0,997 ở góc nhìn và 0,809 ở ô Reroll. Dashboard nạp thêm ảnh planning đã kiểm tra cho nút giá 0. Policy dùng chi phí đọc được cho danh sách nước được phép. Biên nhận roll vẫn yêu cầu ít nhất hai ô shop thay đổi và vàng giảm đúng giá hiển thị, kể cả giữ nguyên ở giá 0.

Trong cùng lượt thử, ô trống tham chiếu có tương quan 0,995 với ảnh kiểm tra và chênh RGB trung bình 1,32 mức. Với Live, chấp nhận biến thiên ánh sáng nhỏ nếu crop đạt tương quan ít nhất 0,985, độ lệch trung bình từng kênh tối đa 4 và không thấy thanh máu quân trong ô đích. Vẫn kiểm tra lại ô và quân nguồn ngay trước thao tác. Dừng có chủ đích trong lúc phục hồi có thể nối tiếp đúng cửa sổ, tiến trình và checkpoint từ log mới nhất. Audit đánh dấu hai đoạn rời nhau và giữ nguyên biên nhận chưa xác nhận từ đoạn trước. [Phục hồi và hiệu chuẩn](../scripts/window-student.py) · [Bằng chứng nối phiên](../scripts/live_normal_runner.py) · [Kiểm thử giá roll](../tft-sim/tests/test_replay_hud_purchase.py).

Lượt nối đầu gặp lỗi Windows khi đóng pipe OCR sau timeout. Luồng Live nay đóng worker hỏng, giữ lỗi trong log và mở worker mới. Việc nối tiếp qua nhiều đoạn chỉ áp dụng cho cùng chuỗi log Normal, cửa sổ và checkpoint. Đoạn sau vẫn phải đi qua cổng phục hồi. [Luồng OCR](../scripts/window-student.py) · [Chuỗi bằng chứng](../scripts/live_normal_runner.py).

## 2026-12-10 — Theo dõi từng orb xanh trong Live Normal

Giữ detector cyan hiện có. Trong Live, chọn một ứng viên theo điểm khớp và xác nhận lại ở cùng vị trí trên ảnh mới. Sau click di chuyển, chỉ theo dõi vị trí của orb đã chọn để việc còn orb thứ hai trên bàn không chặn biên nhận. Hai lần quan sát đích biến mất cùng mức vàng tăng ổn định mới xác nhận nhận vàng. Nếu chỉ thấy đích biến mất, audit ghi tín hiệu ảnh riêng rồi cho phép quay lại lập kế hoạch. Chưa xác nhận item, danh tính phần thưởng hoặc vàng rời.

Ảnh Live vòng 1-3 có hai orb. Kiểm tra local tìm đúng hai tâm với điểm 1,000 và 0,651. Ảnh tham chiếu không có orb trả về vắng mặt. Lưu mẫu crop và thông số ở thư mục dashboard trên máy. Lượt đang chạy giữ nguyên cấu hình lúc khởi động. [Detector](../packages/local-vision/tft_local_vision/loot_orb.py) · [Runner](../scripts/window-student.py) · [Test](../packages/local-vision/tests/test_loot_orb.py).

## 2026-12-10 — Lập kế hoạch nhiều thao tác HUD để kiểm tra offline

Dùng policy hiện tại chấm lại shop sau mỗi lượt mua dự kiến. Trừ vàng, xóa đúng ô đã mua và dự trù một chỗ ghế cho mỗi lượt. Khi policy chọn lên cấp và đủ vàng đạt cấp kế tiếp, lập số lượt bấm từ XP hiện tại đến ngưỡng hiển thị. Dùng mốc vàng, XP, cấp hoặc ô shop sau từng bước để đối chiếu khi tích hợp với runner. Game có thể ghép sao hoặc thay đổi shop giữa chừng, nên dự báo cần được lập lại từ HUD mới nếu có sai lệch.

Thử trên log Live đã ghi, frame 14 dự kiến mua Renekton, Ekko và Galio với 8 vàng. Frame 822 dự kiến 5 lần mua XP, tốn 20 vàng để lên cấp 7. Số mẫu ở báo cáo là khung hình và có thể lặp cùng một quyết định. Bản này chạy offline, phần xếp đội hình và chạy cụm trên Live chưa được nghiệm thu. [Bộ lập kế hoạch](../tft-sim/scripts/plan_hud_sequence.py) · [Kiểm thử](../tft-sim/tests/test_plan_hud_sequence.py).

Ở lượt tiếp theo, một ô shop đọc thiếu giữ runner ở cổng phục hồi dù vàng, cấp và XP đã đổi. Nay gác cổng cho phép ô chưa đọc nhưng chỉ tính sự thay đổi khi cả hai phía có giá trị quan sát được, hoặc khi vàng, cấp hay XP thực sự khác. Lúc gửi thao tác vẫn dùng đúng kiểm tra riêng của thao tác đó. Lượt đang ghi giữ mã đã nạp lúc khởi động. [Cổng phục hồi](../scripts/window-student.py) · [Kiểm thử](../scripts/test_window_student.py).

## 2026-12-10 — Phạm vi nhận và xác minh phần thưởng trên bàn

Mở rộng M1 từ detector orb xanh sang orb trắng/xám, xanh, vàng, kim cương (Prismatic), vàng rời trên bàn và vàng được cộng trực tiếp vào HUD. Orb vàng và đồng vàng rời có nhãn riêng. Một orb có thể mở ra nhiều phần thưởng, trong đó một phần vàng có thể còn trên bàn và cần thao tác tiếp. Dùng nhãn theo thứ quan sát được và giữ giá trị chưa biết khi thiếu bằng chứng. Màu orb mô tả lớp nhận diện, còn kết quả nhận là vàng, trang bị, quân, vật phẩm tiêu hao, đe hoặc màn chọn theo ảnh trước/sau. Ghi loại màn chọn và trạng thái chờ nếu có, nối sang giao dịch mở đe khi đã xác minh được thao tác của biến thể đó.

Giữ ảnh nhìn thấy của người chơi và chuột thông thường làm nguồn duy nhất cho runner Live/PBE. Tách nhận diện, lệnh đi nhặt và bằng chứng nhận tiền/đồ. Chỉ cộng vàng khả dụng khi số dư HUD đã xác nhận đổi. Orb biến mất một mình có thể do animation, đổi góc nhìn hoặc vật che, nên chỉ đủ ghi một tín hiệu quan sát. Nếu tick thu nhập, bán quân, hoàn tiền hay giao dịch khác cùng lúc khiến nguồn vàng không rõ, vẫn ghi số dư đã quan sát và để nguyên nguồn chưa xác định. Chờ dữ liệu trở lại rồi tiếp tục đánh giá mục tiêu bằng ảnh mới.

Giữ detector theo mẫu làm đối chứng. Chỉ thêm detector học khi tập giữ riêng cho thấy lỗi hoặc độ trễ cần cải thiện. Hệ nhận diện màu đơn thuần đã được cân nhắc. Cần thêm hình dáng, vị trí và tính ổn định qua frame để phân biệt orb vàng với vàng rời, ánh sáng bàn và hiệu ứng kỹ năng. Release theo từng lớp có bằng chứng riêng. Quyết định này mở rộng mục theo dõi orb xanh ở trên. Detector xanh đã kiểm trên ảnh Live, thao tác nhặt và các lớp mới vẫn cần nghiệm thu. [Kế hoạch triển khai](superpowers/plans/2026-12-10-loot-pickup.md) · [Riot patch 14.5, phân loại orb](https://teamfighttactics.leagueoflegends.com/en-gb/news/game-updates/teamfight-tactics-patch-14-5-notes/) · [Riot patch 19.1, loot ngoài PvE](https://teamfighttactics.leagueoflegends.com/en-gb/news/game-updates/teamfight-tactics-patch-19-1/).

## 2026-12-10 — Tích hợp detector theo lớp và biên nhận nhặt thưởng

Dùng một registry nạp crop local cho từng lớp. Chỉ những mẫu có cờ cho phép chạy mới cung cấp đích bấm, đồng thời kiểm ứng viên khác lớp tại cùng vị trí trước khi gửi chuột. Trên 4 ảnh 1080p, lấy mẫu cách 2 pixel đưa thời gian trung vị của hai detector từ 199,9 xuống 50,0 ms và giữ cùng lớp được trả về. Chênh tọa độ mỗi trục tối đa 1 pixel trong phép thử này. Lớp trắng/xám tiếp tục chạy shadow vì chỉ có một mẫu dương hiệu chuẩn, còn vàng, kim cương và đồng vàng rời chờ ảnh xác minh.

Biên nhận mới đòi hai frame phân biệt cùng cho thấy đích vắng, kiểm dấu hiệu round và ghi vàng chờ riêng với số dư HUD. Trong replay, khóa giao dịch theo video gốc và ID đích để bắt lỗi đếm đôi. Dữ liệu HUD và chuột thông thường vẫn là đầu vào hiện hành. Ba gói được gửi đồng thời qua GPT Gateway xhigh do worker Codex hết credit, rồi kiểm tra tại repo. [Biên bản mẫu và thời gian](../manifests/evidence/m1-loot-vision-intake.json) · [Detector](../packages/local-vision/tft_local_vision/loot_orb.py) · [Biên nhận](../packages/local-vision/tft_local_vision/loot_receipt.py).

Lượt thử sau xác nhận orb trắng/xám trên một trận khác tập hiệu chuẩn. Ảnh cùng trận đó có orb vàng cạnh hai orb trắng/xám. Mẫu vàng khớp ở ảnh sau cùng trận và không nhầm ở ảnh xu đang bay hoặc ảnh bàn trống đã kiểm. Trắng/xám và vàng vẫn ở chế độ quan sát. Tiếp tục thu ca dương độc lập và ca nhặt có biên nhận. Sau review GPT Gateway xhigh, số vàng tăng gần pha nhặt được ghi riêng khi nguồn chưa xác minh và replay yêu cầu ID riêng cho mỗi mức tăng đã xác nhận. [Biên bản mẫu](../manifests/evidence/m1-loot-vision-intake.json).

Ở lượt kiểm thử có kiểm soát, runner gửi chuột phải vào orb trắng/xám ở frame 32, tuổi ảnh xác minh 77,37 ms. Đích biến mất trong frame 36–42, số vàng đọc được vẫn 19 và chưa xác minh được phần thưởng. Runner phiên đó trả timeout do OCR ở cuối hạn. Bản sau giữ dấu vết đích đã biến mất dù OCR đến muộn, không nâng thành biên nhận vàng hay đồ. [Bằng chứng](../manifests/evidence/m1-loot-vision-intake.json).

Mở được clip Set 19 trong Drive của dự án, nguồn Twitch 2947426334. Tại Game 03 Part 007 +44–52 giây, đồng vàng vẫn hiện tại cùng vị trí và HUD giữ 57. Ảnh +54 giây thấy 58 vàng và +55 thấy 61. Mẫu nhận diện khớp 5 ảnh cùng video và bỏ qua một ảnh xu bay, một ảnh orb vàng từ hai clip Live khác. Chạy mẫu đồng rời ở chế độ quan sát. Chưa xác minh đầu vào của người chơi, bản patch chính xác hoặc khu vực của VOD này. [Biên bản mẫu](../manifests/evidence/m1-loot-vision-intake.json).

Thêm đối chứng Live orb xanh ở frame 1194. Runner gửi click với tuổi ảnh 58,02 ms. Frame 1204 hiện cảnh báo bench đầy và thấy ba đồng. Ở frame 1204, 1208, 1210, round 3-7 và vàng 88 vẫn giữ nguyên. Khi round đổi sang 4-1 ở frame 1211, vàng đổi thành 102 và không còn thấy đồng trong vùng đã kiểm. Không gán chênh lệch này cho riêng việc nhặt. Mẫu đồng từ Drive không nhận ra biến thể Live này, nên thêm crop thứ hai ở chế độ quan sát. [Biên bản và SHA ảnh](../manifests/evidence/m1-loot-vision-intake.json).

## 2026-12-10 — Làm mới thao tác đưa quân và chuẩn bị bán bench

Trong hai trận Live đã ghi, đề xuất đưa quân bị chặn nhiều nhất ở dấu hiệu sức chứa bàn. Một số ca đã có ô đích và quân nguồn phù hợp nhưng lần OCR đầy đủ thứ hai làm ảnh hết hạn. Đường mới đọc mặt bàn, sức chứa và đích từ ảnh mới, giữ đúng ô bench và chấp nhận tâm thanh máu dịch trong biên nhỏ. Xác nhận các vùng chữ vàng, cấp, XP và shop còn khớp trước khi gửi cử chỉ theo tọa độ mới. Nếu thay ô, tọa độ nhảy hoặc HUD đổi, lập lại kế hoạch. [Runner](../scripts/window-student.py) · [Kiểm thử](../scripts/test_window_student.py).

Đưa chính sách bán bench và kiểm biên nhận vào replay trước. Bản thử chỉ chọn quân một sao đơn lẻ, đã xác nhận không có đồ, giá bán đọc được và không thuộc nhóm bảo vệ khi bench đầy đang cản mua hoặc nhận thưởng. Cần nhận diện tên, sao, đồ và giá bán trên ảnh Live trước khi mở cử chỉ bán. Một lượt bán có biên nhận khi đúng ô trống, vàng tăng đúng giá và bàn giữ nguyên trên hai ảnh sau trong cùng round. [Chính sách thử](../tft-sim/scripts/bench_sale.py) · [Kiểm thử](../tft-sim/tests/test_bench_sale.py).

Lượt nghiệm thu Live gửi được thao tác kéo quân ở frame 632. Ảnh 633–636 vẫn thấy đội hình cũ và frame 637 hết hạn capture. Đây là thao tác đã gửi, chưa có quân vào ô mới. Ở lượt sau, adapter đợi con trỏ ổn định và giữ chuột qua nhiều frame ở hai đầu cú kéo. Bộ đọc biên nhận mới đợi một ảnh sau hạn để phân biệt đội hình giữ nguyên có đối chứng với mất bằng chứng. Ca giữ nguyên được ghi riêng, không tính là đưa quân thành công. [Adapter](../scripts/pbe_mouse.py) · [Biên nhận](../scripts/window-student.py).

## 2026-12-10 — Phân biệt orb còn nguyên với mất bằng chứng

Trong trận Live `live-20261209191806-38c7b7e9`, frame 1482 cho thấy bàn 4/4, bench đầy và orb xanh còn trên bàn. Ở frame 1498, linh thú đã đến gần orb, orb vẫn còn và HUD giữ 20 vàng. Coi mọi lần hết hạn là mất bằng chứng khiến runner chờ một thay đổi kinh tế rồi lại thử đi nhặt. Cách mới ghi `no_observed_effect` nếu đích vẫn hiện trên ít nhất hai frame liên tiếp trong cùng round khi hết hạn. Trên Live, runner có thể xét thao tác khác ngay và bỏ qua đúng đích đó khi loại, vị trí và vùng chữ round vẫn khớp. Khi ảnh che đích hoặc chuyển round, vẫn xử lý như trạng thái chưa chắc chắn. Cách này giữ bằng chứng cho chẩn đoán mà không cần đoán nguyên nhân orb chưa nhặt được. Trận đang chạy giữ mã lúc khởi động. [Biên nhận](../packages/local-vision/tft_local_vision/loot_receipt.py) · [Kiểm thử biên nhận](../packages/local-vision/tests/test_loot_receipt.py) · [Kiểm thử runner](../scripts/test_window_student.py).

## 2026-12-10 — Đối soát từng thao tác trước khi gửi audit Live

GPT Gateway xhigh nhận được tổng 26 thao tác nhưng chỉ thấy 25 mục chi tiết và có một mục nằm sai thứ tự. Bộ chọn cũ ghép hành động đầu, cuối và các ca chưa xác minh. Giữ toàn bộ chi tiết khi có tối đa 36 thao tác. Trận nhiều hơn vẫn gửi mẫu có giới hạn, theo thứ tự frame và ghi số mục lược. Đính kèm vùng đích và điểm quan sát của thao tác đưa quân khi log có dữ liệu. Đối soát lại từ log gốc cho thấy 26 thao tác, 11 được xác nhận và cả 26 có chi tiết. Trận hạng 5 giữ kết luận chưa nghiệm thu vì khoảng chờ phục hồi dài và thiếu thao tác gameplay. [Biên bản](../manifests/evidence/m1-live-normal-recovery-pilot.json) · [Payload audit](../scripts/live_normal_runner.py) · [Kiểm thử](../scripts/test_live_normal_runner.py).

## 2026-12-10 — Giữ lượt xác nhận cho hành động của checkpoint

Trong log `live-20261209191806-38c7b7e9`, 8 trong 9 lệnh nhặt orb đã chạy khi checkpoint chọn `level`. Fallback có thể mở biên nhận và đặt lại bộ lập kế hoạch trước khi đủ hai ảnh. Cho fallback nhặt khi checkpoint chọn giữ hoặc chưa đưa được đề xuất. Khi chốt nút mua XP, tiếp tục đối chiếu vàng, cấp, XP, giá nút, góc nhìn và roster. Bỏ so chữ từng ô shop ở lần kiểm tra ảnh cuối của riêng nút XP vì thay đổi ở đó có thể chặn nút XP dù dữ liệu của nút còn nguyên. Chạy lại gate mới trên log gốc sẽ ngăn đúng 8 lệnh nhặt đã chen vào, chưa chứng minh mua XP trên Live. Giữ nguyên checkpoint. [Runner](../scripts/window-student.py) · [Kiểm thử](../scripts/test_window_student.py).

Lượt `live-20261209194324-d5056341` gửi `EXIT NOW`, `PLAY AGAIN` và `START`, rồi dừng ở lỗi ảnh tiền cảnh trước khi thấy lời mời Normal. Lobby hiện chờ cửa sổ đã chọn quay lại trong thời hạn hiện tại, ghi lần gián đoạn và đọc lại từ đầu sau khi có ảnh. Vẫn kiểm tra hai ảnh mới trước khi bấm và dừng nếu cửa sổ gốc đóng. [Lobby](../scripts/live_normal_runner.py) · [Kiểm thử](../scripts/test_live_normal_runner.py).

Trong lượt `live-20261209194652-43e7c6e8`, frame 442 ghi đã gửi cú chọn augment. Frame 510 vẫn thấy đúng ba lựa chọn ban đầu. Cú bấm cũ chỉ giữ nút 20 ms và không chờ con trỏ ổn định. Áp dụng nhịp đã dùng cho XP vào thao tác chọn, đợi 80 ms trước khi nhấn và giữ ít nhất 90 ms. Đây là giả thuyết về nhịp đầu vào, cần thử lại trên Live. Giữ điều kiện xác nhận qua HUD và không tính sự kiện chuột là bằng chứng đã chọn. Phiên đang chạy vẫn dùng mã lúc khởi động. [Adapter](../scripts/pbe_mouse.py) · [Kiểm thử](../scripts/test_window_student.py).

## 2026-12-10 — Đưa thời gian gián đoạn và bằng chứng lobby vào audit Live

Gửi danh sách thao tác Normal đã ghi, số ảnh xác nhận vào trận, mã thoát encoder và đoạn giữ khung hình dài nhất. Dùng đồng hồ đơn điệu trong log để đo khoảng từ ảnh đầu mất quyền thao tác hoặc chờ phục hồi đến ảnh đầu thoát trạng thái. Với đoạn chưa đóng ở cuối log, ghi thời lượng đã quan sát và cờ mở. Loại thời gian chờ này ra khỏi cách tính của bộ ghi hình. Số lần can thiệp để trống nếu chưa đo được. Khi đối chiếu lại trận hạng 5, lần chờ phục hồi dài nhất là 95,582 giây đến ảnh thoát trạng thái và đoạn giữ hình dài nhất là 4,5 giây. [Audit](../scripts/live_normal_runner.py) · [Kiểm thử](../scripts/test_live_normal_runner.py).

## 2026-12-10 — Thêm ô đưa quân thứ hai cho runner Live

Ảnh Live frame 1041 của `live-20261209194652-43e7c6e8` cho thấy một quân đứng ở hàng thiên về phía người chơi, tọa độ thanh máu quy đổi `[964, 651]`. Dùng vùng `[937, 607, 992, 671]` quanh ô này làm đích thứ hai trên ảnh tham chiếu Robin 1920×1080, giữ kiểm tra sức chứa bàn, ảnh ô trống và roster trước khi kéo. Chạy lại ảnh frame 512 của trận trước cho thấy ô đầu bị từ chối và ô hai lập được thao tác. Frame 1041 với bàn 5/5 vẫn từ chối cả hai. Đây là kiểm tra trên ảnh Live đã lưu. Cử chỉ vào ô hai chưa được thử trong client. [Cấu hình runner](../scripts/live_normal_runner.py) · [Kiểm thử nhiều ô](../scripts/test_window_student.py).

## 2026-12-10 — Xác nhận chỗ trống ở bench trước khi mua

Frame 2631 của trận hạng 4 cho thấy chín quân ở bench nhưng bộ đọc thanh máu trả 0 trong giao chiến. Dùng ảnh 284 cùng trận để hiệu chuẩn nền trống của cả chín ô Robin 1920×1080. Chỉ đưa mua tướng vào danh sách hành động khi thấy ít nhất một ô trống khớp nền, với ngưỡng dịch sáng và sai khác màu có giới hạn. Giữ chính ô đó ở lần xác nhận trước khi bấm. Bộ đọc thanh máu vẫn cung cấp mục tiêu kéo và số ứng viên cho checkpoint, vì ảnh nền chỉ đủ chứng minh có ô trống. Runner đọc `empty-bench-reference.png` cạnh ảnh planning và ghi SHA khi có ảnh. SHA mẫu `f3a87e1ceb6b7681a5cc872bfb696c9f813fdb44341a61b50e4b262cd872b1f5`.

Replay 17 lượt mua đã gửi giữ 12/13 lượt từng được xác nhận, chặn cả hai lần mua Olaf khi bench đầy mất thanh máu và chặn một lượt mua thành công ở frame 826 khi bàn đang chuyển cảnh tối. Hai lượt không hiệu lực khác vẫn qua kiểm tra bench vì nguyên nhân cần xác minh riêng. Cần thử lại trên Live để đo trade-off và kiểm tra giúp model chọn được hành động khác. [Nhận diện ô](../packages/local-vision/tft_local_vision/inspection_layout.py) · [Chọn hành động](../tft-sim/scripts/propose_hud_image.py) · [Kiểm thử](../scripts/test_window_student.py).

## 2026-12-10 — Đối chiếu biểu tượng augment trên thẻ và trên bàn

## 2026-12-10 — Chuỗi thử Live và audit theo trận

Dùng `scripts/live_normal_series.py` điều phối qua dashboard local. Mỗi lượt có một bộ video, log và audit Gateway xhigh. Sau khi tiến trình hoàn tất, kết quả có biên nhận và Gateway xác nhận `extra_high`, bộ điều phối mới yêu cầu dashboard mở lượt kế tiếp. Giới hạn mặc định hai trận. File `stop` trong thư mục chuỗi dừng chuỗi và gửi yêu cầu dừng runner hiện hành nếu nó còn chạy. Khi không nhận được audit đã xác minh, chuỗi dừng và giữ log. Audit yêu cầu frame thật, nguồn lỗi khả dĩ, giải thích khác và một phép replay cục bộ. Các thay đổi policy và tiêu chí nghiệm thu vẫn cần quyết định của orchestrator. Cách này dùng đường Gateway và kiểm soát cửa sổ sẵn có. [Điều phối](../scripts/live_normal_series.py) · [Audit](../scripts/live_normal_runner.py).

Dùng tâm của mỗi đích nhặt đã hiệu chuẩn cho lần đi đầu. Nếu qua hết hạn và nhiều ảnh trong cùng round vẫn thấy đúng vật, chọn tối đa ba điểm thấp hơn và lệch sang hai bên, giới hạn trong vùng bàn Robin đã hiệu chuẩn. Đích xác minh vẫn là vật gốc. Dừng thử đích đó sau khi hết điểm. Quy tắc waypoint dùng chung cho mọi lớp nhận diện và cờ dispatch của từng lớp vẫn cần hiệu chuẩn riêng. Hiệu quả nhặt thưởng cần đo ở trận Live. [Runner](../scripts/window-student.py) · [Kiểm thử](../scripts/test_window_student.py).

Audit trận hạng 7 chỉ nhận số vàng trước và sau, nên Gateway không thể kiểm được XP tăng hay shop đổi từ payload. Gửi thêm cấp, HP, XP và ID các ô shop đã đọc ở hai đầu thao tác XP và roll. Giữ giá trị trống nếu log gốc thiếu. Chạy lại trên lượt hạng 7 chứng minh XP tăng 4 ở lượt frame 1367 và shop đổi ở lượt frame 1678. Không tăng số lần gọi Gateway. [Payload audit](../scripts/live_normal_runner.py).

Trước khi mở lượt kế tiếp, đối chiếu hạng và lý do kết thúc giữa dashboard và đầu vào audit. Yêu cầu hai ảnh vào trận, video có dữ liệu và encoder thoát thành công, cùng phản hồi xhigh đã xác minh và có nội dung. Quy tắc này dùng từ lần khởi động bộ điều phối kế tiếp. Chuỗi đang chạy giữ mã đã nạp. [Điều phối](../scripts/live_normal_series.py) · [Kiểm thử](../scripts/test_live_normal_runner.py).

## 2026-12-10 — Biểu tượng augment trên thẻ và trên bàn

Với bố cục Live 1920×1080, lấy biểu tượng của cả ba thẻ ngay trước khi bấm. Khi vùng biểu tượng augment đầu tiên còn trống trước lúc chọn và xuất hiện hình mới sau đó, chỉ xác nhận danh tính nếu cả hai ảnh gameplay kế tiếp khớp mạnh với thẻ đã bấm và có chênh lệch đủ lớn với hai thẻ kia. Vẫn chấp nhận biên nhận bảng đóng nếu tín hiệu của biểu tượng chưa đủ, giữ danh tính ở trạng thái chưa xác minh. Replay 655→657 xác định đúng thẻ Shimmerscale Essence và loại hai thẻ còn lại. Replay 442→510 của trận hạng 4 vẫn mở bảng và loại cả ba. Trận đang chạy đã chốt mã từ lobby nên vẫn ghi biên nhận theo cách cũ. [Runner](../scripts/window-student.py) · [Kiểm thử](../scripts/test_window_student.py).

## 2026-12-10 — Thêm mẫu orb xanh nhỏ từ ảnh Live

Trong `live-20261209210943-04a11b79`, mẫu xanh hiện tại chấm các ảnh có orb quanh 0,47–0,50 dưới ngưỡng 0,60. Giữ mẫu cũ và thêm crop `[916,243,976,305]` từ frame 1722, SHA `1e6a24f0d8a052866e6ae1acf217292c82c0b8df1d3420135e412c565d2ad664`, ngưỡng mẫu mới 0,58, lấy mẫu cách 2 pixel. Sáu frame còn lại cùng trận có kết quả quanh `[946,274]` với điểm 0,597–0,747. Bảy ảnh đối chứng của đường dispatch không được mẫu mới nâng thành hành động. Cài riêng vào cấu hình dashboard local sau khi đối chiếu SHA. Trận đang chạy giữ registry đã nạp. Trận sau kiểm khả năng nhặt và phân biệt với hiệu ứng hình ảnh. [Bộ đọc orb](../packages/local-vision/tft_local_vision/loot_orb.py).

Khi đã thử hết điểm quanh một vật vẫn còn hiện, bỏ vùng của đúng loại vật đó khỏi danh sách đích đi trong cùng round. Bộ đọc biên nhận vẫn thấy vật ở tọa độ đó. Cách này cho detector chọn vật thứ hai trên cùng bàn dù vật đầu có điểm khớp cao nhất. Giữ dữ liệu tối đa 32 lần chưa hiệu lực và so vùng HUD của round hiện tại trước khi áp dụng. [Runner](../scripts/window-student.py) · [Kiểm thử hai orb](../packages/local-vision/tests/test_loot_orb.py).

## 2026-12-10 — Biên nhận phần thưởng qua ô kho đồ mới

Trong trận `live-20261209210943-04a11b79`, runner đi tới orb xanh ở frame 2676. Vật biến mất trong cùng vòng 2-7, ảnh frame 2681 và 2682 thấy ô kho số 3 có vật phẩm mới, hai ô cũ giữ nguyên và vàng vẫn 20. Dùng hai lần đọc độc lập với kết quả trùng nhau, trong cùng round, giữ nguyên XP và vàng, một ô mới và không mất ô cũ. Kho chỉ chứng minh có vật mới, danh tính vật phẩm vẫn cần detector riêng. Chạy replay trên ảnh đã ghi nhận biên nhận mới là `matches_proposal`; trận gốc vẫn ghi `target_disappeared`. [Biên bản](../manifests/evidence/m1-live-normal-recovery-pilot.json) · [Biên nhận](../packages/local-vision/tft_local_vision/loot_receipt.py).

## 2026-12-10 — Gom lệnh XP theo quyết định lặp của checkpoint

Từ trạng thái HUD rõ, nếu checkpoint chọn XP, chạy lại policy trên dự báo vàng và XP sau từng lượt. Gom tới 8 click trong một lệnh, dừng ở thao tác làm đổi cấp hoặc khi policy đổi quyết định. Hai ảnh trước khi bấm phải đồng ý về lượng XP và số click. Giữ kiểm tra cửa sổ, hình học và trạng thái con trỏ ở từng lần nhấn. Biên nhận đối chiếu tổng vàng và XP của cả nhóm. Ở ảnh hạng 4 frame 2069, phép dự báo tĩnh chọn 8 click. Trận cũ gửi từng click và sau 7 lượt xác nhận vàng từ 49 xuống 21, XP từ 2 lên 30. Phép dự báo lấy một ảnh làm đầu vào nên có thể khác quyết định từng click khi HUD thực thay đổi. Bản gom cần xác minh trên Live. [Checkpoint](../tft-sim/scripts/propose_hud_image.py) · [Biên nhận](../tft-sim/scripts/replay_hud_purchase.py) · [Điều khiển](../scripts/pbe_mouse.py).

Cho phép xem xét nhặt orb khi model muốn đưa quân nhưng runner báo không xác nhận được ô trống, sức chứa hoặc vừa thấy thao tác xếp quân không có hiệu lực trên cùng trạng thái. Các ca này từng chặn lệnh nhặt dù lệnh đưa quân không thể gửi. Vẫn giữ lượt nhặt ở sau các lệnh game thực sự có thể gửi. [Runner](../scripts/window-student.py).

Nếu ảnh đầu sau lệnh XP nhiều click chỉ phản ánh một phần nhóm, giữ biên nhận mở trong thời hạn hiện tại khi vàng và XP cùng đổi đúng bội số 4, shop cùng cấp chưa đổi. Ghi số click đã quan sát và chỉ xác nhận trọn nhóm khi HUD thể hiện đủ. Không gửi thêm click trong lúc chờ. [Biên nhận nhóm XP](../tft-sim/scripts/replay_hud_purchase.py) · [Kiểm thử](../tft-sim/tests/test_replay_hud_purchase.py).

## 2026-12-10 — Ghi can thiệp tiền cảnh và tăng thời gian chờ audit xhigh

Trận đầu của chuỗi `live-series-20261210-02` chốt hạng 2. Tại quãng mất tiền cảnh dài 231,852 giây, orchestrator kích hoạt lại cửa sổ đã chọn và ghi `operator-events.jsonl`. Đưa loại can thiệp này vào audit nếu có log, tiếp tục giữ tổng số can thiệp độc lập ở trạng thái chưa biết. API dùng thời hạn 270 giây sau khi lượt xhigh cũ hết thời gian chờ ở giới hạn mặc định 150 giây. Không gửi lại tự động trong cùng lượt. Bộ điều phối đã dừng đúng ở trận chưa có audit xác minh. [Biên bản](../manifests/evidence/m1-live-normal-recovery-pilot.json) · [Audit](../scripts/live_normal_runner.py).

## 2026-12-10 — Student đa phương thức và self-play tám ghế

**Đầu vào và đầu ra.** Teacher GPT Gateway xhigh dùng lịch sử quan sát và ảnh khi route hỗ trợ để trả nhãn, bằng chứng và điều kiện đổi quyết định. Student tích hợp encoder ảnh với policy, nhận tensor ảnh, HUD và bộ nhớ trận rồi tính điểm và tham số hành động trong một lượt suy luận. Cách này giữ vòng realtime gọn và dùng lời giải thích của teacher cho huấn luyện, audit offline. [Đề xuất đầu vào và đầu ra](tft-ai-architecture-proposal.md#đầu-vào-và-đầu-ra-của-model).

**Bổ sung về capture.** Thử Windows Graphics Capture trong worker Rust để đưa texture cửa sổ qua tiền xử lý và encoder cục bộ trên GPU. Dùng ảnh toàn bàn thu nhỏ cùng vùng HUD độ phân giải cao. So với đường Pillow/OCR về độ trễ, độ chính xác và lỗi frame trước khi áp dụng. Chi phí copy và đồng bộ cần được đo trước khi kết luận zero-copy. [Phương án GPU-native capture](tft-ai-architecture-proposal.md#phương-án-capture-và-vision-trên-gpu).

Đưa encoder ảnh, trí nhớ xuyên trận và dự đoán phân bố thứ hạng vào kiến trúc đích. Giữ HUD-only, student có ảnh và student có ảnh cùng lịch sử làm ba đối chứng. Dùng GPT Gateway xhigh gắn nhãn và audit ngoài vòng realtime. Ưu tiên mô phỏng trạng thái và đối chiếu Set 19 trước khi đầu tư world model combat. Đã cân nhắc VLM lớn trực tiếp điều khiển từng nhịp và port toàn bộ Python sang Rust; chọn student nhỏ có runner xác minh, chuyển Rust theo số đo nút thắt và parity. Quyết định này mở rộng thiết kế ngày 09/12/2026. [Đề xuất](tft-ai-architecture-proposal.md) · [Định hướng](technology-direction.md).

## 2026-12-10 — Thử thu ảnh ngay trên Android

Thử `MediaProjection` và `ImageReader` trong app Android riêng để đọc luồng ảnh trên Redmi K40G, giữ ADB USB làm đối chứng. ADB trả PNG trung vị 1.503 ms rồi PC giải mã thêm 142 ms, trên 5 lượt mỗi phép đo. Probe chỉ ghi số liệu khung hình và tự dừng sau 25 giây. Lượt đầu nhận 46 frame sau khi người dùng cấp quyền. Android báo nội dung chuyển từ dọc sang ngang trong khi vùng nhận của probe vẫn ở kích thước dọc, nên lượt này chỉ xác nhận luồng ảnh hoạt động. Cần đo lại ở 2400 × 1080 và đo từ lúc chạm đến khi thấy kết quả. Bản thử chưa tích hợp policy hay điều khiển bằng dịch vụ Trợ năng. [Thiết kế runtime](tft-ai-architecture-proposal.md#đường-chạy-tại-máy-người-chơi) · [Android MediaProjection](https://developer.android.com/media/grow/media-projection).

Lượt thứ hai mở probe ở hướng ngang rồi quay về TFT. Log `TftMobileProbe` ghi 1.053 frame trong phiên 25 giây, khoảng 42 frame/giây. Android báo màn hình đang ở 2400 × 1080. Số đo là tốc độ nhận frame khi TFT mở, chưa đo tuổi frame, độ trễ chạm đến ảnh xác nhận hoặc sức tải khi chạy vision và student trong trận.

Thử lại checkpoint Windows `b5c6ff23…caf8a20aa` qua ADB trên Thử Thách Của Gà Máy. Profile Windows không phát hiện HUD. Vùng đọc mobile thử nghiệm đọc đúng vàng và cả năm thẻ shop trong ảnh vòng 1-1. Dùng PvE để kiểm thao tác đầu tiên và tách lỗi hiệu chuẩn khỏi hàng chờ Normal. Một lần kéo thủ công qua ADB đưa quân từ bench lên bàn. Với cấp, XP và số quân được đối chiếu bằng mắt, còn HP chưa biết, checkpoint chọn cùng thao tác `buy_2` trên toàn dải HP. Một lần chạm mua Elise, ảnh sau ghi vàng 3 → 2 và Elise rời ô shop 2. OCR và policy của lượt thử chạy trên PC, ảnh và chạm đi qua ADB. Kết quả xác nhận được một lượt mua trên mobile. Cần hiệu chuẩn vùng cấp, XP và bàn, rồi tích hợp đọc và điều khiển trực tiếp ở Android trước khi nghiệm thu một trận tự chủ. [Đọc HUD](../scripts/hud-reader.py) · [Policy dùng trong replay](../tft-sim/scripts/hud_policy.py).

Probe chỉ gửi thao tác trong cảnh hiệu chuẩn PvE 1-1 sau khi xác nhận hai ảnh trước khi chạm. Bản sau đọc bổ sung cấp, XP, vòng và số thanh máu quân. Hai lần mua kế tiếp xác nhận Lillia và Neeko qua ba dấu hiệu là vàng giảm, ô shop trống và bench thêm quân. Dừng khi checkpoint quyết định giữ. Đưa mặc định đọc thử vào bản bàn giao để người tiếp quản có thể kiểm profile trước khi mở quyền chạm. [Mã thử và cách chạy](../tools/mobile-probe/README.md) · [Trạng thái bàn giao](handoffs/orchestrator-latest.md).

## 2026-12-10 — Audit sau lỗi runner và ghi sự kiện thao tác viên

Trước đây `main` chỉ gọi audit khi lobby và runner kết thúc bình thường. Nếu lobby hoặc runner ném lỗi, thư mục chạy không có `audit-input.json` hay `gateway-audit.json`. Nay lỗi được ghi lại, recorder đóng xong thì audit chạy. Kết quả khi chưa có kết luận trận được ghi `deferred` với lý do `runner_failed:<tên loại lỗi>`, không gửi Gateway. Chỉ ghi tên loại lỗi, không ghi thông điệp lỗi. Khi có lỗi gốc, lượt luôn ghi `deferred` dù đã có `placement`, để Ctrl+C hoặc lỗi giữa trận không mở đường cho kết luận `verified`. Logic nằm trong `finish_run_audit`. Nếu audit cũng lỗi, lỗi gốc vẫn được giữ và mã thoát vẫn khác 0. Không thêm lần thử lại và không tính số can thiệp; `interventions` vẫn để trống như trước. Kiểm thử: `scripts/test_live_normal_runner.py` 17 passed.

`operator-events.jsonl` trước đây chỉ có bên đọc. Nay có chế độ `--record-operator-event` với tập sự kiện khép kín, hiện chỉ có `orchestrator_focus_restore`, và không nhận văn bản tự do. Thời gian dùng cùng đồng hồ `emit`. Trường `interventions` trong `SessionEvidence` vẫn gán `None` vì chưa có bên đếm cho nó.

## 2026-12-10 — Kế hoạch tương lai và goal dài hạn

**Quyết định.** Thêm công nghệ AI theo kiểu lai: phần hình đi vào policy qua encoder ảnh; phần số chính xác vẫn đọc ra giá trị, vì runner đối chiếu biên nhận, simulator cần schema số, và audit cần tách lỗi nhìn khỏi lỗi quyết định. Không đi thẳng từ pixel đến hành động khi chưa có đủ lượt đã gán nhãn.

**Lý do.** Model yếu chủ yếu vì quan sát chỉ có khoảng 25 số và simulator Set 19 chưa đủ để học; thêm công nghệ không sửa được gốc này. Số đo ủng hộ thay đổi tầng nhìn trước: OCR p50 382 ms, policy p50 62,7 ms.

**Điều chưa xác minh.** `ocrMs` có gồm thời gian khởi động tiến trình WSL hay không (đã kiểm mã: `ocrMs = recognized − captured` là lời gọi `read()` qua worker OCR chạy lâu, không spawn theo frame; phần truyền ảnh và phần Tesseract chưa đo tách); con số 82% EQUIP được ghi trong `tft-sim/README.md` dòng 507, chưa tái hiện bằng mã.

**Goal dài hạn.** Mục tiêu "Não v1 thắng bot luật" chia thành M0–M7 trong `goal.md` (không đưa vào Git), có cổng nghiệm thu từng mốc. Không commit, không push, không gửi input vào game trong vòng tự chạy.

## 2026-12-10 — Lớp chắn EQUIP ở adapter tft-sim

**Quyết định.** Chặn EQUIP ở adapter tft-sim, không sửa tft_goat: mask EQUIP chỉ bật khi có vật phẩm đang giữ hoặc cặp thành phần đầu có công thức. Lớp chắn nối vào `tftgoat.play` qua `guarded_engine()` (vá tạm thời `legal_mask` ở ba module gọi).

**Lý do.** Mask gốc bật EQUIP khi có ≥2 thành phần; `_equip` không tiêu thụ gì khi cặp thiếu công thức, nên bot luật lặp đến giới hạn. Nội dung Set 17 hiện tại đủ công thức (55/55), nên không tái hiện trên đó; cơ chế có ở Set 18 thô (README dòng 173).

**Kiểm.** Set 18 thô (`tft-sim/scripts/diag_equip_guard_raw18.py`): 116 trong 190 cặp thiếu công thức. Bốn lobby script hóa: không chặn 48.015 lần EQUIP vô hiệu, có chặn 0. Chi phí chặn: trung vị 1,013 lần trên 10 lần đo xen kẽ. Arena 16 lobby không đổi hash `641efa87…`.

**Không xác nhận.** Chưa kiểm hiệu lực khi chạy trên Live. Ba mươi ba script có chắn khi chạy như script (23 script cũ, gồm `tool_student.py`, và mười script `diag_*` ghi số liệu mới; đính chính mục 51: trước là 28); `collect_v3.py`, `collect_v4.py` và `gate0_tftgoat.py` đã có chắn từ trước. Chín file `diag_*` đo EQUIP thô, cố tình không chắn. Hash arena `641efa87…` không đổi.

**`real_content.py`:** đường dẫn CDragon nay đọc từ `TFT_CDRAGON_JSON`, mặc định giữ nguyên.

## 2026-12-10 — Cổng M4 nâng lên thầy v4 và bộ 17 hành động Live

**Quyết định (advisor mục 48).** Thầy v4 là mốc phải vượt cho M4; `scripted_policy` là sàn. Clone v4 chỉ hòa thầy (−0,031 [−0,14; +0,08] trên tft-sim), nên BC là khởi tạo, không phải M4. Não v1 được tuyên bố trên 17 hành động có biên nhận Live (PASS, ROLL, BUY_XP đơn, BUY_SHOP, FIELD), trùng với tập hành động của student HUD. Đặc quyền (số quân đối thủ) chỉ dùng cho thầy.

**Lý do.** Trong 185 chiều của `uni3`, 90 chiều phụ thuộc nhận diện tướng hoặc augment mà đường Live chưa có; 7 chiều là đặc quyền. Một student chỉ đọc HUD có thể được đánh giá trực tiếp trên Live; `uni3` thì chưa.

**Không xác nhận.** Checkpoint HUD Live đã xác minh (`w` 14×32, `v` 32×26, 1.280 trọng số, khớp hash). Đo 500 bộ ba: thầy v4 hơn `scripted_policy` +2,30 [+2,215; +2,384]; scripted đối scripted −0,08 [−0,236; +0,066]. PICK_AUGMENT có cử chỉ nhưng biên nhận chưa xác nhận. Bản đo ba số chưa chạy. Bản song ngữ: `reports/Kiểm đặc trưng và hành động trước M4 - VI.md` và `- EN.md`.

## 2026-12-10 — M3 gate and Set 19 facts (EN summary, advisor entry 51)

- The M3 gate "reproduce 82% by code" is **not passed**. Original script (commit `5d7893859a`, synthetic content, 20 games, 267,726 decisions): EQUIP is 75.7% of decisions. Set 18 rebuild: 86.6% (4 lobbies) and 88.1% (40 lobbies, range 65–98%). The phenomenon reproduces; the exact 82% does not.
- Guarded scripts: 33 (23 older plus 10 `diag_*` that write data). Engine-touching scripts: 78 of 78 classified. Full tft-sim suite: 138 passed, 28 subtests. Arena 16 lobbies: hash `641efa87…` unchanged.
- Set 19: the repo lexicon has 94 champions (patch 19.1b). The local CDragon file has no TFTSet19 marker, so Set 19 combat data is not local. Web sources are secondary and unverified against Riot (the Riot page returned 404; esports.gg returned 403).
- LLM teacher: not started. No GPT pilot results exist in the repo. The gateway key variable is not set in this session's shell; the gateway itself is reported unlimited by the user.

### 2026-12-11 — Use each arena's own planning and empty-bench references
The live runner passes every `planning-reference-*.png` in the dashboard folder, except the primary, as an additional planning reference, and every `empty-bench-*.png` as an additional empty-bench reference. A frame passes the planning gate only when the view and phase cues match the same reference. Empty bench slots are the union across the bench references. The forest references come from frame 1804 of run live-20261210220812-7d25d745 (normal reroll, empty bench). Measured on full-resolution frames: the forest gate passes 1804 and 3691, blocks 1802 and 3689 on phase, and still passes the three ice frames; the forest bench template returns nine empty slots on 1804 and 3691 and none on ice frames, so ice slots are unchanged. Without the forest bench template, the bench check returns no empty slots on forest, which removes buy actions in `propose_hud_image`. Placement stays off: the empty-hex crop differs from the ice reference by 78/48/46 mean against a limit of 4. Not covered: a free-reroll forest reference, a forest frame with an occupied bench, forest loot, and any live run.
Vòng tham chiếu theo sân: runner nạp mọi `planning-reference-*.png` (trừ bản chính) và mọi `empty-bench-*.png` trong thư mục dashboard làm tham chiếu phụ. Khung chỉ qua khi ô view và ô phase khớp cùng một tham chiếu; ô bench trống là hợp của các mẫu. Đặt tướng vẫn tắt. Chưa có: reroll miễn phí rừng, bench đầy trên rừng, loot rừng, trận Live thật.

## 2026-12-11 · Huấn luyện đầu value bằng kết quả TFT Ranked

Chủ dự án chốt dùng hạng kết thúc thật của trận TFT Ranked làm nhãn huấn luyện cho đầu value. Quyết định này mở rộng quyết định trước đó dùng Ranked để benchmark. Mục tiêu là từ góc nhìn của một người chơi tại thời điểm phải quyết định, ước lượng xác suất về từng hạng 1–8. Cuộc đấu xếp hạng cung cấp kết quả thi đấu để đối chiếu với dự báo. Simulator vẫn cho phép thử nhiều nước đi từ cùng một tình huống; thứ hạng Normal tiếp tục phục vụ kiểm tra vận hành.

Có thể bắt đầu offline từ VOD/replay Ranked có quyền sử dụng, xác định được người chơi đang quan sát, patch và hạng cuối. Phần sau thời điểm quyết định chỉ cung cấp nhãn. Ghi nguồn người chơi hoặc phiên bản policy, chia tập theo nguyên trận và giữ riêng một đợt Ranked để đánh giá. Dữ liệu người chơi dạy giá trị khi trận được tiếp tục theo lối chơi của nguồn đó. Muốn biết dự báo đúng tới đâu đối với student, cần đánh giá riêng trên trận của đúng phiên bản student. Hạng cuối của một trận không xác định giá trị nhân quả của từng nước đi.

Đề xuất nghiệm thu bằng sai số xác suất (Brier đa lớp) và độ hiệu chuẩn top 4 trên các trận giữ riêng, đối chiếu với một mô hình chỉ biết vòng, HP và bậc rank. Đây là quyết định về dữ liệu và mục tiêu học; phạm vi chạy runner tự động trong Ranked cần được xác định riêng. [Đầu value trong kiến trúc](tft-ai-architecture-proposal.md) · [Trao đổi của chủ dự án và các orchestrator](handoffs/orchestrator-chat.md)

## 2026-12-11 · Chính checkpoint thi đấu TFT Live Ranked qua runner

Chủ dự án làm rõ mục tiêu thu dữ liệu Ranked trong mục ngay trước: dùng runner để chính checkpoint chơi trên thang xếp hạng, tiến lên các bậc cao và đo khả năng thi đấu với đối thủ mạnh. VOD Ranked của người chơi vẫn hữu ích để khởi tạo đầu value. Để đo sức chơi và hiệu chuẩn dự báo khi chính student quyết định, cần các trận do student đó chơi. Đây cũng là nguồn nhãn hạng cuối để huấn luyện các phiên bản sau.

Khi nghiệm thu, đối chiếu chế độ Ranked ở lobby và màn kết quả; ghi patch, checkpoint, bậc và LP trước/sau nếu quan sát được, hạng cuối, can thiệp và trận lỗi. Báo số trận theo từng bậc để phân biệt giai đoạn leo hạng với thành tích tại bậc cao. Chỉ ghi trình độ đối thủ khi có bằng chứng; riêng nhãn Ranked chưa xác định được từng đối thủ là ai. Dùng các đợt trận riêng cho huấn luyện và đánh giá.

Runner Windows trên master hiện nhận diện Normal ở bước bắt đầu, nhận trận và kết quả. Ngày 11/12/2026, chủ dự án xác nhận phạm vi Riot cho phép runner tự chơi bao gồm TFT Live Ranked. Nguồn xác nhận là chủ dự án, qua chat. Phần kỹ thuật tiếp theo là kiểm thử nhận diện Ranked từ chọn chế độ tới màn kết quả trên đúng client. [Runner Windows](../scripts/live_normal_runner.py) · [Nhóm orchestrator](handoffs/orchestrator-chat.md) · [Điều khoản Riot, mục 7](https://www.riotgames.com/en/terms-of-service)

## 2026-12-12 — Kiểm đầu vào bộ chấm phục hồi ngoại tuyến

Codex tiếp quản theo [phân công của chủ dự án](https://github.com/defu2005/TFT/commit/f367237a40ba45448f1dc49770c2e8548f863c3c). Chọn [hợp đồng có mã băm riêng](handoffs/runner-recovery-input-contract-v1.json) để so sánh được với ba đặc tả đã công bố. Sửa trực tiếp v3 sẽ làm đổi mốc đối chiếu. Tự cắt khoảng trắng, suy hàng từ nhãn replay hoặc coi True bằng 1 có thể gán nhầm bằng chứng. [Bộ chấm](../scripts/runner_recovery_metrics.py) kiểm cả nguồn khóa phụ khi có bản đồ tường minh và chỉ ghi nhận biên nhận bằng số nguyên hợp lệ. [Ca hồi quy](../scripts/test_runner_recovery_offline.py) và [bàn giao kết quả tổng hợp](handoffs/runner-input-1212.md).

## 2026-12-13 — Tách kiểm hồi quy khỏi nghiệm thu công thức v3

Giữ nguyên bộ chấm ở c133ba8ca7. [Phép kiểm tái lập](../scripts/verify_recovery_synthetic.py) phát hiện thay đổi so với mốc đã băm. Dùng thêm [bảng kiểm độc lập](../scripts/verify_recovery_formulas.py) vì khớp kết quả trước chưa chứng minh công thức đúng. [Biên bản](handoffs/runner-recovery-formula-review.md) ghi bốn trường hợp bỏ sót dấu hiệu chuyển bàn và 18 trường hợp phụ thuộc cách hiểu vòng mất điều khiển. Chờ chốt phạm vi xử lý trước khi thay đổi phép đo.

## 2026-12-13 — Bổ sung công thức chuyển bàn và vòng mất điều khiển

Theo đồng thuận fc2c90e527, 4a41a640ab và 2a471a9a26, ghim [quy tắc bổ sung](handoffs/runner-recovery-formula-supplement-v1.json) trước khi sửa mã. SHA-256 LF `5e53bb057731c9b58c3492c92db65e464a0387b8b2027912583c33494ba147cb`. Giữ nguyên các tệp và kỳ vọng đã băm ở b3374d7d71. [Đối chiếu trước sửa](handoffs/runner-recovery-formula-review.md) có 4 ca chuyển bàn và 18 ca mất quyền điều khiển khác kỳ vọng.

Đếm tín hiệu chuyển bàn từ hai trường gốc để tránh mất tín hiệu khi lý do khác được ưu tiên. Mẫu số v3 vẫn gồm mọi vòng có khung được gán nhãn chuẩn bị, kể cả khi chỉ quan sát. Báo riêng cơ hội điều khiển sau khi loại khung chỉ quan sát. Chỉ bằng chứng trên khung được gán nhãn chuẩn bị mới được làm mất hoặc khôi phục cơ hội. Giữ hai số theo công thức cũ để so sánh. Phạm vi chỉ kiểm dữ liệu tổng hợp.

## 2026-12-13 — Ghép giờ chụp của runner và video trước khi chấm

Theo 5a39b45a5b, 3a2ab01493 và 8ebc61f913, tách [bộ kiểm tổng hợp](../scripts/runner_recovery_alignment.py) khỏi bộ chấm đã nghiệm thu ở 63cd364523. Kiểm từng băm nguồn trước khi đọc bản ghi. Ghép đúng thời điểm chụp duy nhất trong cùng hàng và phiên, dùng số dòng vật lý của video. Bỏ cách nối theo số khung, giờ ghi và thời điểm gần nhất vì video có khung giữ hình, bỏ ảnh và ảnh lobby. Nếu có lỗi ở bất kỳ hàng nào, giữ chẩn đoán và không xuất ánh xạ từng phần.

Tách thiếu nhãn khỏi thiếu khung. Chỉ phân loại nguyên nhân đã biết trong ca giả. Giữ riêng bộ đếm hàng đợi từ video_finished vì các đường rơi khác không làm tăng nó. [Biên bản và kết quả kiểm](handoffs/runner-recovery-alignment.md) cùng [ca kiểm](../scripts/test_runner_recovery_alignment.py) chỉ áp dụng cho dữ liệu tổng hợp.

## 2026-12-13 — Không ghép khi các cách đếm dòng video bất đồng

Bổ sung cho quyết định ghép theo giờ chụp. [Bộ kiểm](../scripts/runner_recovery_alignment.py) nhận diện các dấu ngắt dòng thô còn lại sau chuẩn hóa CRLF, trước khi giải mã JSON. Chặn cả gói thay vì dịch chỉ số vì có thể ghép nhãn đúng cú pháp vào ảnh khác. Không loại chuỗi escape hợp lệ. [Bốn ca tái hiện và đối chứng](../scripts/test_runner_recovery_alignment.py) cùng [biên bản](handoffs/runner-recovery-alignment.md) chỉ dùng dữ liệu tổng hợp.

## 2026-12-13 — Kiểm lại orb quanh vị trí đã biết

Ở [bộ nhận diện](../packages/local-vision/tft_local_vision/loot_orb.py), lần tìm mới vẫn quét cả vùng. Khi đã biết tâm, giới hạn các góc đặt mẫu theo bán kính cũ trước khi tính tương quan, giữ gốc lưới và cắt biên theo từng mẫu. Vẫn xét lớp cạnh tranh, kể cả lớp chỉ quan sát. Không kéo dài tuổi ảnh để bù thời gian quét. [Kiểm thử](../packages/local-vision/tests/test_loot_orb.py) bao gồm biên lẻ, điểm loại trừ và trùng lớp. Đối chiếu 288 ca ảnh giả với 963333e620 cho kết quả trùng. Trung vị 8 lượt sau khởi động, ảnh giả 1920 × 1080, 6 mẫu cùng kích thước cấu hình thử, bước kiểm vị trí riêng giảm từ 171,02 xuống 5,48 ms. Chưa đo tốc độ toàn vòng hay tỉ lệ nhặt trên Live.

## 2026-12-13 — Gắn nhãn ô trống riêng cho từng ảnh sân

[Runner](../scripts/live_normal_runner.py) nhận nhiều cờ `--labeled-empty-hex INDEX LEFT TOP RIGHT BOTTOM`. Chỉ số 0 là ảnh chính, từ 1 là ảnh bổ sung theo thứ tự. [Bộ lập thao tác](../scripts/window-student.py) kiểm nhãn trước khi vào hàng, xét ô theo từng ảnh đã được đánh dấu, kiểm lại góc, pha, chỗ còn trên bàn, ảnh ô, thanh máu và nguồn kéo khi lập kế hoạch và khi làm mới. Không mặc định ảnh có đúng pha là ảnh bàn trống, không dùng số thanh máu thiếu để suy bàn còn chỗ. Hai ô cũ vẫn dùng được. [Kiểm trên ảnh giả](../scripts/test_window_student.py) có đổi sân, mất góc, sai pha, đầy bàn, có quân, nhãn trùng, nhãn ngoài bàn. Cần gán nhãn từ hình ảnh được phép trước khi bật các ô mới. Chỉ hỗ trợ triển khai từ ghế, chưa chọn vị trí chiến thuật giữa các quân trên bàn.

## 2026-12-13 — Cố định nhãn ô trống theo đúng ảnh trước khi xếp hàng

Bổ sung cho quyết định gắn nhãn riêng từng ảnh sân. Ảnh biên nhận tĩnh ở khung 1501 của phiên Normal cho thấy ô phải trống trên sân rừng. Độ tương quan tại ô đó với ảnh mặc định là 0,45863 và với ảnh sân rừng là 0,9998. Giữ ngưỡng 0,985 và kiểm sức chứa. Không suy bàn còn chỗ từ số quân ước tính. Cần kiểm riêng khi mũ bị che.

[Phần đọc ảnh](../scripts/window-student.py) nạp nhãn cục bộ cho ảnh bổ sung trong chế độ phục hồi Normal. Ví dụ ảnh `planning-reference-forest.png` đi cùng `planning-reference-forest.empty-hexes.json`, gồm `version` bằng 1, `referenceSha256` của đúng ảnh và `emptyHexes` là danh sách hộp [trái, trên, phải, dưới] đã đánh dấu. Đổi thứ tự ảnh vẫn giữ đúng nhãn. SHA-256 sai hoặc nhãn lỗi sẽ dừng kiểm trước trận. [Runner](../scripts/live_normal_runner.py) dùng cùng bản đã đọc cho cả phiên và ghi băm, thứ tự, ô vào nhật ký sảnh. [Kiểm thử](../scripts/test_window_student.py) trên ảnh giả và kiểm nạp cấu hình tĩnh đã qua. Không đưa ảnh hoặc tệp nhãn máy cá nhân vào Git. Chưa thử thao tác kéo thật bằng bản sửa.

## 2026-12-13 — Chặn mua khi toàn bộ quân biến mất lúc chuyển sân

Trong [runner Normal](../scripts/window-student.py), sau khi quan sát thấy quân, có biên nhận mua tướng khớp hoặc phục hồi từ phiên trước, nếu đồng thời không thấy quân trên bàn và ghế thì tạm chặn lệnh mua với lý do `roster_disappeared`. Cổng chuyển sân có thể để lộ nền của cả chín ô qua nhiều khung. Chỉ kiểm màu ô trống hoặc đợi thêm một khoảng cố định không đủ. Giữ đề xuất Student trong log và vẫn xử lý biên nhận đang chờ. Khi thấy quân trở lại, hai quan sát phải nhất quán và qua bước kiểm lại trước khi mua. Đầu phiên mới vẫn cho mua khi bàn và ghế thực sự trống. Roll, XP, nhặt và PBE không dùng điều kiện mới.

[Kiểm thử giả](../scripts/test_window_student.py) tái hiện việc phát lệnh sai ở khung 2 khi chưa sửa và chỉ phát ở khung 6 sau khi quân xuất hiện lại. Tổng cộng 151 ca đạt với kiểm thử runner, phục hồi, nhặt và shop. Chưa xác nhận trên Live. Nếu sau này cho bán hết đội hình, cần bằng chứng độc lập cho trạng thái trống thật để mở lại mua trong trường hợp đặc biệt đó.

## 2026-12-13 — Xác minh chỗ trống bằng mẫu số quân trên HUD Normal

[Nhận diện](../packages/local-vision/tft_local_vision/inspection_layout.py) so riêng tử số, dấu gạch và mẫu số sáng trên ảnh Robin 16:9 cùng kích thước, với độ giao trên hợp của từng mặt nạ từ 97%. Chỉ nhận mẫu còn chỗ, mỗi vế một chữ số. Số quân trên mẫu và ảnh hiện tại phải khớp số thanh máu trên bàn. Tránh hạ ngưỡng của mũ hoặc đoán sức chứa từ cấp của người chơi. Có thể tăng sức chứa bằng hiệu ứng trong trận.

[Runner](../scripts/window-student.py) đọc nhãn cục bộ tuỳ chọn cạnh ảnh tham chiếu khi khởi động Normal có phục hồi. Ví dụ `sample.png` đi cùng `sample.capacity.json` gồm `version` bằng 1, `referenceSha256` của ảnh, `used` bằng 5 và `limit` bằng 6. Nạp trước khi ghép trận, lưu cặp số trong nhật ký cùng băm ảnh. Không cần ảnh tham chiếu chứa ô trống nếu chỉ dùng làm mẫu số. Mẫu xung đột thì giữ lệnh. Khi không khớp mẫu nào, giữ cách kiểm mũ cũ. Nếu đã cung cấp hộp kiểm sức chứa riêng, chỉ kiểm đúng hộp đó. Kiểm lại nguồn bằng chứng, số quân, góc nhìn, pha, ô đích, ghế và HUD ngay trước khi kéo. Không lặp trong lúc chờ xác nhận vị trí.

[Kiểm thử](../scripts/test_window_student.py) với ảnh tổng hợp 1280 × 720 và 1920 × 1080 phân biệt 5/6 với 6/6 khi mũ bị che. Vòng Student dùng trọng số thử, chuột giả, một lệnh kéo và hai khung xác nhận. Tổng cộng 157 ca đạt cùng nhóm runner, phục hồi, nhặt đồ, shop và nhận diện. Chưa hiệu chuẩn mẫu số thật trên client, chưa xác nhận tỷ lệ nhận đúng hoặc thao tác thật. Không tự gán nhãn từ quyết định của Student.

## 2026-12-13 — Kiểm lại từng bước khi Student muốn mua nhiều tướng hoặc mua XP nhiều lần

[Phiên mua ngoại tuyến](../scripts/student_batch_session.py) ghép [đề xuất của Student](../scripts/student_batch_intent.py) từ 339e5baf16 với [bộ điều phối của Claude](../scripts/runner_batch_offline.py) và kiểm thử từ f225e5cfce. Đã so băm Git của ba tệp với nguồn. Dùng ảnh và HUD tổng hợp. Không gọi client, chuột hay dịch vụ ngoài.

Mỗi bước phải được Student chọn lại trên quan sát mới, trong cùng vòng, sân nhà và pha chuẩn bị. Ảnh tối đa 250 ms, không để kế hoạch cũ tiếp tục sau 3 giây không tiến triển. Giữ biên nhận theo đúng phiên, vòng, bước, giá và ô mua. Cần HUD chụp sau biên nhận và đúng thay đổi. Mua quân còn cần một thanh máu mới ở ghế đã xác minh trống, các quân cũ vẫn còn. Thiếu thông tin bản sao thì chỉ dự kiến mua một quân để tránh suy đoán kết quả ghép sao. Đổi shop, đổi quyết định hoặc mất góc nhìn thì bỏ phần còn lại. Nếu một lệnh còn chưa rõ kết quả, giữ trạng thái đang chờ để ngăn mua trùng. Tránh phát hàng loạt thao tác theo một ảnh cũ.

[Kiểm thử phiên](../scripts/test_student_batch_session.py) dùng cả trọng số giả và checkpoint b5c6ff23. Trên hai tình huống tổng hợp với checkpoint dự án, Student chọn mua ba ô đầu và mua XP năm lần đến cấp 6. Trong ca mua ba, đầu vào giả định đã biết đủ số bản sao. Kiểm cả đổi giá, ảnh cũ, biên nhận đến sai thời điểm, ghế không xác nhận và chính sách đổi ý. 233 ca đạt trên toàn bộ nhóm hồi quy. Chưa nối đường gửi chuột Live, chưa chứng minh phát hiện bản sao thật, chưa nghiệm thu sức chơi.

## 2026-12-13 — Chừa biên an toàn khi chọn ô, giữ nguyên vùng xác nhận

[Runner xếp quân](../scripts/window-student.py) loại ô có điểm suy ra từ thanh máu nằm trong hoặc sát ô. Dùng cùng sai số theo từng trục với hai lần quan sát vị trí sau khi kéo, lấy phần nguyên của 0,006 lần chiều rộng ảnh. Nếu một chuyển động trong sai số này có thể đưa điểm vào ô thì không chứng minh được ô trống. So với chỉ kiểm tâm nằm trong hộp, cách này hạn chế kéo nhầm khi quân ở mép ô. Không nới vùng xác nhận sau thao tác. Ô không chắc chắn sẽ nhường cho ô đã gán nhãn khác. Cả ô chính và ô bổ sung trong Normal có phục hồi phải qua kiểm trên đúng ảnh tham chiếu, đúng góc và pha khi lập lệnh lẫn lúc chụp lại.

[Kiểm thử](../scripts/test_window_student.py) đã tái hiện lỗi ở khoảng cách 1 pixel và lỗi dùng ô sân chính khi chỉ khớp góc của sân khác. Quét điểm trên mép ô trong ảnh giả từ 1 đến 16 pixel. Trước sửa, cả 16 khoảng cách đều lập lệnh. Sau sửa, 1280 × 720 chỉ lập từ 8 pixel, 1920 × 1080 từ 12 pixel. Trường hợp cũ có quân cách 5 pixel được giữ thành ca từ chối, ca dương tính dùng ô thoáng hơn. 237 ca hồi quy đạt. Chưa xác nhận sai số thực tế hoặc hiệu chỉnh lại các nhãn trên client.

## 2026-12-13 — Kiểm lại cả năm ô trước mua tướng, roll và mua XP

[Runner](../scripts/window-student.py) kiểm lại tên và giá của cả năm ô cùng giá roll, XP và kinh tế trên ảnh mới sau lần đọc kéo dài. Thay đổi một ô khác cũng có thể đổi quyết định của Student. Chỉ so dải chữ để tránh hiệu ứng động ở chân dung. Khi đọc lại HUD, kiểm thêm máu. Ở đường kiểm nhanh, đối chiếu lại ghế trống ngay cả khi chưa xuất hiện thanh máu mới. Ảnh ghế nằm phía trên vùng shop, nên so riêng shop có thể để lọt một ghế vừa bị che.

[Kiểm](../scripts/test_window_student.py) tái hiện đổi giá ô khác và tình huống mất nền ghế khi không có thanh máu. Vòng runner với trọng số giả và chuột giả xác nhận roll 2 vàng, roll miễn phí khi có 1 vàng, từ chối roll 2 vàng lúc chỉ có 1 vàng, và không xác nhận nếu mất sai số vàng. Ca kiểm chân dung cũ vẽ nhầm lên dải tên, đã thay bằng vị trí phía trên và thêm ca từ chối thay đổi tên cho cả 5 ô. 240 ca hồi quy đạt, chưa thử trực tiếp trên client.

## 2026-12-13 — Thử giữ tướng qua vòng bằng khóa shop trên bàn giả lập

[Thử nghiệm ngoại tuyến](../scripts/shop_lock_offline.py) dùng quy tắc hỗ trợ có nguồn `shop_retention_rule`. Student hiện chưa có đầu ra khóa. Khi Student chọn chờ, ghế có ô trống được xác minh và nếu thêm đúng 1 vàng thì cùng checkpoint sẽ chọn mua một quân hiện thiếu đúng 1 vàng, thử giữ ô đó. Không cộng giả định này vào số dư thật. Chỉ đề nghị mở lại khi có biên nhận giữ từ chính phiên trước, shop giống hệt và Student đã muốn mua đúng quân ở đúng ô. Đây là giả thuyết cần đo ảnh hưởng đến sức chơi, chưa bật cho client.

Khóa là nút đảo trạng thái. So cặp ảnh đã gán nhãn khóa và mở cùng kích thước, từ chối nếu che khuất hoặc hai khung không khớp về shop, kinh tế, quân, ghế, sân và pha. Không bấm nếu đã ở trạng thái mong muốn. Một ý định chỉ được lập lệnh một lần, cần mốc gửi trong 250 ms từ ảnh cuối và hai ảnh mới liên tiếp để xác nhận. Thiếu biên nhận sau 3 giây hoặc thay đổi ngữ cảnh thì dừng. Không nhận một đề xuất giữ chưa được xác nhận làm bằng chứng cho mở khóa.

[Kiểm thử](../scripts/test_shop_lock_offline.py) dùng vòng của [bàn giả lập](../tools/windows-coach/player_model.py), ảnh nút dựng và cả checkpoint b5c6ff23. Với 1 vàng, giữ Flint giá 2 ở ô 2, chuyển vòng, nhận thưởng, kiểm mở khóa rồi Student chọn mua đúng Flint. Kiểm cả sai thời điểm, che nút, mất nền ghế, thay đổi giá, vị trí và thiếu biên nhận. 264 ca và 42 ca con đạt trong bộ hồi quy. Chưa có mẫu nút thật, chưa nối điều phối khóa vào vòng điều khiển Windows, chưa có bằng chứng chuột hoặc HUD Live.

## 2026-12-13 — Nối quyết định mua với vòng quan sát, gửi và xác nhận của Windows Normal

[Bộ nối](../scripts/normal_shop_steps.py) ghép [phiên mua](../scripts/student_batch_session.py) và [bộ điều phối của Claude](../scripts/runner_batch_offline.py) vào [vòng Windows](../scripts/window-student.py). Student vẫn quyết định số lần mua XP. Thay cách gửi cả lô một lúc trên Normal bằng một lệnh cho mỗi lần, kiểm vàng, XP, cấp, shop và ngữ cảnh sau khi gửi. [Lớp chuột](../scripts/pbe_mouse.py) cũng từ chối lệnh lặp trên Normal. Giữ PBE như cũ. Trong luồng nhiều bước, một giao dịch có xác nhận và đủ điều kiện có thể cung cấp quan sát đầu cho bước kế. Không gửi lệnh mới ở khung xác nhận. Vẫn yêu cầu quyết định lại, một khung độc lập và kiểm ảnh cuối trước khi bấm. Không đoán số bản sao, chỉ tiếp tục sau khi thấy thanh máu mới ở một ghế từng trống. Số vòng được so qua mặt nạ hai cụm chữ số và dấu gạch, chưa đọc giá trị vòng. Thiếu dấu hiệu vòng hoặc dữ liệu cần thiết thì tách về giao dịch đơn. Không dùng khung phản hồi chưa xác minh làm khung lập lệnh.

[Báo cáo](../scripts/live_normal_runner.py) phân biệt số lần XP dự kiến, số đã gửi, bước, xác nhận chi tiêu và xác nhận thêm trên HUD. Thay đổi thanh máu chưa chứng minh danh tính tướng. Hai lần đọc không đổi không còn rút ngắn thời gian chờ 350 ms. Đếm thời gian từ lúc gửi xong, tách thời gian rê và nhả chuột khỏi hạn phản hồi. Giới hạn chụp riêng vẫn giữ 1,5 giây. Ảnh đúng hạn trong kiểm thử dùng đồng hồ và OCR giả, không suy ra OCR thật có thể chạy trong 1 ms.

[Kiểm thử vòng](../scripts/test_normal_shop_steps.py) và [chuột](../scripts/test_window_student.py) dùng HUD tổng hợp, chuột giả, trọng số thử và checkpoint b5c6ff23. Ca mua 3 tướng và 5 lần XP phát lệnh ở khung 1, 3, 5 và thêm 7, 9 cho XP. Kiểm sai chi phí, mất góc nhìn, đổi vòng, ảnh cũ, ghế mơ hồ, trần cấp 10, biên 2999/3000 ms và hạn chụp riêng. Đã bắt lỗi khung xác nhận bị dùng lại khi đặt mẫu cuối đủ xa và sửa lỗi đồng hồ giả nhảy trước lúc dựng xong ảnh. Tổng cộng 391 ca và 42 ca con đạt. Bốn lượt kiểm lại ba ca thời gian đều đạt. Chưa có đánh giá hiệu năng và biên nhận thao tác thật trên client cho bản tích hợp.
