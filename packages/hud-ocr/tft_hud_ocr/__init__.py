"""TFT Coach HUD OCR Python package."""

from .hud_tesseract import load_api, native_reader
from .set19_postprocess import (
    FieldPostprocessResult,
    Set19Lexicon,
    ShopResolution,
    disambiguate_champion,
    is_empty_crop,
    postprocess_field,
    preprocess_dark_crop,
)

try:
    from .hud_ocr import DESKTOP_PROFILE, HudReader, normalize, price_tiles
    from .roi_cache import CachedHudReader

    HAS_PIL = True
except ModuleNotFoundError as exc:
    if exc.name and exc.name.split(".")[0] != "PIL":
        raise
    HAS_PIL = False
    DESKTOP_PROFILE = None
    HudReader = None
    CachedHudReader = None
    normalize = None
    price_tiles = None

__all__ = [
    "CachedHudReader",
    "DESKTOP_PROFILE",
    "FieldPostprocessResult",
    "HAS_PIL",
    "HudReader",
    "Set19Lexicon",
    "ShopResolution",
    "disambiguate_champion",
    "is_empty_crop",
    "load_api",
    "native_reader",
    "normalize",
    "postprocess_field",
    "preprocess_dark_crop",
    "price_tiles",
]
