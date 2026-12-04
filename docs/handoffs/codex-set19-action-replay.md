# Nghiệm thu thẻ Set 19 sau thay đổi trạng thái

- Mốc #47. Base #57 tại `6981b7b20da1c4f3f8da8fbb7f55caf5d821cc10`. Nhánh `codex/set19-action-replay`.
- Ca mới dùng bản ghi detector và OCR tổng hợp, đặt trên PTS nguồn đã đo của clip FFV1 tổng hợp. Các ca xác minh vòng đời thẻ qua `replayHud`. Tín hiệu đổi shop hoặc kinh tế được báo theo trạng thái quan sát, chưa xác nhận thao tác cụ thể của người chơi.

| Tình huống | Base #57 | Kết quả trên nhánh này |
| --- | --- | --- |
| Buy | Có ca thu hồi khi mất chỗ bench. Có ca replay dữ liệu ghi sẵn kiểm sự kiện mua. | Thêm thẻ buy đang hiện, shop đổi, OCR cũ bị loại, chỉ phát lại từ revision mới. |
| Roll | Có ca đổi shop hoặc version sau gợi ý roll. | Thêm lượt roll đang hiện rồi shop đổi, offer thiếu dữ liệu và ảnh mới đầy đủ. |
| XP | Có ca `economy_changed` và OCR XP cũ đến muộn. | Thêm ca XP thiếu hoặc mâu thuẫn sau khi thẻ hiện, rồi quan sát kinh tế mới mới được phát thẻ. |
| Làm khác | Guard thu hồi thẻ khi shop hoặc kinh tế đổi. | Thẻ XP bị thu hồi bởi shop đổi với lý do `shop_changed`. |
| OCR đến muộn | Có ca giữ OCR cho tới detector, drop sau shop đổi hoặc hết hạn. | Thêm OCR cũ sau đổi shop, và OCR giữa hai mốc thay đổi bị loại bởi mốc kinh tế mới hơn. |
| Thao tác đôi | Chưa có ca hai mốc thay đổi liên tiếp trước lần cập nhật thẻ. | Thêm hai dấu hiệu shop và kinh tế ở PTS 2050 và 2100. Thẻ cũ chỉ bị thu hồi một lần, mẫu xen giữa bị loại. |
| Shop đổi hoặc bị che | Có ca đổi version, che, mở lại và chặn OCR trước khi mở. | Chạy lại các ca cũ và thêm kiểm thứ tự thu hồi → phát lại trên PTS nguồn. |
| Capture mất | Có ca kết thúc sạch, worker lỗi hoặc một worker bị treo sau khi worker kia dừng. | Chạy lại các ca đó và TTL 250 ms. Phần mất tín hiệu từ thiết bị thật chưa được kiểm. |
| Snapshot trùng | Replay tổng hợp từ chối id trùng, và HUD refresh cùng PTS giữ hạn. | Thêm bản đọc cùng PTS mâu thuẫn. Giữ refresh cùng PTS khi nội dung nhất quán. |
| Thiếu hoặc mâu thuẫn dữ liệu | Decider có ca thiếu giá, HP hoặc XP và ngưỡng XP sai. | Thêm thu hồi thẻ đang hiện, chặn phục hồi từ dữ liệu cũ và chỉ phát lại khi có trạng thái đủ điều kiện mới. |

Base phát lại cùng PTS 2000 khi hai bản OCR báo vàng khác nhau. Base cũng phát lại XP ở PTS 2150 khi x/y chỉ trở về đúng giá trị đã thấy trước một lần đọc mâu thuẫn. Bản sửa thu hồi với `hud_snapshot_conflict`, loại các bản đọc còn lại của PTS đó, và chỉ dùng ảnh đủ điều kiện phát gợi ý để làm mốc revision. Bản ghi `abstain` vẫn có thể thu hồi thẻ. TTL và hợp đồng renderer giữ nguyên.

## Kiểm thử

Node v24.22.3. Tạo clip bằng `PYTHONPATH=scripts python3 -c 'from pathlib import Path; from test_set19_replay_sync import make_clip; make_clip(Path("/workspace/work/tft-action-pts"), replace=False, economy=True)'` sau khi tạo thư mục scratch. Lệnh `ffprobe -v error -select_streams v:0 -show_entries stream=time_base:frame=best_effort_timestamp -of json /workspace/work/tft-action-pts/shop.mkv` cho time base 1/1000 và năm PTS đầu 2000, 2050, 2100, 2150, 2200. Không lưu clip trong Git.

| Lệnh | Kết quả |
| --- | --- |
| `node --test --test-name-pattern='visible shop change\|two detector changes\|contradictory readings\|unreadable or contradictory XP' src/replay/hudPlayback.test.js` trên base với đúng test mới | 3 đạt, 2 lỗi, 0 bỏ qua |
| `node --test src/replay/hudPlayback.test.js src/replay/hudFreshnessTtl.test.js src/replay/set19OrderingRegression.test.js scripts/show-set19-suggestions.test.js` | 42 đạt, 0 lỗi, 0 bỏ qua |
| `npm test` | 261 đạt, 0 lỗi, 0 bỏ qua |

Không có blocker cho các ca replay. Xác nhận click thật, thứ tự chính xác của nhiều thao tác giữa hai ảnh và mất tín hiệu phần cứng vẫn ngoài bằng chứng của lần chạy này.
