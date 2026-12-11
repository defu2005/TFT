"""Cổng chọn hàng chờ Normal/Ranked, từ chối khi không chắc (fail-closed).

Mô-đun thuần: không chụp màn hình, không nhấp chuột. Đầu vào là chữ OCR đã đọc
từ các hộp nhãn; đầu ra là quyết định cho phép hoặc từ chối trước mọi cú nhấp.

Quy tắc:
- Ranked bị từ chối cho đến khi có nhãn đã kiểm trên khung thật (VERIFIED_LABELS).
  Không điền chữ hay tọa độ đoán.
- Ranked chỉ được chạy khi có cờ --manual (lệnh chat trực tiếp).
- Phải đọc được nhãn của chế độ được yêu cầu ở mọi bước.
- Theo bước (STEPS):
  - "select": màn chọn chế độ. Hai nút có thể cùng hiện cạnh nhau, nên không so
    với nhãn kia.
  - "lobby" và "offer" (lời mời nhận trận): nếu cũng đọc được nhãn của chế độ kia
    thì từ chối (chặn nhầm hàng chờ).
  - "result" (màn kết quả): cùng quy tắc với lobby và offer.
- Bước lạ thì từ chối. Mặc định là "lobby" (chặt hơn).
"""
from __future__ import annotations

from dataclasses import dataclass

NORMAL = "normal"
RANKED = "ranked"
MODES = (NORMAL, RANKED)
SELECT = "select"
LOBBY = "lobby"
OFFER = "offer"
RESULT = "result"
STEPS = (SELECT, LOBBY, OFFER, RESULT)


@dataclass(frozen=True)
class ModeLabel:
    text: str
    box: tuple[int, int, int, int]  # (left, top, right, bottom) trên khung 1920x1080


# Khóa theo (chế độ, bước). Hộp và chữ lấy từ scripts/live_normal_runner.py LABELS;
# test khóa cùng giá trị.
# NORMAL/select: nút NORMAL trên màn chọn (lobby_step bấm NORMAL khi thấy nhãn này).
# NORMAL/lobby: NORMAL_LOBBY. NORMAL/offer: NORMAL_OFFER. NORMAL/result: NORMAL_RESULT.
# RANKED: CHƯA CÓ ở mọi bước. Cần ảnh màn chọn, sảnh, lời mời và kết quả thật có Ranked.
VERIFIED_LABELS: dict[tuple[str, str], ModeLabel | None] = {
    (NORMAL, SELECT): ModeLabel("NORMAL", (662, 483, 744, 510)),
    (NORMAL, LOBBY): ModeLabel("NORMAL", (68, 12, 161, 42)),
    (NORMAL, OFFER): ModeLabel("NORMAL", (921, 501, 999, 533)),
    (NORMAL, RESULT): ModeLabel("NORMAL", (106, 9, 208, 41)),
    (RANKED, SELECT): None,
    (RANKED, LOBBY): None,
    (RANKED, OFFER): None,
    (RANKED, RESULT): None,
}


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str


def normalize(text: str | None) -> str:
    return " ".join((text or "").upper().split())


def decide_queue(requested: str, ocr_by_mode: dict[str, str | None], *, manual: bool, step: str = LOBBY) -> Decision:
    """ocr_by_mode[mode] là chữ OCR đọc từ hộp nhãn của bước `step` của chế độ đó (None nếu không đọc được)."""
    if step not in STEPS:
        return Decision(False, f"unknown_step:{step}")
    if requested not in MODES:
        return Decision(False, "unknown_mode")
    label = VERIFIED_LABELS.get((requested, step))
    if label is None:
        return Decision(False, f"label_unverified:{requested}")
    if requested == RANKED and not manual:
        return Decision(False, "ranked_requires_manual")
    if normalize(ocr_by_mode.get(requested)) != normalize(label.text):
        return Decision(False, "requested_label_not_seen")
    if step == SELECT:
        return Decision(True, "ok")
    for other in MODES:
        if other == requested:
            continue
        other_label = VERIFIED_LABELS.get((other, step))
        if other_label is not None and normalize(ocr_by_mode.get(other)) == normalize(other_label.text):
            return Decision(False, f"cross_mode_label_seen:{other}")
    return Decision(True, "ok")
