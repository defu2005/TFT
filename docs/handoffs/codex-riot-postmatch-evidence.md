# Bằng chứng hậu trận qua Riot TFT Match History

Ngày 2026-11-30. Nhánh **codex/riot-postmatch-evidence**, dựa trên **c8ad01c3**. Adapter tải một JSON theo match ID hoặc nhập JSON đã xuất. Match History công bố các trường hậu trận như last_round, level và placement. [Tài liệu Riot](https://developer.riotgames.com/docs/tft#match-history) · [TFT Match API](https://developer.riotgames.com/apis#tft-match-v1)

## Sử dụng

Đặt **RIOT_API_KEY** trong môi trường cục bộ để gọi fetch và **TFT_MATCH_PUUID** để chọn người chơi khi normalize. Dùng match alias của cùng dataset nếu cần đối chiếu HUD. Đặt thư mục evidence ngoài Git với quyền truy cập cục bộ phù hợp.

~~~powershell
node scripts/riot-postmatch.js fetch asia VN2_123456 evidence-directory
node scripts/riot-postmatch.js normalize evidence-directory/riot-tft-match-SHA256.json mobile-match-01 real > postmatch.json
~~~

Fetch dùng HTTPS tới regional host cố định, truyền key trong header và từ chối redirect. Nếu có JSON chính thức xuất sẵn, dùng normalize trực tiếp. Tệp gốc được lưu theo SHA-256 và có thể đối chiếu với evidenceId của bản tóm tắt. Tệp chuẩn hóa chỉ xuất các trường được chọn cho người chơi. Match ID gốc, PUUID và Riot ID nằm trong dữ liệu gốc cục bộ.

## Hợp đồng và kiểm thử

**tft.postmatch.v1** giữ set, build client được báo cáo, mốc game_datetime, duration và kết quả cuối của người chơi. Giữ riêng trường vắng với trường có danh sách trống. Last round là ordinal của API. Gold left và level thuộc kết quả cuối, chưa dùng như trạng thái của một round HUD.

Patch giữ null. Số build client có thể không phân biệt hotfix, và từng phản hồi có thể chỉ trả placeholder. Không suy ra patch bằng timestamp hoặc set number. Bước nối timeline cần bằng chứng ghép match cụ thể và ánh xạ build được đối chiếu. [Báo cáo ví dụ về build placeholder](https://github.com/RiotGames/developer-relations/issues/1185) · [Báo cáo về build và b-patch](https://github.com/RiotGames/developer-relations/issues/820)

Đã kiểm thử định tuyến, bảo vệ header khi redirect, khớp match ID, giới hạn payload, trường tùy chọn và loại định danh người chơi. CLI normalize chạy thành công với mẫu synthetic có build placeholder và gold_left bằng 0. **212 test Node** đạt. Chưa gọi Riot bằng credential hoặc xử lý payload hậu trận thật được cấp quyền. G1/G2 và đối chiếu Decision Engine trên trận thật vẫn mở.
