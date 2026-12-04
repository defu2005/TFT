# Nghiệm thu tích hợp economy (#41)

Hai stack ghép được bằng patch ở cả hai thứ tự. Trên tree ghép ban đầu, test claim đồng thời lỗi trước khi khởi động process: `scripts/compute-queue/queue.py` của #39 che module `queue` chuẩn mà `ThreadPoolExecutor` cần. Bản sửa chỉ đổi test sang khởi động hai subprocess trước khi đọc kết quả, vẫn kiểm một claim thắng và chỉ có một commit. Phạm vi nghiệm thu là lease và audit.

## SHA đã xác minh

| Ref | SHA |
|---|---|
| master, base chung | `013450a6d57ad766401660e6999fa92f99cceb42` |
| #33, nền queue và oracle Node | `68631b5c1ad58e13abd9997e9094714ec6394b4f` |
| #39, audit queue | `82d6b027bdafb0b65fb33f696069dcfa6604a84c` |
| #25, kernel Rust | `68e8a307548cd7cb9dfcd21e0684fad21926bb80` |
| #36, CI kernel | `4b02d4296f32678fb5fa9d0a56b8665377bd39d7` |
| #53, adapter shard | `6f83b7881ff5138a7de37232a28a3ed9afe0c96f` |
| #55, lease queue Rust | `e965c044f30fc581ec9ab94bf18ace305b7379be` |
| #58, Rust audit và base draft sửa test | `b2545065c8903b5d5d84d606b971e618f02ceac7` |
| Commit sửa test | `1a36390fda0a6cf9070e5970371e3b6b0fe2a30c` |
| Ref lịch sử Node `codex/compute-queue` | `c80d2fd18f2c2e29b865b39162267b3a9d4bca6c` |

Đề xuất merge sau khi PO duyệt: **#33 → #39 → #25 → #36 → #53 → #55 → #58 → bản sửa test**. Giữ thứ tự nội bộ của mỗi stack và kiểm lại diff khi chuyển base của PR con. #33/#39 đi trước để các blob queue đã ghim có mặt trước khi đưa luồng Rust lease/audit vào nhánh đích.

## Bằng chứng

- Hai thứ tự áp dụng patch cùng cho tree `8e08a23eacd89a76ea23385bcadd4af14fb8ef19` trước bản sửa và `2371511eaf582012784fc0b284047f76f2637e1b` sau commit sửa test. Blob `queue.py` trên tree ghép trùng byte với #39.
- #58 đứng riêng có 8 test tích hợp pass. Tree ghép ban đầu có 7 pass, 1 error, 0 skip do lỗi import. Sau bản sửa, tree ghép có 8 test tích hợp, 7 test Rust, 6 test audit #39 và 4 test Node pass; smoke queue đạt và verifier shard khớp 5 khoảng. Lượt cuối có 0 fail và 0 skip. Linux, Rust 1.83.0, Node 22.23.5, Python 3.12.14.
- Trên bare Git remote tạm, hai job Rust cho 17 scenario và 85 trial mỗi arm. Audit, combine, fingerprint và cây dữ liệu của 5 batch Node lịch sử giống trước và sau khi ghi batch Rust. Lịch sử được đọc từ snapshot đã ghim; suite kiểm 28 receipt Node, 2.700.000 scenario và 172.800.000 trial mỗi arm qua các batch. Ref remote dữ liệu vẫn ở `c80d2fd`.
- GitHub ghi nhận **0 Actions run, 0 check run, 0 commit status** cho đúng head #58. Ba file thay đổi của #58 đều ngoài path filter của workflow `economy-sim`. Hai run xanh Ubuntu/Windows thuộc #55, cùng SHA `e965c044`: [push](https://github.com/defu2005/TFT/actions/runs/47365984919) và [pull request](https://github.com/defu2005/TFT/actions/runs/47366060023). Chạy local các bước fmt/check/test/build và `ci-verify.mjs` trên đúng #58 đạt, gồm 6 workload và 22 ca CLI, `mismatches: []`.
- Ngoài CI hiện có: `test_rust_queue.py --audit-oracle` (lease/audit, cạnh tranh claim, resume, receipt lỗi và 5 batch lịch sử), `test_audit.py`, `test_smoke.py`, `simulation.test.js` của Node và `shard-verify.mjs` đối chiếu adapter với Node. CI hiện có chạy kiểm tra crate và `ci-verify.mjs`.

## Tái tạo

Chạy Bash từ clone repo. Cần Git, Node 22, Python 3.12 và Rust 1.83 với rustfmt. Worktree ghép chỉ có thay đổi staged dùng để tính tree; các hành động queue đi qua remote tạm do suite tạo.

```bash
set -euo pipefail
git fetch origin refs/pull/{25,33,36,39,53,55,58}/head refs/heads/{codex/compute-queue,codex/rust-economy-queue-acceptance}
tmp=$(mktemp -d)
master=013450a6d57ad766401660e6999fa92f99cceb42
q33=68631b5c1ad58e13abd9997e9094714ec6394b4f
q39=82d6b027bdafb0b65fb33f696069dcfa6604a84c
r25=68e8a307548cd7cb9dfcd21e0684fad21926bb80
r36=4b02d4296f32678fb5fa9d0a56b8665377bd39d7
r53=6f83b7881ff5138a7de37232a28a3ed9afe0c96f
r55=e965c044f30fc581ec9ab94bf18ace305b7379be
r58=b2545065c8903b5d5d84d606b971e618f02ceac7
fix=1a36390fda0a6cf9070e5970371e3b6b0fe2a30c
git worktree add --detach "$tmp/queue" "$q33"
git worktree add --detach "$tmp/audit" "$q39"
git worktree add --detach "$tmp/exact" "$r58"
apply_delta() {
  git diff --binary --full-index "$2" "$3" > "$tmp/delta.patch"
  git -C "$1" apply --index --check "$tmp/delta.patch"
  git -C "$1" apply --index "$tmp/delta.patch"
}
apply_queue() {
  apply_delta "$1" "$master" "$q33"
  apply_delta "$1" "$q33" "$q39"
}
apply_rust() {
  apply_delta "$1" "$master" "$r25"
  apply_delta "$1" "$r25" "$r36"
  apply_delta "$1" "$r36" "$r53"
  apply_delta "$1" "$r53" "$r55"
  apply_delta "$1" "$r55" "$r58"
}
for order in queue-first rust-first; do
  tree="$tmp/$order"
  git worktree add --detach "$tree" "$master"
  if [ "$order" = queue-first ]; then
    apply_queue "$tree"; apply_rust "$tree"
  else
    apply_rust "$tree"; apply_queue "$tree"
  fi
  test "$(git -C "$tree" write-tree)" = 8e08a23eacd89a76ea23385bcadd4af14fb8ef19
  apply_delta "$tree" "$r58" "$fix"
  git -C "$tree" diff --cached --check
  test "$(git -C "$tree" write-tree)" = 2371511eaf582012784fc0b284047f76f2637e1b
done
cmp "$tmp/queue-first/scripts/compute-queue/queue.py" "$tmp/audit/scripts/compute-queue/queue.py"

verify_crate() {
  cargo fmt --manifest-path rust/economy-sim/Cargo.toml -- --check
  cargo check --locked --manifest-path rust/economy-sim/Cargo.toml
  cargo test --locked --manifest-path rust/economy-sim/Cargo.toml
  cargo build --locked --manifest-path rust/economy-sim/Cargo.toml
}
(cd "$tmp/exact" && verify_crate && node rust/economy-sim/tools/ci-verify.mjs)
(
  cd "$tmp/queue-first"
  verify_crate
  bin=rust/economy-sim/target/debug/economy-shard
  python3 scripts/compute-queue/test_rust_queue.py "$tmp/queue" "$bin" --audit-oracle "$tmp/audit" -v
  python3 scripts/compute-queue/test_audit.py -v
  python3 scripts/compute-queue/test_smoke.py
  node --test scripts/economy-pilot/simulation.test.js
  node rust/economy-sim/tools/shard-verify.mjs "$tmp/queue" "$bin"
)

gh api "repos/defu2005/TFT/actions/runs?head_sha=$r58" --jq '.total_count'
gh api "repos/defu2005/TFT/commits/$r58/check-runs" --jq '.total_count'
gh api "repos/defu2005/TFT/commits/$r58/status" --jq '{state,total_count}'
```
