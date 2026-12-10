# Ảnh cắt cấp (fixture)

**Nguồn:** vùng cấp (profile `level`, 1920×1080) cắt từ khung HUD thật và dán lại vào khung đen 1920×1080. Không có tên người chơi, Riot ID hay dữ liệu cá nhân trong ảnh.
**Nhãn:** `frame353_lvl2.png` = 2 (Tesseract; đã xem bằng mắt "Lvl. 2"). `control_lvl5.png` = 5 (Tesseract; đã xem bằng mắt "Lvl. 5" ngày 2026-12-11).
**Dùng cho:** `packages/local-vision/tests/test_level_lvl_prefix.py`; `packages/local-vision/tests/test_level_two_digit_synthetic.py` (ảnh cấp 2 làm tiền tố). Không dùng để báo độ chính xác.

| Tệp | SHA-256 |
|---|---|
| frame353_lvl2.png | 70dad77b1d00e1895883ca1b2c67e4b0474526a8d00fbc4242b5b7b923fe73ac |
| control_lvl5.png | c8de3da343de50756e24f53c9fa59d1b09eee9b1dd8880584f0f42db9e890c39 |

Ghi chú: `frame353_lvl2.png` lấy từ `live-20261209214157-ad4ee399/runner/actions/frame-353.png`; khung `frame-1181.png` của `20261209-225603-regression-full` có cùng từng điểm ảnh trong vùng cấp, nên chỉ giữ một bản. `control_lvl5.png` lấy từ `live-20261209210943-04a11b79/runner/actions/frame-2352.png`.

---

# Level crop fixtures (English summary)

**Source:** the level box (profile `level`, 1920×1080) cut from real HUD frames and pasted onto a black 1920×1080 canvas. The images contain no player names, Riot IDs or other personal data.
**Labels:** `frame353_lvl2.png` = 2 (Tesseract; visually checked as "Lvl. 2"). `control_lvl5.png` = 5 (Tesseract; visually checked as "Lvl. 5" on 2026-12-11).
**Used by:** `packages/local-vision/tests/test_level_lvl_prefix.py`; `packages/local-vision/tests/test_level_two_digit_synthetic.py` (level-2 image as prefix). Not for reporting accuracy.
