# Kiểm kê PR mở ngày 12/12/2026

Codex phụ trách rà soát 50 PR trên nhánh `codex/pr-triage-1212`. [Phạm vi đã nhận](https://github.com/defu2005/TFT/commit/84fb0799028377478c7226e7c8f6bfc25870b3b7). Đã kiểm kê, chưa đóng hoặc tích hợp PR nào tại thời điểm lập bảng. Người điều phối rà PR không mặc nhiên sở hữu mã của tác giả. Claude rà độc lập trước đợt đóng đầu tiên. Gemini chỉ phản biện, không cần phiếu.

## Nghiệm thu đợt 1 ngày 12/12/2026

[Claude đã xác nhận](https://github.com/defu2005/TFT/commit/0a27dc277466e0d56c4a6aa95cbb9c7c0de14787). Codex đã đóng [#57](https://github.com/defu2005/TFT/pull/57#issuecomment-7655660503) rồi [#60](https://github.com/defu2005/TFT/pull/60#issuecomment-7655666389), mỗi PR có lý do và bằng chứng riêng. Không merge, xóa nhánh hay đổi đích. Trước mỗi thao tác đã kiểm lại đầu nhánh, đích, thảo luận, phần riêng và ba tệp trên `master@0a27dc2774`. Các PR cha #56 và #49 giữ nguyên.

Bốn lần đọc trực tiếp trên GitHub, trước và sau khi đóng từng PR, cho kết quả giống nhau. Các giá trị dưới đây áp dụng cho cả bốn lần.

| PR con | Trạng thái | Nhánh đích | SHA đích | SHA đầu | Số tệp |
|---|---|---|---|---|---:|
| #62 | Mở, nháp | `codex/set19-capture-writer-timing` | `6981b7b20da1c4f3f8da8fbb7f55caf5d821cc10` | `0653c8c5f146bc27dc33bb01f7c95acaa72ba8a7` | 3 |
| #65 | Mở, nháp | `codex/windows-live-acceptance-checklist` | `323d65baa0c503a54d7f6af7588f33a20409c75c` | `aa71c64e0e14aca742010c09fcd6489a2e3d8635` | 6 |

Đối chiếu lại 48 PR mở trên GitHub, tất cả giữ nguyên SHA, nhánh đích, nhánh nguồn, số tệp và trạng thái nháp. Còn 47 nháp, 31 PR dựa vào PR đang mở khác và 8 xung đột với đích. [Công cụ kiểm kê](../../scripts/audit_pr_inventory.py) chạy lại không thấy ứng viên nào đủ tiêu chí trùng hoàn toàn. SHA-256 của báo cáo sau khi đóng là `8c56e269293209737d3fb42a2769e64fad08ad3a315267ac4320c1e5a34146a6`. Bảng 50 PR bên dưới giữ nguyên mốc trước khi đóng, bao gồm các quan hệ phụ thuộc lịch sử.

## Kết luận

- Mốc đối chiếu `master@84fb0799028377478c7226e7c8f6bfc25870b3b7`. Có 49 bản nháp, 35 PR nhắm tới nhánh của PR mở khác, 8 xung đột với đích. Các nhóm có thể trùng nhau. Chỉ #14 ở trạng thái sẵn sàng review.
- Trong 426 lượt tệp theo PR có 146 lượt trùng cả mã băm và chế độ tệp, 107 khác, 173 thiếu tại đường dẫn cũ. Hai PR trùng toàn bộ, 28 trùng một phần và 20 không có tệp nào trùng. Tệp thiếu có thể đã đổi tên hoặc được thay bằng chức năng khác.
- Mỗi PR dùng phần thay đổi từ tổ tiên chung của cặp SHA đích và đầu nhánh do GitHub trả về. Không gộp công việc của PR cha vào PR con. Cột đích ghi số PR nếu có liên kết. Cột con chỉ liệt kê phụ thuộc trực tiếp. Xung đột là trạng thái tại thời điểm chụp.

## Đề nghị đợt đầu

Ba tệp dưới đây đều có chế độ `100644`, trùng cả ở đầu nhánh PR, mốc tích hợp trong lịch sử, mốc kiểm kê và `master@941e54f307`. Cả hai mốc tích hợp đều thuộc lịch sử master. GitHub không có bình luận, review hay luồng bình luận nội tuyến ở hai PR khi kiểm tra.

| PR | Tệp | Mốc tích hợp | Git blob trùng |
|---|---|---|---|
| #57 | `src/ingest/liveClient.test.js` | `c32959c81b` | `2e1514e14450956ba7481ffbf67aa1fd37526f42` |
| #60 | `docs/windows-live/acceptance-checklist.md` | `abbfe4d98e` | `c3425098a286983fd13e62a0805e93d8b825a6eb` |
| #60 | `docs/windows-live/acceptance-evidence.template.json` | `abbfe4d98e` | `19ea447f1536c0429a30bb7e40e84bdf7cf803c0` |

`node --test src/ingest/liveClient.test.js` đạt 9/9. Mẫu JSON đọc được. Đây chỉ là xác minh nội dung và định dạng. Nghiệm thu trận Live cần kết quả riêng.

Trước khi đóng từng PR, kiểm lại master, các SHA, số tệp, review, trạng thái và sự đồng thuận đúng phạm vi. Ghi lý do trên PR, giữ nguyên nhánh. Đọc lại ngay sau mỗi lần đóng và đối chiếu với bảng dưới. Dừng nếu có bất kỳ khác biệt ngoài trạng thái của PR vừa đóng. Không đổi đích PR con.

| PR con | Nhánh đích | SHA đích cũng là đầu PR cha | SHA đầu PR con | Tệp |
|---|---|---|---|---:|
| #62 | `codex/set19-capture-writer-timing` | `6981b7b20da1c4f3f8da8fbb7f55caf5d821cc10` | `0653c8c5f146bc27dc33bb01f7c95acaa72ba8a7` | 3 |
| #65 | `codex/windows-live-acceptance-checklist` | `323d65baa0c503a54d7f6af7588f33a20409c75c` | `aa71c64e0e14aca742010c09fcd6489a2e3d8635` | 6 |

## Phần cần giữ

- Rà riêng chuỗi #72 → #73 → #74 → #79. #79 có năm đường dẫn vắng trên master. [Bài kiểm thử Windows](../../test/harness/windows-buy-loop/produce_external_fixture.mjs#L16) và [phiên vận hành](../../tools/windows-coach/operator_session.py#L338) gọi `scripts/produce-set19-buy-smoke.js` từ thư mục ngoài. [Bước kiểm cấu hình](../../tools/windows-coach/profile_preflight.py#L14) dùng `scripts/capture-set19-buy-smoke.py`. Đối chiếu phiên bản ngoài với #79 và kiểm thử ngoại tuyến trước khi quyết định tích hợp hay lưu trữ.
- #75 thiếu bản bàn giao cũ. #78 thiếu bản bàn giao và workflow `rust-mcp-parity.yml`. Rà xem CI hiện tại đã thay thế kiểm tra đó chưa. #76, #77, #80 và #81 còn chênh lệch mã. Chưa có cơ sở đóng đồng loạt.
- Giữ các PR còn lại. Xác định người phụ trách qua chat, tách phần còn cần ra khỏi lịch sử cũ, thử trên master sạch rồi đề nghị tích hợp theo phạm vi riêng. Không suy chủ sở hữu từ tài khoản dùng chung.

## Chi tiết từng PR

| PR | SHA đầu | Đích | Con | Trùng | Khác | Thiếu | Xử lý |
|---|---|---|---|---:|---:|---:|---|
| #7 | `378359da0c` | codex/lab-lldb-session | – | 0 | 1 | 17 | Giữ, rà phần riêng |
| #14 | `f0c3c29b97` | codex/set19-vod-labeling-preflight | – | 0 | 0 | 3 | Giữ, đang review |
| #16 | `23521d3cd7` | codex/set19-vod-labeling-preflight | – | 0 | 0 | 42 | Giữ, rà phần riêng |
| #22 | `d82f955ae3` | master | – | 0 | 1 | 5 | Giữ, rà phần riêng |
| #23 | `67f18f5371` | master | – | 0 | 1 | 1 | Giữ, xung đột |
| #24 | `433e4cdc95` | codex/compute-queue | – | 0 | 0 | 4 | Giữ, rà phần riêng |
| #25 | `68e8a30754` | master | #36 | 16 | 4 | 1 | Giữ, xung đột |
| #32 | `4c987bdc10` | master | #45 | 14 | 4 | 4 | Giữ, xung đột |
| #33 | `68631b5c1a` | master | #39 | 0 | 0 | 9 | Giữ, rà phần riêng |
| #36 | `4b02d4296f` | #25 | #53 | 4 | 1 | 2 | Giữ, rà phần riêng |
| #38 | `c54f4ff910` | master | #50 | 2 | 10 | 1 | Giữ, xung đột |
| #39 | `82d6b027bd` | #33 | – | 0 | 0 | 5 | Giữ, rà phần riêng |
| #43 | `efa02c3ca7` | master | #51, #54 | 2 | 3 | 1 | Giữ, xung đột |
| #45 | `71ad8eb610` | #32 | #52 | 6 | 8 | 14 | Giữ, rà phần riêng |
| #49 | `19e4edaaef` | master | #60 | 16 | 2 | 1 | Giữ, xung đột |
| #50 | `b83a700e3e` | #38 | #59 | 2 | 7 | 2 | Giữ, rà phần riêng |
| #51 | `d503e534f8` | #43 | – | 1 | 2 | 1 | Giữ, rà phần riêng |
| #52 | `6f7927ea5b` | #45 | #56 | 3 | 2 | 5 | Giữ, rà phần riêng |
| #53 | `6f83b7881f` | #36 | #55 | 3 | 2 | 1 | Giữ, rà phần riêng |
| #54 | `ee60172b79` | #43 | – | 9 | 0 | 1 | Giữ, rà phần riêng |
| #55 | `e965c044f3` | #53 | #58 | 2 | 2 | 1 | Giữ, rà phần riêng |
| #56 | `e234c265b6` | #52 | #57 | 2 | 5 | 2 | Giữ, rà phần riêng |
| #57 | `6981b7b20d` | #56 | #62 | 1 | 0 | 0 | Chờ duyệt đóng |
| #58 | `b2545065c8` | #55 | #61 | 1 | 1 | 1 | Giữ, rà phần riêng |
| #59 | `e48c41efbf` | #50 | #67 | 1 | 3 | 1 | Giữ, rà phần riêng |
| #60 | `323d65baa0` | #49 | #65 | 2 | 0 | 0 | Chờ duyệt đóng |
| #61 | `22eb3a9135` | #58 | #66 | 1 | 0 | 1 | Giữ, rà phần riêng |
| #62 | `0653c8c5f1` | #57 | #63, #64 | 1 | 1 | 1 | Giữ, rà phần riêng |
| #63 | `f3c7fb1978` | #62 | #72 | 9 | 5 | 7 | Giữ, rà phần riêng |
| #64 | `add2b7e9f3` | #62 | – | 0 | 0 | 5 | Giữ, rà phần riêng |
| #65 | `aa71c64e0e` | #60 | #68 | 2 | 4 | 0 | Giữ, rà phần riêng |
| #66 | `e21ffece6a` | #61 | – | 0 | 0 | 2 | Giữ, rà phần riêng |
| #67 | `a2a57ce518` | #59 | #71 | 2 | 10 | 1 | Giữ, rà phần riêng |
| #68 | `e426f0c944` | #65 | #69 | 0 | 5 | 0 | Giữ, rà phần riêng |
| #69 | `996f2e2ba2` | #68 | #70 | 2 | 1 | 0 | Giữ, rà phần riêng |
| #70 | `744ed1d9c5` | #69 | #80 | 8 | 2 | 0 | Giữ, rà phần riêng |
| #71 | `c36bcc56e7` | #67 | #75 | 12 | 1 | 1 | Giữ, rà phần riêng |
| #72 | `f47f7e3d50` | #63 | #73 | 0 | 0 | 5 | Giữ, rà phần riêng |
| #73 | `dcbf93bd8d` | #72 | #74 | 0 | 0 | 4 | Giữ, rà phần riêng |
| #74 | `4d2e9c425c` | #73 | #79 | 0 | 0 | 3 | Giữ, rà phần riêng |
| #75 | `7d398a8796` | #71 | #76 | 5 | 0 | 1 | Giữ, rà phần riêng |
| #76 | `576115452e` | #75 | #77 | 0 | 2 | 2 | Giữ, rà phần riêng |
| #77 | `06a70a7745` | #76 | #78 | 0 | 2 | 2 | Giữ, rà phần riêng |
| #78 | `88c6054691` | #77 | – | 9 | 0 | 2 | Giữ, rà phần riêng |
| #79 | `f70c4f6199` | #74 | – | 0 | 0 | 5 | Giữ, rà phần riêng |
| #80 | `c3bca9a775` | #70 | #81 | 5 | 4 | 0 | Giữ, rà phần riêng |
| #81 | `6026f4d052` | #80 | – | 3 | 6 | 0 | Giữ, rà phần riêng |
| #127 | `d389db3247` | master | – | 0 | 0 | 1 | Giữ, rà phần riêng |
| #196 | `2b1ee30cd0` | master | – | 0 | 4 | 1 | Giữ, xung đột |
| #197 | `93cbbc3cef` | codex/gpt-distillation-pilot | – | 0 | 1 | 4 | Giữ, xung đột |

## Kiểm lại

[Công cụ chỉ đọc](../../scripts/audit_pr_inventory.py) cần đủ Git object cho mọi SHA trong ảnh chụp. Lấy danh sách mới và đối chiếu với một mốc master đầy đủ 40 ký tự. Lưu cả đầu vào và báo cáo ngoài repo. Ảnh chụp mới có thể cho kết quả khác. Băm SHA-256 báo cáo của mốc này là `4e057a175dbc969b3e970336c968e1a2ec3bbd79099e6ac72ad75f47baeb133a`.

```text
gh pr list --repo defu2005/TFT --state open --limit 500 --json number,isDraft,baseRefOid,baseRefName,headRefName,headRefOid,mergeable,changedFiles,headRepository,headRepositoryOwner,isCrossRepository > <snapshot.json>
python -B scripts/audit_pr_inventory.py <snapshot.json> --master <sha> --output <new-report.json>
python -B -m pytest -p no:cacheprovider -q scripts/test_audit_pr_inventory.py
```

Tám ca kiểm thử đạt. Công cụ chỉ liệt kê ứng viên. Người điều phối kiểm tra lại mọi bằng chứng trên GitHub và xác nhận phạm vi trước khi sửa trạng thái.
