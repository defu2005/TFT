# P03 · Baseline tft-sim

- Task và claim `pilot-01/P03` tại `3e4109ebf60568a963bb2fcea2106af4cce6f69c`.
- Base kiểm thử `013450a6d57ad766401660e6999fa92f99cceb42`. Nhánh bàn giao `codex/pilot-01-p03-sim-baseline`.
- Cloud Linux, Python 3.12.14, NumPy 2.3.5, pytest 9.2.0.

## Tái lập

Từ gốc checkout của base, tạo môi trường Python riêng và chạy suite theo hướng dẫn của repo.

```bash
python3 -m venv /tmp/tft-p03-venv
/tmp/tft-p03-venv/bin/python -m pip install numpy==2.3.5 pytest==9.2.0
cd tft-sim
PYTHONPATH=src /tmp/tft-p03-venv/bin/python -m pytest -q -rs
```

Kết quả trên Cloud là **8 đạt, 1 bỏ qua**. `tests/test_bc.py` bỏ qua ở bước import vì thiếu `torch`, dependency tùy chọn `bc`. Môi trường thực thi có sẵn plugin AnyIO và phát một cảnh báo tương thích pytest 10 trong lần chạy.

## Đối chứng với 200 lobby tổng hợp

Chạy từ `tft-sim/` sau bước trên. `ToyEnv` là môi trường kiểm tra của harness. Cả hai nhóm chọn ngẫu nhiên trong các hành động hợp lệ, với bốn ghế mỗi nhóm và thứ tự ghế xoay theo seed. Harness dùng 2.000 mẫu bootstrap theo lobby với seed bootstrap 0.

```bash
PYTHONPATH=src /tmp/tft-p03-venv/bin/python - <<'PY'
import json

from tft_sim.env import ToyEnv
from tft_sim.harness import evaluate, replay_matches

def random_legal(observation, rng):
    return rng.choice(observation["legal"])

result = evaluate(ToyEnv(), random_legal, random_legal, list(range(200)))
result["replay_seed_7_matches"] = replay_matches(ToyEnv(), random_legal, random_legal, 7)
assert result["replay_seed_7_matches"]
assert result["ci95_diff"][0] <= 0 <= result["ci95_diff"][1]
print(json.dumps(result, indent=2))
PY
```

| Seed lobby | Số lobby | Hạng TB A | Hạng TB B | A − B | CI 95% | Replay seed 7 |
|---|---:|---:|---:|---:|---|---|
| 0–199 | 200 | 4,49625 | 4,50375 | −0,00750 | [−0,25506; +0,22750] | Khớp action trace và thứ hạng |

Khoảng tin cậy chứa 0. Kết quả kiểm tra cách chia ghế, thống kê của harness và khả năng phát lại trong `ToyEnv`.

## Đối chiếu codex/sim-e

Trên `ff95d66eaac61ffef2bea9521f0ed56284473ecc`, hai tệp dưới `tft-sim/results/fixed/real/` dùng seed engine 241000–241999. Đây là số đọc từ báo cáo đã commit.

| Báo cáo | Lobby hoàn tất | A − B | CI 95% |
|---|---:|---:|---|
| `play_v5_v4null.json` | 1.000 | −0,058 | [−0,16553; +0,05351] |
| `play_v5_clone_v4.json` | 1.000 | −0,050 | [−0,15800; +0,05601] |

Nhánh này có checkpoint `tft-sim/results/checkpoints/clone_v5_seed0.pt` và dữ liệu CDragon 18.7 dưới `tft-sim/data/cdragon/`. Để kiểm lại kết quả v5, cần checkout SHA của `sim-e` và tái lập môi trường engine và Torch theo handoff của nhánh. Phép chạy P03 chỉ xác minh baseline harness trên base đã ghim. Kết quả engine của `sim-e` được đối chiếu từ JSON.
