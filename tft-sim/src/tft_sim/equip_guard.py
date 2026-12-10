"""Lop chan EQUIP o adapter tft-sim (khong sua tft_goat).

Mask goc bat EQUIP khi co >=2 thanh phan, khong kiem cap dau co cong thuc.
Khi khong co cong thuc, _equip khong tieu thu gi nen teacher/bot lap den gioi han.
Chan: EQUIP chi hop le neu co held_items, hoac cap thanh phan dau co cong thuc.

Dung `guarded_engine()` de vá mask ở ba noi goi legal_mask (bot luat, encoder, env)
chi trong khoi with; ra khoi khoi thi khoi phuc nguyen trang thai.
"""
from contextlib import contextmanager

import numpy as np

from tft_goat.agent import scripted as _scripted
from tft_goat.env import actions as acts
from tft_goat.env import encoding as _encoding
from tft_goat.env import tft_env as _tft_env


def has_recipe(state, player) -> bool:
    # Dung cung ham ma _equip goi, de chan va engine luon dong y.
    if len(player.components) < 2:
        return False
    return acts.combine_components(player.components[0], player.components[1], state.set_content) is not None


def guarded_legal_mask(state, player) -> np.ndarray:
    mask = acts.legal_mask(state, player).copy()
    if mask[acts.EQUIP] and not player.held_items and not has_recipe(state, player):
        mask[acts.EQUIP] = False
    return mask


_SITES = (_scripted, _encoding, _tft_env)


@contextmanager
def guarded_engine():
    saved = [(m, m.legal_mask) for m in _SITES]
    try:
        for m in _SITES:
            m.legal_mask = guarded_legal_mask
        yield
    finally:
        for m, original in saved:
            m.legal_mask = original


def install_equip_guard() -> None:
    """Va vinh vien cho tien trinh hien tai, dung cho script thu du lieu chay vong rieng (khong qua play)."""
    for m in _SITES:
        m.legal_mask = guarded_legal_mask
