"""TFT Coach HUD OCR Python package."""

from .hud_tesseract import load_api, native_reader

try:
    from .hud_ocr import DESKTOP_PROFILE, HudReader, normalize, price_tiles

    HAS_PIL = True
except ModuleNotFoundError as exc:
    if exc.name and exc.name.split(".")[0] != "PIL":
        raise
    HAS_PIL = False
    DESKTOP_PROFILE = None
    HudReader = None
    normalize = None
    price_tiles = None

__all__ = [
    "DESKTOP_PROFILE",
    "HAS_PIL",
    "HudReader",
    "load_api",
    "native_reader",
    "normalize",
    "price_tiles",
]
