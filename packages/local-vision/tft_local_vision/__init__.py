"""Custom low-latency local Vision perception package for TFT HUD and Data Dragon icons."""

from .dirty_region import DirtyRegionTracker
from .digit_reader import DigitTemplateModel, LocalHudVisionReader
from .icon_matcher import IconIndex, compute_icon_descriptor
from .hp_stage_reader import LocalHpStageReader
from .mlp_digit_model import MlpDigitClassifier
from .onnx_digit_model import OnnxDigitClassifier, load_digit_classifier
from .pipeline import LocalVisionPipeline, to_hud_snapshot
from .shop_price_reader import LocalShopPriceReader

__all__ = [
    "DirtyRegionTracker",
    "DigitTemplateModel",
    "LocalHudVisionReader",
    "IconIndex",
    "compute_icon_descriptor",
    "LocalHpStageReader",
    "MlpDigitClassifier",
    "LocalVisionPipeline",
    "LocalShopPriceReader",
    "OnnxDigitClassifier",
    "load_digit_classifier",
    "to_hud_snapshot",
]
