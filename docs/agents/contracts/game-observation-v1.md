# Hợp đồng dữ liệu tft.observation.v1 — nền tích hợp offline

Trạng thái: đề xuất triển khai đầu tiên, không phải tuyên bố có dữ liệu TFT thật hoặc quyền truy cập game. Phạm vi V1: kinh tế quan sát được. Không thay `fight-v1`, `hudSchema: 2`, archive `.tftsnap` hay log decision schema 2.

## Một quan sát từ một nguồn

```json
{
  "schema": "tft.observation.v1",
  "matchId": "fixture-match",
  "label": "synthetic",
  "set": "18",
  "patch": "18.7",
  "timeBasis": "match",
  "timeMs": 0,
  "sequence": 0,
  "source": {
    "kind": "fixture",
    "streamId": "fixture-stream",
    "version": "test-v1",
    "evidenceId": "sample-0"
  },
  "fields": {
    "gold": {
      "status": "observed",
      "value": 0
    },
    "level": {
      "status": "observed",
      "value": 7
    },
    "hp": {
      "status": "observed",
      "value": 0
    },
    "stage": {
      "status": "observed",
      "value": 3
    },
    "shop": {
      "status": "observed",
      "value": [
        {
          "kind": "champion",
          "id": "TEST_UNIT",
          "cost": 3,
          "price": 2
        },
        {
          "kind": "empty"
        },
        {
          "kind": "empty"
        },
        {
          "kind": "empty"
        },
        {
          "kind": "empty"
        }
      ]
    }
  }
}
```

Ví dụ hoàn toàn tổng hợp. `matchId` là mã giả danh, không phải Riot ID. `source.kind` = screen, api, client-log, manual, authorized-export, fixture. `source.streamId` định danh luồng; `version` phiên bản producer; `evidenceId` tham chiếu bằng chứng lưu ngoài Git (không phải nội dung thô, URL bí mật hay đường dẫn máy). Loại real là khai báo nguồn, không chứng minh độ đúng hoặc quyền sử dụng. Fixture phải synthetic.

`set` và `patch` dùng string hoặc null khi chưa biết; không đồng nhất nhãn client và nhãn Riot. `timeBasis`: utc (Unix milliseconds) match (milliseconds trên trục thời gian trận đã xác định), hoặc media (milliseconds trên trục clip hoặc VOD do nguồn khai báo). Không đồng nhất các đồng hồ này. Sequence tăng nghiêm ngặt, timeMs không giảm trong mỗi match/stream. Không tự căn thời gian giữa các nguồn.

`fields` bắt buộc có gold, level, hp, stage, shop. Có thể có xp ({current,needed}: XP đã tích lũy và tổng ngưỡng), round, phase. Mỗi field gồm status observed/unknown/conflict/estimated/stale/unsupported và value. Unknown/conflict/stale/unsupported phải null; estimated không được tính là observed. Giá trị 0 hợp lệ không phải missing. Không tự điền HP, gold, level, stage. Shop gồm 5 slot khi quan sát được cấu trúc: empty, unknown, champion (id,cost,price), offer (id,price); cost và price có thể null khi chưa biết, không thay price bằng cost. V1 không chứa board/bench/items/augment; mở rộng bằng phiên bản/hợp đồng mới sau khi có mẫu thật. Một record có một nguồn chung cho các trường; fusion đa nguồn cần hợp đồng provenance theo trường ở bước sau.

## Cổng và replay

Timeline offline cũng chấp nhận **tft.observation.delta.v1**. Envelope và quy tắc giá trị giống V1, nhưng fields chỉ chứa trường được cập nhật bởi sự kiện, tối thiểu một trường. Omission giữ bản đọc trước của cùng stream với thời điểm và tuổi gốc. Unknown rõ ràng thay thế bản đọc cũ. Một stream dùng một schema trong một phiên. Cổng kiểm và replay V1 hiện tại vẫn yêu cầu snapshot đầy đủ theo hợp đồng V1. [Ví dụ từ archive đã căn chỉnh](../../handoffs/codex-archived-hud-alignment.md)

`auditObservations` tách real/synthetic, kiểm schema, trật tự luồng, patch mâu thuẫn; báo số record có hình dạng kinh tế đủ, không tính accuracy (null) nếu không có nhãn độc lập. Economy-shape-ready đòi 5 trường observed, 5 slot không thiếu và set/patch được ghi; không chứng nhận set/patch đã được đối chiếu, nguồn được cấp phép, hay trạng thái đủ cho mọi quyết định.

Replay tương thích engine cũ cần shape-ready và chỉ có champion/empty. Offer đặc biệt bị từ chối thay vì ngụy trang thành ô trống. Chỉ một trận, một stream, một label, một set/patch; hết dữ liệu báo kết thúc, không lặp. Không tự thêm board, bench, số bản đối thủ. Engine cũ vẫn có giả định chiến thuật; replay chỉ để phân tích offline, không dùng đánh giá độ đúng nếu chưa có nhãn. Đầu vào replay:

```json
{"schema":"tft.observation.replay.v1","frames":[...]}
```

Lưu ý dấu ... ở ví dụ là chỗ đặt các object quan sát, không phải JSON literal hợp lệ. File cũ vẫn dùng định dạng replay cũ. Chạy audit: `node scripts/audit-observations.js captures/observations.jsonl`; chạy test: `node --test src/ingest/observations.test.js`. Không tự động nối nguồn live hay gắn nhãn dữ liệu thật.

Bên sinh dự kiến: các adapter nguồn được cấp phép (HUD, API, log, export). Bên dùng: ingest/coach offline và bộ đánh giá. Adapter thử nghiệm HUD Schema 2 xuất các bản ghi V1 offline theo đồng hồ media. Reader V1 cũ vẫn đọc được bản ghi cũ. Reader đó cần cập nhật validator trước khi mở bản ghi dùng đồng hồ media hoặc các trạng thái mới. Xem [hợp đồng bundle và lệnh replay](../../handoffs/codex-data-first.md). Quyền sử dụng, lưu giữ, xóa evidence phải được ghi trong ledger ngoài raw data.

Producer video `numeric-hud-v1` dùng cùng hợp đồng V1 với `set` và `patch` có thể để null. Vàng, cấp, HP, stage, round và XP có trạng thái `unknown` khi OCR thiếu hoặc bất đồng. Stage và round được phát cùng nhau từ một lần đọc. Shop có trạng thái `unsupported` với producer này. Phiên bản bộ giải mã trong `source.version` phân biệt đường numeric với đường HUD Schema 2. `source.evidenceId` trỏ đến SHA-256 của log OCR và sequence. Manifest liên kết log với video, profile và nhãn nếu có. Mốc media là lưới lấy mẫu của bộ phát lại, có thể khác PTS của khung gốc. [Cách tái lập và giới hạn](../../handoffs/codex-data-first.md#pilot-số-từ-video-cục-bộ-ngày-30112026)
