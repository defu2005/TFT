# Cổng CI cho lease và audit economy (#41)

- Base #61 `22eb3a9135aa79ca3fe55eea13bfb98c1f18a6b1`.
- Oracle queue #33 `68631b5c1ad58e13abd9997e9094714ec6394b4f`, audit #39 `82d6b027bdafb0b65fb33f696069dcfa6604a84c`, lịch sử Node `c80d2fd18f2c2e29b865b39162267b3a9d4bca6c`.

Workflow `economy-sim` chạy suite queue trên job Ubuntu hiện có, một lần theo sự kiện `push`. Các thay đổi chỉ ở queue, pilot hoặc workflow đi theo đường push. Lượt PR cho mã kernel giữ các path filter kernel hiện có. Bước tích hợp xác nhận HEAD bằng SHA sự kiện, lấy đúng hai oracle và đặt `queue.py` của #39 cạnh test trong thư mục tạm. Nếu checkout đã có `queue.py`, bước này yêu cầu blob đó khớp #39. Cách bố trí này tái hiện điều kiện ghép stack đã làm lộ lỗi import ở #61.

Sau khi chuẩn bị các oracle, test giới hạn Git ở giao thức `file`. Suite tạo bare remote tạm để thử claim đồng thời, resume, submit, audit, combine và kiểm các receipt Node lịch sử trong bản sao fixture. Cấu hình runner, quyền workflow và các bài kiểm kernel trên Ubuntu/Windows dùng cấu hình hiện có.

## Tái tạo bước CI

Chạy từ checkout SHA cần review, với Bash, Git, Node 22, Python 3.12, PyYAML và Rust 1.83. Đoạn sau dùng chính script của workflow.

```bash
set -euo pipefail
git fetch --no-tags --depth=1 origin c80d2fd18f2c2e29b865b39162267b3a9d4bca6c
cargo build --locked --manifest-path rust/economy-sim/Cargo.toml
GITHUB_SHA=$(git rev-parse HEAD)
export GITHUB_SHA
python3 - <<'PY' | bash
import pathlib
import shlex
import yaml

workflow = pathlib.Path(".github/workflows/economy-sim.yml").read_text()
step = next(step for step in yaml.safe_load(workflow)["jobs"]["verify"]["steps"]
            if "QUEUE_SHA" in step.get("env", {}))
for key, value in step["env"].items():
    print(f"export {key}={shlex.quote(value)}")
print(step["run"])
PY
```

Trên GitHub, dùng run `push` có `head_sha` đúng SHA review và mở job Ubuntu để xem dòng `head=… queue=… audit=…` cùng kết quả 8 test. Suite này bao phủ lease/audit; `shard-verify.mjs` vẫn là bài đối chiếu adapter chạy riêng.
