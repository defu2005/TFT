# `tft-hud-ocr` (`packages/hud-ocr`)

Packaged Python module for read-only TFT HUD OCR (`DESKTOP_PROFILE`, `HudReader`, `price_tiles`, `native_reader`).

- Missing or unreadable HUD fields stay `unknown` / `None` rather than silent `0` coercion.
- `scripts/hud_ocr.py` and `scripts/hud_tesseract.py` remain in place for backwards compatibility with existing scripts.
