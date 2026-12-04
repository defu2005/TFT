# Pilot kinh tế synthetic

Runner là `scripts/economy-pilot/run.js`. Dữ liệu là synthetic. Không dùng VOD, không dùng batch lịch sử của hàng đợi.

Hàng đợi nhận summary từ lệnh `summarize`. Cách claim và nộp nằm ở [`compute-queue/README.md`](../compute-queue/README.md).

## Chạy

Chạy từ gốc repo với Node.js. Thư mục kết quả đặt ngoài Git.

```sh
run_dir=/path/to/economy-pilot
node scripts/economy-pilot/run.js init "$run_dir" --scenarios 1000 --trials 16 --shard-size 25
node scripts/economy-pilot/run.js run "$run_dir" --workers 4
node scripts/economy-pilot/run.js report "$run_dir" > "$run_dir/report.json"
```

`--to` là cận loại trừ. Hai máy có thể chia `--from` và `--to` nếu dùng chung manifest. Runner kiểm fingerprint và checksum trước khi tái sử dụng shard. Hai worker trùng dải có thể công bố một kết quả giống nhau; công bố dùng hard link trong một thư mục.

`init` ghi `manifest.json` schema `tft.economy-pilot.v1`. `summarize` in một dòng `tft.economy-shard-summary.v1`. Fingerprint của runner là SHA-256 của `JSON.stringify` manifest. Với manifest do chính `init` ghi, byte đó khớp byte file sau khi bỏ newline cuối, và đó là fingerprint mà `queue.py` kiểm.

Runner từ chối manifest có `implementation` khác hash hiện tại của `run.js`, `simulation.js`, `src/data/profile.js`, `src/data/rules.js` và `src/engine/odds.js`. Bốn batch floor và chatgpt tại upstream `c80d2fd` khớp bộ hash này. Batch `economy-scale-20261201` ghim runner `3b257d79` và không được runner này tải lại.

## Phạm vi mô phỏng

Pilot định lượng một pha chuẩn bị với dữ liệu synthetic. Odds là bảng mặc định của repo. Ba phương án là `hold`, `roll` và `level_then_roll`. Ngưỡng giữ vàng mặc định là 30. Giá mua bằng tier, 4 XP mỗi lần mua, giá roll và giá XP lấy từ engine.

Các lần roll dùng cùng chuỗi số theo trạng thái và trial giữa các phương án. Trong một shop, các bản cùng tier được rút không hoàn lại. Pool đối thủ giữ cố định trong pha chuẩn bị. Kết quả đo xác suất mua đủ, số bản, vàng, lãi, cấp và số lần refresh trên tập scenario đã sinh. Sức mạnh bàn, sát thương và HP sau giao tranh không nằm trong phép đo này.

```sh
node --test scripts/economy-pilot/simulation.test.js
```

## Ngoài phạm vi

Audit VOD, dataset VOD và ba đường dẫn schema dùng chung với realtime không có trong PR này. Chúng vẫn ở `codex/compute-queue` tại `c80d2fd18f2c2e29b865b39162267b3a9d4bca6c`:

- `scripts/economy-pilot/audit-vod.py`
- `docs/vod-dataset.md`
- `scripts/normalize-vod-dataset.py`
- `scripts/test_normalize_vod_dataset.py`
- `docs/vod-input-schema.md`
- `schemas/tft.vod.input.v1.schema.json`
- `src/data/fixtures/vod-input-v1.example.json`
