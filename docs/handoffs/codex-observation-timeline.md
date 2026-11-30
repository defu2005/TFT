# Timeline Observation V1 cho replay offline

Ngày 2026-11-30. Nhánh **codex/observation-timeline**, dựa trên **697715b0** của HUD freshness audit. Nguồn vào là JSONL Observation V1 hoặc manifest HUD đã đóng dấu. Nguồn ra gồm một snapshot kinh tế tại từng timestamp có quan sát và khi một quan sát hiện hành hết hạn trong khoảng thời gian được thu.

## Quy tắc

- Mỗi phiên là một trận và một time basis. Chỉ ghép nhiều stream khi đầu vào dùng **match** và bên gọi xác nhận đã căn chỉnh. Cùng nhãn real/synthetic, set và patch được kiểm bằng validator V1. Metadata xuất hiện muộn có hiệu lực từ timestamp của bản ghi tương ứng.
- **maxAgeMs** được truyền khi replay. Độ tuổi bằng ngưỡng vẫn hợp lệ. Khi quá ngưỡng, trường thành **stale** với value null. Một lần đọc **unknown** rõ ràng thay giá trị cũ của cùng stream. Trường tùy chọn vắng ở một dòng giữ trạng thái cũ cho tới hết hạn. Timeline kết thúc ở timestamp cuối trong dữ liệu.
- Bằng chứng của trường gồm stream, producer version, evidence ID, timestamp và sequence. Khi các giá trị quan sát đang còn hạn bất đồng, trường là **conflict** với value null. Đối chiếu shop theo từng ảnh chụp đầy đủ của trường; hai danh sách khác nhau cần được giải quyết ở nguồn trước khi dùng chung.
- Snapshot mang **readiness** từ cùng logic kiểm hình dạng kinh tế của replay cũ. Ô trống và ô chưa biết giữ nguyên khác biệt. Các trường thiếu, shop chưa đủ thuộc tính và patch chưa biết vẫn chặn replay. Timeline chưa gọi Decision Engine.

## Chạy

~~~powershell
node scripts/replay-observation-timeline.js hud-evidence manifest.json 250 > timeline.jsonl
node scripts/replay-observation-timeline.js jsonl observations.jsonl 250 --aligned-match-clock > timeline.jsonl
~~~

**250 ms** là cửa sổ của đợt kiểm tra offline ở nhịp 4 Hz. Đây chưa phải ngưỡng được nghiệm thu. Tệp log timeline và manifest giữ ngoài Git.

## Kết quả trên archive Set 18

Đã seal và chạy timeline **23/23 log** từ chiến dịch tại **1b4c4689**. **174.492 observation** sinh **190.339 snapshot** theo thứ tự thời gian. **15.847 snapshot** bổ sung mô tả thời điểm dữ liệu hết hạn trong khoảng đã thu. Vàng có **102.933 snapshot observed**, **71.711 unknown** và **15.695 stale**. HP, stage, round và XP đều unsupported từ producer này. **0/190.339 snapshot** qua cổng replay kinh tế. Không có patch được xác minh trong bộ nguồn phục vụ lượt chạy này. [Log chiến dịch Set 18](https://github.com/defu2005/TFT/tree/1b4c468910124715961944b42f3ce4eaa1ffc345/data/hud-logs/set18)

Mẫu **2924500482-3180000** sinh 8.406 snapshot từ 7.629 observation. Hai lượt tính hash SHA-256 cùng kết quả **5c0f1e83c1df78ebb7b767647d1fd6c57f2683e7a1fde8c1ecc3f3d9254573ab** trên đầu ra UTF-8/LF. Manifest và báo cáo 23 log nằm trong **%LOCALAPPDATA%/tft-capture-evidence/hud-timeline-20261130/**. **202 test Node trên WSL** đạt.

Các con số trên mô tả khả năng phát lại log và giữ trạng thái trường. G1 vẫn cần media gốc được phép, nhãn độc lập và nguồn mobile. G2 cần dữ liệu đủ cho một trận giữ riêng và đối chiếu việc căn chỉnh nguồn.
