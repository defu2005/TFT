# Handoff data-first foundation

Ngày 2026-11-30. Base master 013450a. Nhánh codex/data-first-foundation.

Đã làm: kiến trúc và lộ trình mới (đề xuất), contract V1, validator + quality audit, offline audit CLI, opt-in observation replay qua nguồn replay cũ, test. Không thay cơ chế thu RAM, HUD, simulator, engine scoring, log schema, live mode, claims hoặc dependency. Không merge.

Kiểm chứng trong phiên: 15 kiểm tra JavaScript trực tiếp với cùng thân hàm sẽ ghi vào source; không chạy Node suite trong máy repo, chưa chạy test file bằng Node và chưa có dữ liệu thật theo contract. Chạy `node --test src/ingest/observations.test.js` và `npm test` trước review. CLI `node scripts/audit-observations.js <jsonl>`. 
Bước tiếp: G0 regression; một producer nguồn đã được phép, 3–5 phiên G1 có nhãn độc lập; sau đó timeline/fusion. Đừng đánh dấu G1 đạt từ fixture. Không tự đổi chủ hoặc merge.
