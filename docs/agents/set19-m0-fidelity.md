# M0 · Độ sát thực tế của simulator Set 19

**09/12/2026**, kiểm trên revision `40ede71a`. M0 có thể dùng arena để tái lập policy, so thời gian chạy và kiểm tra thông tin đầu vào. Việc công bố sức chơi Set 19 còn phụ thuộc vào các chuyển trạng thái dưới đây.

| Cơ chế | Bằng chứng hiện có | Quyết định có thể bị đảo | Công việc M1 và phép thử |
|---|---|---|---|
| Patch, roster, điều kiện mở khóa | [Ruleset 19.1 live](../../contracts/rulesets/set19/19.1-live.json) dẫn tới [lexicon](../../contracts/lexicons/set19/19.1.json) có 94 champion entries. [Ghi chú Set 19](../../tft-sim/docs/knowledge/set19.md) mô tả unlock; [loader sim](../../tft-sim/src/tft_sim/real_content.py) và [benchmark](../../tft-sim/README.md) dùng nội dung các set trước. | Roll lấy carry trong khi chưa mở khóa. | Gắn ruleset và revision dữ liệu cho từng log. Tạo hai trạng thái có/thiếu điều kiện unlock; xác minh bằng nguồn cùng patch và kiểm tập offer hợp lệ. |
| Shop, túi tướng chung và scout | [Belief search](../../tft-sim/src/tft_sim/belief_search.py) ước lượng số bản ẩn, dùng mẫu số xấp xỉ `remaining + 24` khi tính xác suất mục tiêu vào một ô shop. [Đối chiếu sáu ruleset](m1-set19-rule-reconciliation.md). [Opponent tracker](../../tft-sim/src/tft_sim/opponent_tracker.py) giữ unknown khi thiếu sao. | Giữ bài bị tranh hay đổi line. | Kiểm tra pool thật theo tier, roster và unlock; so xác suất shop ở hai lobby chỉ khác số bản đã lấy. Policy chỉ nhận scout đã quan sát. |
| Kinh tế và lên cấp | Lexicon 19.1 ghi 2 vàng để roll, 4 vàng mua 4 XP, interest cap 5. [Toy env](../../tft-sim/src/tft_sim/env.py) dùng chuyển trạng thái đơn giản riêng. | Roll ổn định, giữ lợi tức hay mua XP. | Dùng contract làm baseline rồi đối chiếu số vàng/XP trước và sau hành động trên clip cùng patch. Ghi ngoại lệ do lõi/set mechanic, bỏ qua frame bị che. |
| Combat, máu và tempo | [Bàn giao Wave 27](../../HANDOFF.md) báo 13 round với 2 thua; phần kiểm tra bên dưới tái hiện hai lần giảm HP và kiểm trực quan một lần. [Arena engine](../../tft-sim/README.md) mô tả combat theo tick chủ yếu cho Set 17. | Chấp nhận mất máu để lấy lợi tức hoặc tiêu vàng để giữ mạng. | So phân phối HP mất theo stage và bàn cờ, giữ riêng VOD kiểm tra. Khóa đầu vào tại trước combat; HP sau combat chỉ làm nhãn. |
| Item và vị trí | [Thử nghiệm định vị/trang bị](../../tft-sim/README.md) ghi trong sim cũ xáo vị trí làm hạng trung bình xấu hơn 1.00; thử nghiệm chọn unit nhận đồ có thể thay đổi thứ hạng. | Đổi carry giữ đồ hoặc đổi vị trí tank. | Kiểm mapping item, unit đích và ô hợp lệ. Chọn từ VOD ca người chơi thật thay ô hoặc chuyển đồ rồi đối chiếu sự kiện, tránh suy ra nước đi tối ưu từ kết quả đơn lẻ. |

## Tái hiện trên dữ liệu VOD thật

[Nhãn HP từ 10 segment](../../manifests/evidence/set19-m0-hp-timeline.v1.json) giữ nguyên tất cả 160 điểm thời gian, HP, stage, phase và giá trị thiếu từ bốn nguồn gắn nhãn VOD. Mỗi segment có tên clip, chỉ mục nguồn và SHA-256 của manifest gốc; bảng nguồn ghi tên và SHA-256 của bốn JSON trước khi chuẩn hóa. Từ gốc checkout chỉ cần Python và tệp đã lưu trong Git:

```sh
python tools/swarm-factory/mine_combat_loss_segments.py --inputs manifests/evidence/set19-m0-hp-timeline.v1.json
```

**Kết quả đợt này:** 10 segment, 160 frame, 2 lần giảm HP từ nhãn. Clip `youtube-9Fp0ANW4xhk-late60s`, stage gắn nhãn 6-1 và t=8s, 75→63; clip `GslQdjzU0Rk`, stage gắn nhãn 2-5 và t=15s, 96→93. Miner trả `phase=null` cho cả hai. Tên clip và kết quả HP chưa xác định được patch/hotfix hoặc toàn bộ trạng thái tiền combat.

Phép kiểm ảnh riêng dưới đây dùng cache local, không chạy chỉ từ checkout. Kiểm mắt độc lập trên HUD clip đầu thấy cùng avatar hiển thị 75 tại 4s và 63 tại 8s. Hai ảnh trong `match_chunks_w26_9Fp0_late/chunk_01` khớp SHA-256 của manifest:

| Ảnh nguồn | SHA-256 |
|---|---|
| `chunk_01_f02_t004s.png` | `506e9f610639e051ef93aed412855d104aa4836bf15366215ef253cf572d1047` |
| `chunk_01_f03_t008s.png` | `4e60ed71c834bf2257450c5d2d9bb0c61e631cb997a6585cb5278faca89e0030` |

**Bàn giao B3.** Có thể dùng cặp ảnh này kiểm quy tắc thời điểm quan sát/nhãn và bảo toàn unknown ngay trong M1. Để kiểm sức chơi, cần xác minh patch và nguồn, có ví dụ hành động thực sự quan sát được, rồi tách theo trận trước khi train/eval.

### Kiểm lại từ nguồn gốc

Tải [archive VOD M0 trong TFT-Evidence](https://drive.google.com/file/d/15S4zfp3z4yyECDigVBwCoSrr9TH4b-hg/view?usp=drivesdk) bằng tài khoản có quyền. File ID 15S4zfp3z4yyECDigVBwCoSrr9TH4b-hg chứa bốn JSON đầu vào gốc, manifest của clip đã kiểm và hai ảnh gốc ở 4s/8s. SHA-256 của ZIP từ Drive khớp bản local: 9f2df678a97e32916593105657bb62e243e8a0bf46d3b7b1dfe40e443d1ef6c3.

Trong PowerShell, từ thư mục chứa ZIP:
~~~powershell
$archive = (Resolve-Path ./tft-ai-m0-unsealed-vod-inputs.zip).Path
if ((Get-FileHash $archive).Hash -ne '9f2df678a97e32916593105657bb62e243e8a0bf46d3b7b1dfe40e443d1ef6c3') { throw 'Archive checksum mismatch' }
$s = Join-Path $env:TEMP ('tft-m0-vod-' + [guid]::NewGuid())
Expand-Archive -LiteralPath $archive -DestinationPath $s
Get-FileHash "$s/match_chunks_w26_9Fp0_late/chunk_01/*.png"
~~~
So hai hash với bảng trên rồi mở ảnh để kiểm số HP. Chạy miner từ gốc repo với bốn JSON đã giải nén để đối chiếu fixture trong Git.
