"""Cổng chọn hàng chờ Normal/Ranked, từ chối khi không chắc (fail-closed).

Mô-đun thuần: không chụp màn hình, không nhấp chuột. Đầu vào là chữ OCR đã đọc
từ các hộp nhãn; đầu ra là quyết định cho phép hoặc từ chối trước mọi cú nhấp.

Quy tắc:
- Ranked bị từ chối cho đến khi có nhãn đã kiểm trên khung thật (VERIFIED_LABELS).
  Không điền chữ hay tọa độ đoán.
- Ranked chỉ được chạy khi có cờ --manual (lệnh chat trực tiếp).
- Phải đọc được nhãn của chế độ được yêu cầu; nếu cũng đọc được nhãn của chế độ
  kia thì từ chối (chặn nhầm hàng chờ).
"""
from __future__ import annotations

from dataclasses import dataclass

NORMAL = "normal"
RANKED = "ranked"
MODES = (NORMAL, RANKED)


@dataclass(frozen=True)
class ModeLabel:
    text: str
    box: tuple[int, int, int, int]  # (left, top, right, bottom) trên khung 1920x1080


# NORMAL: hộp và chữ lấy từ scripts/live_normal_runner.py (LABELS[NORMAL]); test khóa cùng giá trị.
# RANKED: CHƯA CÓ. Cần ảnh màn chọn chế độ thật có nút Ranked cạnh nút Normal.
VERIFIED_LABELS: dict[str, ModeLabel | None] = {
    NORMAL: ModeLabel("NORMAL", (662, 483, 744, 510)),
    RANKED: None,
}


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str


def normalize(text: str | None) -> str:
    return " ".join((text or "").upper().split())


def decide_queue(requested: str, ocr_by_mode: dict[str, str | None], *, manual: bool) -> Decision:
    """ocr_by_mode[mode] là chữ OCR đọc từ hộp nhãn của chế độ đó (None nếu không đọc được)."""
    if requested not in MODES:
        return Decision(False, "unknown_mode")
    label = VERIFIED_LABELS.get(requested)
    if label is None:
        return Decision(False, f"label_unverified:{requested}")
    if requested == RANKED and not manual:
        return Decision(False, "ranked_requires_manual")
    if normalize(ocr_by_mode.get(requested)) != normalize(label.text):
        return Decision(False, "requested_label_not_seen")
    for other in MODES:
        if other == requested:
            continue
        other_label = VERIFIED_LABELS.get(other)
        if other_label is not None and normalize(ocr_by_mode.get(other)) == normalize(other_label.text):
            return Decision(False, f"cross_mode_label_seen:{other}")
    return Decision(True, "ok")
