# Ca điều phối đến trận PBE tự chơi đầu tiên

**ACTIVE · 2026-12-09 19:39 +07 · defu2005/TFT**. PO xác nhận đã có client, tài khoản, lobby thử và phạm vi thao tác. Đích của ca là một checkpoint tự chơi từ đầu trận tới màn hình kết quả trên PBE. Coach realtime dùng lại policy sau. Đây là hướng dẫn tiếp quản cho cả người chưa đọc chat.

## Cập nhật ca Sol ngày 09/12

PR 195 đã tiến tới 6578e0a9. Runner nay giới hạn chờ ghi/đọc OCR và ghi kết quả chưa xác nhận khi hết hạn. 19 test đích đã qua, gồm reader treo, lần cuối không gửi thao tác, HUD báo mua khác ô và OCR quá hạn sau click. Fixture WSL kiểm năm mẫu và xác nhận hai lần mua. CI monorepo và Windows preflight đều xanh trên 6578e0a9. Audit gateway cho diff runtime tới d2d0a9e6 hết hạn chờ phía client và chưa có kết quả kiểm chứng. GPT gateway đã nhận yêu cầu tích hợp foreground cho nhánh codex/gateway-pbe-foreground từ 6578e0a9. Kiểm lại SHA nhánh và hàng đợi trước khi giao lại. PR 195 vẫn chờ audit độc lập.

Trên máy thử, Riot Client đã bắt đầu tải PBE và ở màn hình Sign in tại lần quan sát. PO cần đăng nhập tài khoản PBE trực tiếp trên client. Tiếp tục chuẩn bị tích hợp đầu vào foreground bằng nhánh riêng, giữ chính sách read-only của windows-coach. Mốc đầu vẫn cần thao tác do checkpoint chọn và biên nhận HUD trên client thật.

Goal tự động báo usageLimited khi tiếp quản. Ca Sol vẫn thực hiện thủ công các bước có thể chạy. Trạng thái đó thuộc bộ điều phối công cụ, độc lập với kết quả nghiệm thu trên PBE.

## Adapter foreground đã có trên PR 195

Tại c8047cb0, summary PBE liệt kê các ảnh trước khi gửi và ảnh nhận kết quả theo từng actionFrame, kèm hash. Khi đặt quân, runner cần hai frame cho thấy quân rời ghế và đáp trong ô đích. Biên nhận còn ghi chưa xác minh danh tính champion. Fixture đã kiểm liên kết và hash ảnh của chuỗi hai lần mua.

Tại 56f17713, chụp screen PBE có hạn một giây và dùng hạn còn lại của thao tác nếu ngắn hơn. 25 test đã qua. Bài stall sau khi gửi ghi unconfirmed và không gửi tiếp. Cửa sổ thử Windows được chụp qua worker trong 131,8 ms. Chưa đo trên PBE.

Audit GPT gateway trên 1b311860 xác nhận giới hạn một thao tác đang chờ và ghép biên nhận đúng frame. HEAD ecb7ef5c xử lý biên nhận roll thiếu nhận diện và chặn lập kế hoạch khi màn hình kết quả rõ nhưng hạng mơ hồ. Multi-action vẫn HOLD vì chưa có ca xác minh nhận diện sau kéo, timeout chụp ảnh thật và môi trường lobby. [Audit gateway](https://chatgpt.com/c/6b195564-c90c-83ec-820c-9107a0192a61).

Tại 001372d6, runner nhận --result-reference HẠNG ẢNH cùng --result-title-box và --result-rank-box. Cần ảnh kết quả thật của đúng layout. Hai frame liên tiếp phải xác nhận cùng hạng và cả hai được lưu kèm hash. Trong fixture đã có bằng chứng hạng mơ hồ và một mẫu lẻ không được ghi thành kết quả. VOD đối chiếu hiện cắt ở hoạt cảnh cuối. Việc tiếp theo khi mở được PBE là lấy ảnh kết quả dùng để hiệu chuẩn, kiểm fixture live và nối với trace thao tác.

Từ 362e7860 có thêm --pbe-max-actions N. Sau khi qua bài một thao tác, dùng giới hạn thấp để đo chuỗi nước liên tiếp. Trace ghép biên nhận với frame gửi, nhận đủ xác nhận mới cho phép thao tác tiếp. Fixture đã kiểm hai nước mua, mỗi lần có một frame biên nhận. Bằng chứng kết quả trận và phạm vi các phase vẫn cần trên PBE.

Tại 7fd89eea, --pbe-single-action chạy một thao tác từ checkpoint và chờ biên nhận HUD. Adapter ghim tiến trình gameplay PBE tại đường dẫn cài trên máy thử. Trước khi dispatch, cần cửa sổ gameplay foreground, tham chiếu HUD đã gắn nhãn và thư mục bằng chứng mới. 20 test đích đã qua, gồm focus mất giữa lúc kéo, che mục tiêu và runner đối chiếu biên nhận một thao tác. Bằng chứng này dùng fixture. Trên máy thử, PBE vẫn thiếu executable gameplay khi kiểm, còn cửa sổ TFT 19.1 đang mở thuộc Live. Chờ lobby PBE được phép để đo vòng thao tác thật. [Quyết định và điều kiện chạy](https://github.com/defu2005/TFT/blob/7fd89eea/docs/technical-decisions.md).

## Mở đúng client PBE

Chẩn đoán thao tác ngoài game: nút Normal của TFT Live và nút thử trong một cửa sổ Tk cục bộ đều báo SendInput gửi 0/1 sự kiện, mã Windows 87. Chụp ảnh vẫn được. Cửa sổ Win32 thử riêng đã nhận cặp xuống/nhả chuột từ adapter dự án. Vì lỗi tái hiện ngoài game, chưa có căn cứ quy lỗi cho TFT hay anti-cheat. [Tài liệu SendInput](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-sendinput).

Tại 1b311860, monorepo CI và Windows Live preflight xanh. Fixture shop với WSL xác nhận 2/2 lần mua. Kiểm bổ sung bằng cửa sổ Win32 do dự án tạo cho thấy adapter gửi đúng mouse-down và mouse-up tại tọa độ test khi cửa sổ đã foreground. Fixture dùng tiến trình thử và không chạy bước kiểm danh tính executable PBE. Bài này xác minh đường gửi chuột hệ điều hành, còn bài PBE vẫn cần login và lobby.

Theo Riot, đăng nhập Riot Client bằng tài khoản PBE, chọn League of Legends rồi dùng mũi tên cạnh Play để chọn League of Legends PBE. Xác minh tải hoàn tất và lobby thử mở được trước khi lấy HWND gameplay. Lần kiểm tra gần nhất máy có tiến trình TFT Live và thư mục PBE/Game mới có một DLL, chưa có executable gameplay. PO đăng nhập trực tiếp trên client. [Hướng dẫn Riot](https://support.riotgames.com/en-us/league-of-legends/support-tools/league-of-legends-pbe-client-download).

## Checkpoint đã gửi thao tác trên TFT Live Normal

PO xác nhận phạm vi Riot cho phép bao gồm TFT Live Normal. Trên trận thật, đã kiểm một giao dịch và một chuỗi ba giao dịch do checkpoint tự chọn qua HUD, runner tự bấm và nối đủ bốn biên nhận vào frame gửi. Mã c6de819f. Giữ cờ Live riêng khỏi PBE. Phần Live xác minh đường điều khiển mua shop và chưa chạy trọn trận. Bài PBE vẫn cần client và lobby thử. [Biên bản gồm hash ảnh](https://github.com/defu2005/TFT/blob/c6de819f/manifests/evidence/m1-live-normal-checkpoint-pilot.json).

## Năm phút đầu

Chạy trong worktree sạch. Worktree chính của người dùng đang dành cho codex/ram-region-errors. Giữ nguyên native-combat/contracts/v1/. Đọc quy tắc claim trong [hướng dẫn agent](../agents/README.md).

~~~powershell
git fetch origin master codex/gpt-distillation-pilot codex/gateway-runner-feedback
git ls-remote origin refs/heads/master refs/heads/codex/gpt-distillation-pilot refs/heads/codex/gateway-runner-feedback
git log -5 --oneline origin/master
git show origin/master:docs/autonomous-backlog.json
git log --oneline origin/codex/gpt-distillation-pilot..origin/codex/gateway-runner-feedback
~~~

Master đã kiểm tại 9f47161a. Mã chạy thử trong [PR 195](https://github.com/defu2005/TFT/pull/195), baseline 412feaa9. Hai workflow xanh trên baseline. PR còn HOLD vì kiểm soát timeout OCR và kiểm định độc lập đang mở. Nếu HEAD tiến, đọc diff từ baseline, chạy lại test và audit đúng SHA. Khi hai nhánh tách nhau, so diff theo merge-base trước khi lấy commit. Bản quyết định chi tiết của pilot nằm [tại chính revision đã chạy](https://github.com/defu2005/TFT/blob/412feaa928d1a0d34bf448814a55e9b6328a10ff/docs/technical-decisions.md).

## Chia ca ngay

| Gói / người nhận | Ranh giới và đầu vào | Đầu ra đủ để bàn giao |
|---|---|---|
| A · GPT gateway, runtime | Kiểm nhánh codex/gateway-runner-feedback trước khi giao tiếp. Worker sở hữu runner và test feedback. Sửa trường hợp OCR treo dù đã đặt hạn chờ, đọc được mẫu cuối, phản hồi mâu thuẫn, mất focus hoặc shop đổi trước click. | Commit, test tái hiện từng lỗi, thời gian thực khi OCR treo, trace mua và xác nhận vàng/shop. Khi chưa thấy kết quả, chụp lại trước khi quyết định thao tác tiếp. |
| B · GPT gateway khác, perception và student | Từ 412feaa9, nhận vùng mã feature/policy và fixture. Chỉ dùng HUD và lịch sử quan sát được. Liệt kê từng hành động mà checkpoint chọn, luật chọn hoặc còn thiếu. Kiểm shop, XP, roll, field, vị trí, đồ, chọn thưởng, nhặt phần thưởng và scout theo phase thực tế. | Ma trận hành động với nguồn quyết định, tiền điều kiện, xác nhận HUD và ca thất bại. Replay liên tục giữ riêng theo trận. Từng hành động còn thiếu có owner và tác động tới trận đầu. |
| C · GPT gateway độc lập, kiểm định | Đọc diff/trace của A và B, kiểm split theo trận, cache teacher, dữ liệu sau quyết định, simulator giữ vật phẩm khi lên sao, phạm vi thông tin của mỗi ghế. Chỉ viết báo cáo. | PASS/HOLD theo SHA và theo từng mục, lệnh chạy, bằng chứng, đường dẫn hoặc Drive file ID. Nếu nghi rò dữ liệu, cách ly trận, chấm lại trước khi báo sức chơi. |
| D · Orchestrator giữ quyền điều phối client | Một người giữ chuột/bàn phím ở một thời điểm. Trong lúc A/B chạy có thể xác minh client PBE, lobby, layout và ghi HUD mẫu. Chỉ chạy checkpoint sau khi có đường thao tác có xác nhận. | Build, layout, SHA, hash checkpoint, trace và kết quả của ba mốc bên dưới. Nếu thất bại, trích đoạn đầu tiên gây lệch, giao lại cho A hoặc B cùng fixture. |

Giao trọn gói với mẫu: “Gói [A/B/C], base [SHA], branch [tên riêng], sở hữu [files], đọc [PR/runbook], bàn giao [commit hoặc Drive file ID], chạy [test và ca âm], ghi thiếu sót. Trả về SHA, bằng chứng, blocker và người nhận tiếp.” Ghi worker, conversation_id, base, branch, artifact và trạng thái trong handoff khi dispatch. Với job đã gửi, kiểm nhánh và tìm báo cáo **PR195-training-evaluation-audit-412feaa9** trong TFT-Evidence trước khi retry. Ở lần kiểm này nhánh A vẫn ở baseline, chưa xác minh file báo cáo. Client timeout 300 giây có thể xảy ra khi server còn xử lý. Chỉ giao lại khi đã đối chiếu chat và đầu ra. Thời gian phản hồi riêng lẻ không chứng minh worker hoàn tất gói.

## Nguồn lực và định tuyến

- GPT chat thường qua gateway localhost:3030 là worker mặc định, thinking mode extra_high. Trong checkout pilot chạy lệnh dưới. Kiểm mode thực nhận và quyền GitHub/Drive qua thao tác đọc đúng revision/file, xác nhận write bằng commit/file ID. Tái sử dụng conversation_id khi sửa cùng gói. Cache nhãn theo model, phiên bản prompt, patch, lịch sử quan sát và tập ứng viên. Đổi một đầu vào thì tính lại.
- Theo PO có ba tài khoản Google AI Pro, một trả phí có ưu đãi Colab, hai trial, tổng dung lượng Drive danh nghĩa 15 TB. Dùng Colab khi có batch/checkpoint tái lập. Kiểm runtime và dung lượng thực còn lại trước khi xếp lịch. Trạng thái pool Claude/GPT còn và Gemini hết là thông tin tuần này từ PO, cần kiểm lại khi dùng. Tạm bỏ nguồn sopen. Codex giữ tích hợp/QA, tránh dùng Astra làm worker mặc định. Chi phí trong quota sẵn có.
- [TFT-Evidence](https://drive.google.com/drive/folders/1FH94bDx0D9dPvcdd627iQt8I8IMb7VG8) lưu media và trace. Ghi file ID, SHA/hash, build, match ID và quyền đọc. Các thống kê archive trong handoff cũ mang ngày của snapshot. Kiểm hiện trạng khi dùng. Git lưu manifest, mã và kết quả gọn. Bí mật nằm trong kho credential cục bộ.

~~~powershell
python tools/swarm-factory/web_gateway_client.py --health
python tools/swarm-factory/web_gateway_client.py --prompt-file worker-brief.txt --thinking-mode extra_high --with-tools github,google_drive --timeout-s 300
~~~

## Kiến trúc và bằng chứng đầu ca

Ảnh HUD → trạng thái quan sát kèm thời điểm và độ chắc chắn → student có weights chọn hành động hợp lệ → đối chiếu lại mục tiêu trên frame mới → click/kéo/phím như người chơi → đọc HUD xác nhận. Khi bị che/mất focus, dừng gửi input và thu lại trạng thái. Một vạch vàng của đối thủ biểu diễn khoảng 10–19 theo ví dụ PO. Giữ khoảng hoặc unknown. Teacher GPT có thể suy luận từ lịch sử người chơi đã thấy, ghi bằng chứng quan sát, lựa chọn thay thế và điều kiện đổi ý. Tách dữ liệu hậu kiểm khỏi input student/teacher. Phạm vi PBE do PO xác nhận chỉ bao gồm tương tác giao diện bình thường. Không hook, đọc bộ nhớ, gói tin hoặc dùng trạng thái ẩn để ra quyết định.

Checkpoint hud-student-aggregated.npz có SHA256 B5C6FF237932CCDFC113B76DEEAB458CEFBFC65EFC6F4DABA9E6E28CAF8A20AA. Snapshot pilot báo 8/8 trên mẫu mô phỏng, 0/7 trên mẫu VOD người chơi. Fixture HUD có năm mẫu, hai lần mua riêng biệt và vàng 5 → 4 → 3. Các phép đo đó chưa chứng minh tự chơi trên client hay thắng người thật. Artifact điều khiển foreground trong scratch của worker cần được kiểm, đưa vào nhánh và chạy trên client. Nếu sang máy khác, yêu cầu worker xuất checkpoint/fixture có hash và Drive ID trước khi tuyên bố tái lập được.

Trong checkout pilot có dependency dự án, chạy:

~~~powershell
$env:PYTHONPATH = 'scripts;tft-sim/scripts;packages/local-vision;packages/hud-ocr'
python -m pytest -q scripts/test_window_student.py tft-sim/tests/test_replay_hud_purchase.py
$model = Join-Path $env:LOCALAPPDATA 'tft-coach/hud-shared-v1/hud-student-aggregated.npz'
Get-FileHash $model
$evidence = Join-Path $env:TEMP ([guid]::NewGuid().ToString())
python scripts/local-shop-pilot.py --shop-dir "$env:LOCALAPPDATA/tft-coach/robin-buy-3" --gold-dir "$env:TEMP/tft-fullmatch-evidence-dec09" --checkpoint $model --evidence-dir $evidence --wsl-distro Ubuntu-24.04
~~~

## Đường găng và nghiệm thu

| Mốc từ 09/12/2026 | Điều phối và điều kiện qua mốc |
|---|---|
| Ngày 1–3, thao tác đầu | A và B làm song song. D chạy một thao tác do checkpoint chọn trên client, lưu frame trước/sau, tọa độ, thời gian và thay đổi shop/vàng phù hợp. Đo độ trễ thực trước khi cập nhật ETA. |
| Ngày 3–7, nhiều vòng liên tục | Sau mốc đầu, chơi qua các phase liên tiếp và qua ít nhất một lần đổi trạng thái trong khi đang quyết định. Báo số thao tác đề xuất, gửi, xác nhận, timeout, fallback, số lần can thiệp và phase còn thiếu. |
| Ngày 7–14, mục tiêu 16–23/12 | Từ đầu tới màn kết quả PBE trong cùng một match. Lưu build/patch, SHA code, hash weights, match/trace, hạng, bảng nguồn quyết định theo action và mọi can thiệp. Nếu người sửa chiến thuật hoặc chơi hộ thì ghi assisted và chạy lại. Nếu script chơi phần lớn còn model chỉ chọn kinh tế, báo milestone tích hợp, tiếp tục mở rộng quyền quyết định của model. |

Khoảng thời gian là ước tính độ tin cậy thấp. Bắt buộc đi tuần tự qua một thao tác xác nhận thật, nhiều phase và thời lượng trận thật. Khi qua mốc, gửi PO biên bản: mục tiêu, SHA/build/hash, điều kiện thử, kết quả so với từng tiêu chí, link bằng chứng, PASS/HOLD, lỗi còn lại, owner và ETA mới. Sức chơi so với đối thủ cần nhiều trận độc lập với checkpoint đóng băng. Mục tiêu vượt tuyển thủ và coach realtime thuộc các mốc sau trong [roadmap](../superpowers/plans/2026-12-08-tft-coach-roadmap.md).

Orchestrator tự phân gói, retry, đổi worker và nhận từng phần trong phạm vi trên. HOLD khi thiếu bằng chứng, xử lý bằng ca tái hiện nhỏ nhất. Báo Chief khi cần đổi kiến trúc/phạm vi quan sát, báo PO khi tăng phí hoặc chuyển sang môi trường chính thức. Chỉ Chief Architect kiêm Orchestrator sửa technology-direction.md theo quy ước vai trò tài khoản chung. Squash-merge khi CI xanh và audit độc lập trên đúng HEAD. Sau thay đổi trạng thái, cập nhật [handoff](orchestrator-latest.md) theo [hợp đồng bàn giao](../agents/handoff.md), ghi quyết định mới vào [nhật ký](../technical-decisions.md).
