# Đề xuất kiến trúc AI chơi TFT

**Ngày 10/12/2026 · Kiến trúc đích.** Mục tiêu là một AI tự chơi TFT, có thể đổi hướng trước shop, loot và đối thủ, hướng tới vượt tuyển thủ. Coach realtime dùng lại quyết định của policy sau khi sức chơi và độ trễ được đo. [Định hướng công nghệ](technology-direction.md) · [Lộ trình](superpowers/plans/2026-12-08-tft-coach-roadmap.md).

## Hiện trạng

Pilot Live nhận ảnh cửa sổ Windows, dùng OCR và Local Vision để dựng HUD, rồi chạy checkpoint NumPy 1.280 trọng số. Checkpoint quyết định kinh tế và đưa quân từ bench lên bàn. Runner giữ logic dự phòng cho augment và nhặt thưởng. Có biên nhận Live cho mua tướng, mua XP từng lần, roll và đưa quân lên bàn. Hai lần nhặt orb xanh đã đối chiếu được vật phẩm mới trong kho. Mua XP theo nhóm có kiểm thử cục bộ. Chưa có biên nhận Live cho cả nhóm XP, ghép trang bị hoặc đội hình dịch chuyển theo scout. [Runner](../scripts/window-student.py) · [Biên bản Live](../manifests/evidence/m1-live-normal-recovery-pilot.json).

## Đường chạy tại máy người chơi

```mermaid
flowchart LR
  A["Ảnh bàn, bench, shop và kho đồ"] --> B["Bộ mã hóa ảnh cục bộ"]
  C["HUD, thời gian, lịch sử scout và biên nhận"] --> D["Quan sát và bộ nhớ của policy"]
  B --> D
  D --> E["Policy chọn hành động, đối tượng, đích và số lượt"]
  D --> F["Phân bố thứ hạng và độ bất định"]
  E --> G["Runner đối chiếu ảnh mới và hành động hợp lệ"]
  G --> H["Thao tác chuột và đọc biên nhận"]
  H --> C
```

1. **Vision.** Bản đầu dùng encoder ảnh nhỏ theo vùng. Quân, ô, đồ, orb và thẻ shop có đặc trưng theo đối tượng. HUD số tiếp tục cấp vàng, cấp, XP và thời gian. Mỗi trường có cờ chưa biết và tuổi quan sát. Bắt đầu khi có đủ dữ liệu giữ riêng để đo cả lỗi nhận diện lẫn tác động đến thao tác.
2. **Trí nhớ.** Giữ lịch sử hành động có biên nhận, shop, scout và điều kiện đổi bài qua các vòng. So GRU với Transformer nhỏ có cửa sổ lịch sử dưới cùng ngân sách inference. Nếu HUD đối thủ chỉ biết khoảng vàng, lưu khoảng và thời điểm scout. Simulator được giữ thông tin ẩn để phân xử. Policy chỉ nhận thông tin quan sát được.
3. **Policy và giá trị.** Policy xuất thao tác có kiểu, đối tượng, đích, số lượt và điều kiện dừng. Đầu giá trị dự đoán xác suất các hạng 1–8. Ví dụ, model có thể đề nghị mua XP đến cấp kế, kiểm biên nhận rồi chọn quân lấp ô hoặc đổi hướng nếu shop đổi. Chỉ thử search có deadline cho quyết định tốn tài nguyên. Khi hết ngân sách thời gian, dùng nước hợp lệ từ policy trực tiếp.
4. **Thực thi.** Runner xác nhận cửa sổ, tuổi ảnh, tiền đề và phạm vi cử chỉ trước khi gửi chuột. Ghi thao tác đã gửi, kết quả, nguồn quyết định, trường hợp chưa xác minh và khoảng ngừng điều khiển. Một lần gửi được chuột chưa đủ để xác nhận thao tác thành công. Dùng cùng schema quan sát và hành động trong simulator, replay và Live.

### Phương án capture và vision trên GPU

Thử dùng **Windows Graphics Capture** trong worker Rust để nhận khung hình cửa sổ TFT dưới dạng texture Direct3D. Đưa texture qua tiền xử lý trên GPU để tạo hai đầu vào từ cùng một frame. Ảnh toàn bàn ở độ phân giải thấp giữ bố cục. Các vùng HUD, shop, bench và kho đồ lấy mẫu ở độ phân giải cao giữ chi tiết như chữ số và biểu tượng. Encoder cục bộ nhận tensor trên GPU nếu backend hỗ trợ, rồi chuyển đặc trưng cho policy. Phương án này đọc pixel được Windows cung cấp trên cửa sổ. [Windows Graphics Capture](https://learn.microsoft.com/en-us/windows/apps/develop/media-authoring-processing/screen-capture) · [ONNX Runtime I/O Binding](https://onnxruntime.ai/docs/performance/tune-performance/iobinding.html).

```text
Cửa sổ TFT → texture Direct3D → lấy mẫu trên GPU → tensor → encoder cục bộ → policy
```

Mục tiêu là bỏ đường sao chép cả ảnh về CPU, mã hóa ảnh và gửi qua worker OCR cho những trường vision đã đọc được. Đo riêng chi phí đồng bộ, chuyển định dạng và copy giữa texture với tensor trước khi kết luận đạt zero-copy. Giữ bộ đọc HUD hiện tại làm đối chứng và đường dự phòng khi frame trễ, ảnh không đọc được hoặc backend GPU chưa hỗ trợ. Capture ở nền được kiểm riêng với cửa sổ bị che và bị thu nhỏ. Runner giữ điều kiện xác nhận tiền cảnh trước khi gửi chuột.

**Nghiệm thu.** Chạy hai đường capture trên cùng client, độ phân giải và các tình huống đã gắn nhãn. Đo p50/p95/p99 từ timestamp của frame đến khi có quyết định, tuổi ảnh, tỷ lệ frame lỗi hoặc cũ và độ chính xác của từng trường HUD. So riêng chữ số nhỏ, orb, vật phẩm và ô bench ở trạng thái chuyển pha. Chỉ chuyển đường chạy Live khi lợi ích đo được và biên nhận vẫn đúng trên các ca đối chứng. Hạng mục này hiện là đề xuất thử nghiệm.

## Đầu vào và đầu ra của model

Model đa phương thức có thể dùng ảnh cùng văn bản để suy luận. Khả năng nhận video, âm thanh hoặc trả giọng nói phụ thuộc model và API. Lời gọi công cụ là dữ liệu có cấu trúc để ứng dụng thực thi. [Danh mục model OpenAI](https://developers.openai.com/api/docs/models) · [Phân tích video bằng Gemini](https://ai.google.dev/gemini-api/docs/video-understanding) · [Function calling](https://developers.openai.com/api/docs/guides/function-calling).

| Thành phần | Đầu vào | Đầu ra |
|---|---|---|
| Teacher GPT Gateway xhigh, chạy offline | Log và HUD đến thời điểm ra quyết định, kèm screenshot hoặc chuỗi frame VOD khi route hỗ trợ ảnh. Lịch sử gồm những gì người chơi đã quan sát được, kể cả lần scout gần nhất. | Nhãn có cấu trúc gồm hành động đề xuất, phương án khác, bằng chứng quan sát và điều kiện đổi quyết định. |
| Student tích hợp vision, chạy realtime | Tensor ảnh toàn bàn và vùng chi tiết, HUD có cờ chưa biết và tuổi quan sát, cùng bộ nhớ trận. Encoder ảnh nằm trong student và đưa đặc trưng trực tiếp vào policy. | Điểm cho các hành động và tham số tương ứng như ô nguồn, ô đích, số lần và điều kiện dừng. Đầu giá trị trả phân bố hạng 1–8. Policy tính các đầu ra trong một lượt suy luận, không sinh chuỗi token văn bản. |

Ví dụ, student có thể đề xuất mua XP ba lần hoặc kéo quân từ một ô bench sang một ô bàn. Runner kiểm ảnh còn mới và thao tác hợp lệ, thực thi rồi trả biên nhận vào lịch sử trận. Teacher có thể giải thích vì sao ba lần mua XP đáng giá và điều kiện nào khiến nó giữ vàng. Lời giải thích phục vụ gắn nhãn và audit offline.

## Đường train và đánh giá

- **Dữ liệu.** Dùng VOD có thời điểm và patch đối chiếu được, chuỗi quan sát có biên nhận, và simulator tám ghế. Chia tập theo trận và nguồn VOD. Với ca streamer làm điều validator đánh dấu bất thường, giữ chuỗi trước và sau, phân biệt lỗi OCR, trạng thái chưa thấy, cơ chế hợp lệ và thao tác không hiệu lực.
- **Teacher và distillation.** Gateway GPT xhigh nhận lịch sử hợp lệ để gắn hành động, phương án khác, bằng chứng và điều kiện đổi ý. Cache theo hash dữ liệu, patch, model và phiên bản prompt. Giữ riêng nhãn hành động đã quan sát với đề xuất của teacher; dùng replay và arena để kiểm các nhãn khó. GPT audit sau trận, ngoài vòng quyết định realtime.
- **Self-play tám ghế.** Bắt đầu từ student đã có baseline và một tập bot luật, checkpoint cũ, cùng các kiểu chơi khác nhau. Dùng seed ghép cặp để so phương án trên nhiều diễn biến shop, loot và đối thủ. Báo hạng trung bình, tỷ lệ top 1, top 4, hạng 7–8 trong thế xấu và khoảng tin cậy theo lobby.
- **Mô hình hệ quả.** Trước hết dùng simulator trạng thái và đối chiếu cơ chế Set 19. Chỉ đầu tư mô hình combat học sâu sau khi đo được lệch kết quả hoặc nút thắt tốc độ. Đo lỗi dự đoán HP, kết quả combat và số ca đảo thứ tự phương án trên tình huống do policy mới tạo ra.
- **Runtime.** Giữ Python cho train và replay. Dùng Rust từng tầng khi benchmark chỉ ra lợi ích. Đối chiếu Rust và Python trên cùng ảnh và checkpoint trước khi giao quyền thao tác. Đo p50/p95/p99 từ ảnh tới lệnh, thời gian từ lệnh tới biên nhận và tỷ lệ trễ hạn riêng. FFmpeg và Gateway tiếp tục qua giao diện runner hiện tại.

## Mốc bàn giao và tiêu chí đầu tư tiếp

| Mốc | Việc song song | Tiêu chí nghiệm thu |
|---|---|---|
| Live Normal tự chủ | XP theo nhóm, nhặt orb và vàng rời, phát triển bàn, audit | Một trận có đủ lobby, vào trận, hành động, phục hồi, video, kết quả và audit xhigh. Ghi riêng fallback, thao tác chưa xác minh và can thiệp. |
| Student thị giác | HUD-only, HUD + ảnh, HUD + ảnh và lịch sử | So trên cùng tập giữ riêng. Kiểm đồ, orb, ô trống, quyết định flex, tỷ lệ thao tác có biên nhận và độ trễ p95. |
| Policy thi đấu | Tăng độ sát simulator, self-play và thử search có deadline | Cải thiện thứ hạng trên seed và đối thủ giữ riêng. Báo rủi ro đuôi, sai lệch sim-to-Live và tác động của từng thành phần. |
| Coach realtime | Dùng cùng policy để diễn giải quyết định và phương án thay thế | Đo độ trễ và giá trị lời khuyên qua replay trước. Giữ thời điểm và dữ liệu người chơi có thể thấy. |

Checkpoint HUD hiện tại là đối chứng. Các cấu hình được so trên cùng seed, tập ảnh, nhóm đối thủ và giới hạn thời gian. Đề xuất này chưa đặt ngưỡng phần trăm cải thiện hay hứa mốc vượt tuyển thủ khi chưa có baseline đo thống nhất.

## Tham chiếu

- Tiếp nhận ảnh và điều khiển thông thường từ [SIMA 2](https://deepmind.google/blog/sima-2-an-agent-that-plays-reasons-and-learns-with-you-in-virtual-3d-worlds/).
- Học từ mô hình hệ quả từ [Dreamer 4](https://danijar.com/dreamer4/).
- Self-play nhiều người từ [OpenAI Five](https://openai.com/index/dota-2-with-large-scale-deep-reinforcement-learning/) và hướng mô phỏng combat cho TFT từ [Riot tại GDC](https://www.gdcvault.com/play/1028851/Machine-Learning-Simulating-Teamfight).
