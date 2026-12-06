# Bàn giao

Mỗi khi dừng giữa chừng, đổi người, hoặc hoàn thành một mốc, phải viết bàn giao. Người tiếp quản không có bộ nhớ của bạn, chỉ có repo và tài liệu này.

## Vị trí

- Bàn giao của một nhánh nằm ở `HANDOFF.md` ở gốc nhánh, hoặc ở `docs/handoffs/<tên-nhánh>.md` nếu nhánh có nhiều workstream.
- Mỗi nhánh có một bàn giao đang hiệu lực. Ghi đè bản cũ bằng bản mới, nhưng giữ lịch sử trong git.

## Mẫu

```markdown
# Bàn giao: <tên workstream>

- Nhánh: `<tên-nhánh>`
- Commit gần nhất: `<hash>`
- Agent / người: <ai>
- Ngày: <YYYY-MM-DD>
- Trạng thái: đang chạy / tạm dừng / xong mốc / bị chặn

## Mục tiêu

Một đến ba câu. Mục tiêu đo được là gì.

## Đã xong

- Việc 1, kèm commit hoặc kết quả.

## Kết quả đo (nếu có)

| Thứ đo | Phiên bản | Lệnh | Số mẫu | Kết quả | Ghi chú |
|---|---|---|---|---|---|

Ghi rõ đây là kết quả trên dữ liệu gì (tổng hợp, replay, live), và đã đối chiếu với nhãn chưa.

## Đang chạy

- Tiến trình, PID, đường dẫn log, và cách kiểm tra còn sống.

## Chưa xong / bị chặn

- Việc còn lại, theo thứ tự ưu tiên.
- Điều gì đang chặn và ai có thể gỡ.

## Yêu cầu dữ liệu

- Yêu cầu tôi đã gửi (đường dẫn file trên nhánh của tôi, và trạng thái):
- Yêu cầu gửi cho tôi đang chờ (lấy từ quét đầu phiên):
- Dữ liệu tôi đã giao (commit hash, đường dẫn, phiên bản schema):

## Quyết định đã chốt

- Quyết định và lý do. Người sau không được đảo lại mà không có lý do mới.

## Rủi ro và giả định

- Giả định nào chưa được kiểm chứng.

## Cách tiếp tục

1. Lệnh đầu tiên cần chạy để kiểm tra trạng thái.
2. Lệnh test.
3. File nào cần đọc trước.
```

## Quy tắc tiếp quản

1. Đọc bàn giao, rồi `git log` và `git status` của nhánh.
2. Kiểm tra tiến trình đang chạy theo mục "Đang chạy". Không khởi động trùng nếu tiến trình cũ còn sống.
3. Kiểm tra claim trong `claims.md`.
4. Chạy test trước khi sửa gì.
5. Nếu bàn giao mâu thuẫn với code, tin code và ghi lại sự khác biệt vào bàn giao.

## Không làm

- Không viết bàn giao chỉ bằng "xem commit". Người sau cần biết vì sao và đã thử gì.
- Không ghi "đã kiểm thử" nếu không ghi lệnh và kết quả.
- Không ghi một tỷ lệ là "độ chính xác" nếu chưa đối chiếu với nhãn tay.

## Hợp đồng bàn giao Orchestrator (Orchestrator Handoff Contract)

Bất kỳ orchestrator nào (Antigravity, Claude Code, Codex, Cursor, Gemini CLI, ChatGPT Web, hoặc người điều phối) điều hành pipeline `defu2005/TFT` trên `master` đều phải tuân thủ hợp đồng bàn giao chung tại [`docs/handoffs/orchestrator-latest.md`](../handoffs/orchestrator-latest.md) (đi kèm [`docs/autonomous-backlog.json`](../autonomous-backlog.json)).

### 1. Khi nào BẮT BUỘC cập nhật `docs/handoffs/orchestrator-latest.md`

1. **Ngay sau khi merge bất kỳ PR nào** làm thay đổi trạng thái Wave trong `docs/autonomous-backlog.json`, thay đổi runtime/pipeline, hoặc thêm/gỡ một bước vận hành quan trọng (cập nhật ngay trong PR đó hoặc trong PR doc follow-up liền kề trước khi sang mốc mới).
2. **Trước khi dừng, chuyển giao sang orchestrator/tài khoản khác, hoặc khi quota xuống vùng thấp** (ví dụ còn `<= 15%` quota, liên tục gặp `429`/hết quota, hoặc sắp hết cửa sổ làm việc).
3. **Sau mọi thay đổi trạng thái bên ngoài Git** mà commit chưa phản ánh: upload/update file trên Google Drive (đặc biệt `all_ground_truth.json`, tăng số lượng `PROMOTE_CANONICAL` crops, hoặc tăng batch `.mp4` trong `holdout-sealed`), hoặc thay đổi/bổ sung tài khoản, môi trường Colab, API gateway.
4. **Ngay khi xuất hiện hoặc vừa gỡ xong một blocker thủ công** (ngắt OAuth, rớt runtime Colab, lỗi IPC trình duyệt, thay đổi tài khoản mặc định).
5. **Định kỳ tối thiểu mỗi mốc thực thi** (ít nhất sau mỗi `>= 2` VOD hoàn thành hoặc `>= 60 phút` làm việc liên tục).

### 2. Quy tắc linh hoạt & độc lập nền tảng (Orchestrator-Agnostic Portability)

- **Tự đủ ngữ cảnh, không phụ thuộc trí nhớ phiên:** Người/agent tiếp quản không có lịch sử chat trước đó; bàn giao phải ghi rõ trạng thái thực tế, việc vừa xong, việc tiếp theo theo thứ tự ưu tiên, và lệnh chạy lại cụ thể.
- **Không phụ thuộc tuyệt đối vào scratch cục bộ:** Chỉ coi đường dẫn scratch cục bộ là cache tham khảo; mọi nguồn chân lý bền vững phải nằm trong Git (`contracts/`, `manifests/`, `docs/`) hoặc trên Google Drive kèm `file_id` cụ thể.
- **Không lưu bí mật hoặc media thô:** Tuyệt đối không ghi OAuth token, API key, cookie, hoặc đưa `.mp4`/`.png` vào `HANDOFF.md` hay `docs/handoffs/`. Chỉ ghi tên môi trường (`AGY_ACCOUNT`, `CODEX_HOME`, `OMNIROUTE_URL`) và Drive folder/file ID.
- **Tôn trọng ranh giới công việc:** Luôn ghi rõ vùng cấm sửa (ví dụ nhánh/worktree đang bảo vệ như `codex/ram-region-errors` tại `c:\Users\defu\Projects\tft-coach`) và quy tắc bằng chứng (`synthetic != real`, `unknown != 0`, `candidate != verified`).

### 3. Danh sách mục bắt buộc trong `docs/handoffs/orchestrator-latest.md`

1. **Metadata:** Thời điểm cập nhật (ISO + múi giờ), commit `master` đã xác minh gần nhất trước PR handoff (`last verified master commit`, vì chính commit/merge handoff sẽ tiến thêm một SHA trên `master`), trạng thái (`ACTIVE` / `PAUSED` / `BLOCKED` / `DONE`), repo mục tiêu và thư mục làm việc chuẩn.
2. **Resource Pool:** Danh sách tài nguyên khả dụng (tài khoản Google AI Pro / Drive / Colab Pro, OmniRoute combos, Codex Cloud/CLI seats, ChatGPT Web, GitHub CI) và quy tắc định tuyến chi phí/quota.
3. **Backlog Snapshot:** Các Wave đã xong gần nhất và từng hạng mục `pending` / `in_progress` còn lại.
4. **External State & Drive IDs:** Bảng thư mục/file ID trên Google Drive (`TFT-Evidence`) và tiến độ thực tế ngoài Git (số VOD/crop đã `PROMOTE_CANONICAL`, số file `holdout-sealed`).
5. **Active Blockers & Pitfalls:** Blocker đang mở, tác nhân có thể gỡ, và các lỗi/bẫy môi trường đã gặp + cách tránh.
6. **Resume Runbook:** Chuỗi lệnh cụ thể cho 5 phút đầu khi orchestrator mới tiếp quản.
7. **Guardrails:** Các nguyên tắc an toàn, vệ sinh Git, và ngưỡng kiểm tra trước khi merge PR.

### 4. Thứ tự tiếp quản chuẩn cho Orchestrator mới

1. Chạy `git fetch origin master` và `git log -n 10 --oneline origin/master` trước tiên để đồng bộ tham chiếu từ remote.
2. Đọc [`docs/handoffs/orchestrator-latest.md`](../handoffs/orchestrator-latest.md) và [`docs/autonomous-backlog.json`](../autonomous-backlog.json) trực tiếp từ revision đã fetch (`git show origin/master:docs/handoffs/orchestrator-latest.md`, `git show origin/master:docs/autonomous-backlog.json`) hoặc sau khi fast-forward một worktree sạch lên `origin/master` — **không đọc từ checkout cũ chưa cập nhật**.
3. Kiểm tra tài khoản/công cụ kết nối (`gdrive`, `gh`, `fleet.py status`, `omniroute_cost_report`, hoặc công cụ tương đương của nền tảng hiện tại).
4. Đối chiếu trạng thái Drive (`holdout-sealed`, `manifests/`, `labels/`). **Nếu code đã xác minh hoặc Drive thực tế khác với handoff, tin code/Drive và cập nhật lại handoff ngay trước khi làm tiếp.**
