# Proof synthetic BUY với feed producer #79

Live `NOT_RUN`. Chỉ sử dụng dữ liệu replay và ảnh synthetic. Harness không khởi tạo adapter Windows.

Từ checkout runner, dùng Node, Python có Pillow, FFmpeg với FFV1 và FFprobe. `PRODUCER_ROOT` ghim #79 `f70c4f61995e94f7b97f17e605ddc12696d522c2`. `SCORER_ROOT` ghim #64 `add2b7e9f309be255c6e2ee3725e038f0c889aa4`.

```sh
scratch="$(mktemp -d)"
node test/harness/windows-buy-loop/produce_external_fixture.mjs "$PRODUCER_ROOT" "$scratch/checkpoint"
python3 -B test/harness/windows-buy-loop/prove_external_buy.py \
  --checkpoint "$scratch/checkpoint" --scorer-root "$SCORER_ROOT" --out "$scratch/proof"
```

`--checkpoint` nhận thư mục JSONL ngoại sinh tạo ngoài runner. Driver gọi gate fixture của producer #79 và renderer thật. Nó lưu cặp HUD/thẻ nguyên trạng sau ack `suggestionWritten`, cùng file ack và manifest. Đây là checkpoint **thẻ còn mở**. Feed đầy đủ của CLI fixture #79 kết thúc bằng invalidate `fixture_ended`, nên harness từ chối nếu event đó đã tới. Driver giữ nguyên `source=replay` và không bổ sung epoch capture cho HUD.

Harness đưa cùng cặp event qua `BuyCase.read()` thật để chứng minh bị từ chối trước attempt. Nhánh dương chạy mô hình fake riêng với cửa sổ fixture ghim và clock replay tại điểm ack. Clock này chỉ ánh xạ thời gian còn lại sang timeline monotonic của proof; capture clock và PTS của clip synthetic xuất phát từ recorder. Fixture đóng khi trùng thẻ, sai cửa sổ, đã thu hồi, ack sai hoặc tới hạn. Fake input chỉ đổi trạng thái trong mô hình. Ảnh trước/sau kiểm slot và vàng synthetic, rồi review liên kết frame với SHA-256 clip. Bỏ frame sau trong review phải trả `unknown` dù vẫn có một dispatch giả.

Giữ cục bộ `manifest.json`, `events.jsonl`, `renderer.jsonl`, mỗi `timeline.jsonl`, clip, review, JSONL scorer và verdict. Manifest ghi SHA của runner/producer/scorer, hash các input và provenance replay/synthetic. Windows CI dùng job opt-in synthetic hiện có. Kết quả proof không thay thế nghiệm thu capture/profile trên client thật.
