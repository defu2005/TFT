# Ca M0/M1 · 09/12/2026

Product Owner duyệt M0 và bắt đầu các gói M1 có dữ liệu; được mở PR và squash-merge sau CI xanh cùng audit độc lập, sử dụng quota hiện có. OAuth thủ công hoặc cấp tiền mới cần người dùng xử lý. Base 40ede71a. Không truy cập dữ liệu niêm phong.

| Tài nguyên | Kiểm tra trực tiếp | Ý nghĩa cho ca này |
|---|---|---|
| Codex local | fleet.py status báo 7 READY; cả 5 Business và 2 Plus chạy codex exec ephemeral, gpt-6-luna, trả đúng canary TFT_READY | Có thể giao việc; chưa đo quota còn lại. |
| Codex Cloud | B1 dispatch qua conpty-cloud với env_id TFT Workspace; session 6b186367-ad94-83ec-945d-01955921d0ae | Xác minh bước cấp session. Chưa có output workload từ session này. |
| GitHub | Git fetch, push branch và connector danh tính repo owner thành công | Mở PR, kiểm tra CI trên đúng SHA và merge khi có audit độc lập. |
| Drive | Đọc được metadata đúng folder TFT-Evidence bằng một kết nối phụ; ba kết nối còn lại báo NOT_FOUND cho folder này | Đã upload ZIP bằng chứng 4.761.880 byte vào TFT-Evidence và đọc lại checksum SHA-256 khớp local. Đường đọc/ghi đã kiểm chứng. Dung lượng 15 TB và quyền lợi 3 Google AI Pro do PO cung cấp. |
| Colab | Bộ train và dataset bundle tồn tại local | GPU-giờ và runtime GPU đang cấp phát chưa xác minh; M0 chạy trên CPU. |
| ChatGPT Web gateway | Lần thử đầu: 127.0.0.1:3030/health từ chối kết nối | B3 dùng fixture VOD có sẵn trong thời gian kiểm tra gateway. |
| OmniRoute | Health của connector báo degraded; daemon local khôi phục, REST/MCP trả 401 khi kiểm auth | Model chưa sẵn sàng để dispatch qua kênh này. |
| AGY | CLI trả model catalog; canary Claude vướng xác minh tài khoản | Cần người dùng xử lý xác minh Google cho kết nối đã thử. |

## Bằng chứng nghiệm thu

- [Set 19 và VOD](set19-m0-fidelity.md) ghi kiểm tra hai biến động HP trong 10 segment và giới hạn patch. Không dùng nhãn kết quả làm đầu vào policy.
- [Roadmap](../superpowers/plans/2026-12-08-tft-coach-roadmap.md) xác định M1 và điều kiện chuyển sang đánh giá sức chơi. Baseline simulator dùng nội dung synthetic; chưa xác minh được độ sát Set 19.

## Khi nối lại tài nguyên

Khi Colab có runtime, đo loại GPU và GPU-giờ cho một lượt thử nhỏ. Mở rộng gắn nhãn qua gateway sau khi health và một prompt thực sự thành công. Chỉ tăng worker CPU sau khi so throughput tổng; lấy kết quả một worker ở ca này làm mốc.

## Kết quả ca

- M0: [receipt của arena](../../tft-sim/results/fixed/m0-local-arena-20261209.json). 32/32 lobby tổng hợp chạy xong, 0 hành động bất hợp lệ. Replay 430 bước khớp. Một worker: 7.602 lobby/giờ scripted/random và 4.633 lobby/giờ scripted/scripted trong pilot ngắn. Teacher có thông tin đặc quyền; chưa dùng để khẳng định sức chơi công bằng trên Set 19.
- M1/B4: [kiểm thử macro theo cặp](../../tft-sim/tests/test_macro_flex_pairs.py) trên 3 seed × 4 đầu vào tổng hợp. Đo phản ứng với HP/contest và tính ổn định với thay đổi trung tính; chưa đo thứ hạng.
- Cổng 3030 chưa chạy ở cuối lần kiểm tra. OmniRoute bật được daemon local nhưng credential ứng dụng trả 401. Colab chưa có GPU session xác minh. Ba kênh này không nằm trên đường găng của baseline CPU.
