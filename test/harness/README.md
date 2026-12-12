# Baseline Linux / Windows

Bộ này khóa mốc 1 của kế hoạch #17: test chạy lại được trên Linux và Windows, log nằm trong thư mục tạm, quyết định offline đo được, và MCP stdio được kiểm bằng fixture replay. Không dùng credential dịch vụ mạng, không dùng VOD riêng, không tải archive HUD.

Phiên bản khóa nằm ở `versions.json`:

- Node 22. Mức `engines` cao nhất trong `package-lock.json` là `node >= 20`.
- Python 3.12. `tft-sim/pyproject.toml` yêu cầu `>=3.11`; `docs/hud-reader.md` yêu cầu Python 3.10 trở lên.

## Chạy lại

Từ gốc repo, sau `npm ci` và `python -m pip install "pytest>=8" "numpy>=1.26" pillow`:

```bash
node scripts/run-baseline.mjs
```

Lệnh thành phần:

| Việc | Lệnh |
|---|---|
| Node, gồm smoke standalone | `node --test --test-timeout=60000` |
| Chỉ smoke standalone | `node --test scripts/test-live-run.js` |
| MCP stdio, fixture replay | `node --test src/mcp/e2e.test.js` |
| Quyết định offline | `npm run bench` |
| tft-sim | `cd tft-sim && PYTHONPATH=src python -m pytest -q -ra` |
| Parser HUD | `python scripts/test_hud_ocr.py -v` |

Workflow tương ứng là `.github/workflows/baseline.yml`, chạy `ubuntu-latest` và `windows-latest`. File chạy nằm ở `scripts/run-baseline.mjs`, không nằm trong thư mục `test/`, vì `node --test` thực thi mọi file `.js` và `.mjs` bên trong một thư mục tên `test`.

## Smoke standalone

`scripts/test-live-run.js` trỏ file client tới đường dẫn không tồn tại trong thư mục tạm, đợi một quyết định tối đa 5 giây, kiểm tra log JSONL, rồi xóa thư mục đó. Không có snapshot thì quyết định là `hold` và lý do ghi các trường thiếu. Kết quả này không chứng minh client TFT trên Windows.

## Skip không phải pass

- `TFT_SET18_ART_ZIP` không có trong CI. Các test ảnh/OCR trong `HudImageTests` được ghi `skipped`. Test parser `HudParsingTests` phải chạy và đạt. Thiếu cả hai thì harness hỏng.
- `tft-sim` không cài `torch`. `test_bc` skip vì `pytest.importorskip("torch")`. Dòng skip được in ra và không được tính là pass.

## MCP và EPERM

`src/mcp/e2e.test.js` bật server bằng stdio với `TFT_SOURCE=replay`. Fixture mặc định là `src/data/fixtures/replay-synthetic.json` (khung tổng hợp, không phải payload client). Nếu log có `EPERM` hoặc `EACCES` trên pipe/socket của subprocess, harness ghi chẩn đoán và vẫn trả lỗi. `src/mcp/server.js` không bị sửa chỉ vì lỗi đó.

## Ngoài phạm vi

Nhánh này không gộp các tham chiếu chưa merge của các mốc sau: `codex/compute-queue` tại `c80d2fd18f2c2e29b865b39162267b3a9d4bca6c`, `codex/set19-realtime-backlog` tại `64af37199ddce6e07b6d2dba0e2464a7d234e464`, PR #14 và draft PR #16.
