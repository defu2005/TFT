"""Custom low-latency local Vision perception package for TFT HUD and Data Dragon icons."""

from .dirty_region import DirtyRegionTracker
from .digit_reader import DigitTemplateModel, LocalHudVisionReader
from .icon_matcher import IconIndex, compute_icon_descriptor
from .hp_stage_reader import LocalHpStageReader
from .pipeline import LocalVisionPipeline, to_hud_snapshot

__all__ = [
    "DirtyRegionTracker",
    "DigitTemplateModel",
    "LocalHudVisionReader",
    "IconIndex",
    "compute_icon_descriptor",
    "LocalHpStageReader",
    "LocalVisionPipeline",
    "to_hud_snapshot",
]
