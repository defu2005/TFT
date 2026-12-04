# Bàn giao Rust decision-core buy và hold

- Issue [#44](https://github.com/defu2005/TFT/issues/44), thuộc mốc #17
- Nhánh `codex/rust-decision-buy-hold`
- Commit mã buy/hold `7300518944cecef170543f16524c51c71d5740d4`
- Agent Codex, ngày 2026-12-04, trạng thái xong mốc và chờ PO review

## Base và nhánh xếp chồng

Commit cha của phần triển khai là `58503312199ae65641e73c5a5d1a507bfa67aa83`. Oracle Node lấy hành vi từ `013450a6d57ad766401660e6999fa92f99cceb42`. GitHub dùng nhánh base `cursor/decision-parity-offline-781d` của [#43](https://github.com/defu2005/TFT/pull/43). Tại lúc kiểm tra, đầu nhánh là `efa02c3ca73ecc6281b9372b8d39deb38894e93f`, thêm một commit tách kiểm tra pin khỏi kiểm tra đầu ra. Commit đó giữ nguyên manifest, expected và mã Node được đối chiếu.

Không cần xếp lại để PO review. Merge base của diff vẫn là SHA đã ghim. Đã áp riêng commit mã lên `efa02c3` trong worktree tạm, không xung đột. Trên worktree đó, lệnh `pin`, 8 test harness và toàn bộ so sánh Node/Rust đều qua. Sau khi PO quyết định cách tích hợp #43, xác định lại base theo lịch sử trên master trước khi chuyển draft sang luồng tích hợp.

## Phạm vi

- Crate độc lập nhận một JSON state trên stdin và trả một JSON report trên stdout. State theo schema MCP mặc định. Vàng và cấp null hoặc có cờ unknown đi vào factors dưới dạng null. Ô shop trống và ô chưa đọc có trace riêng. Nếu cấp chưa biết, `hit` của ứng viên đã chấm là null.
- Mua dùng giá hiển thị nếu có, kể cả 0. Giá bỏ trống dùng tier và giá null chặn mua. Tier vẫn dùng để tính odds. Điểm tính trên số bản sở hữu, pool, độ khẩn và lãi bị mất. Giữ ô sớm hơn khi điểm thô hòa. Trace giữ thứ tự ô.
- Dùng điểm cạnh tranh XP/roll/sell để xác định khi nào buy/hold đúng với Node, gồm nhánh mua trước khi roll nếu ngân sách còn đủ. Khi Node chọn hành động ngoài lát, trả `decision.action = "unsupported"` với lý do `xp`, `roll` hoặc `sell`. Các cấu hình rules, profile, item và dấu hiệu extension Set 19 được nhận diện ở đầu vào cũng trả `unsupported`. Metadata lạ thông thường bị bỏ qua.
- Đối chiếu quyết định trong phạm vi, ô chọn, điểm, hit, factors và toàn bộ trace buy theo thứ tự. Oracle MCP cho biết ô chọn qua chuỗi lý do, còn điểm và hit lấy từ ứng viên tương ứng. Hold có quyết định riêng và trace buy. Phép so sánh dùng canonicalization của #43. Rust chỉ xuất trace buy, không xuất trace XP/roll/sell, lý do tự nhiên, caveats hay log CLI production.
- Ca stale chỉ xét state sau khi HUD đã bị loại. Việc kiểm tra thời gian stale và giao diện realtime Set 19 nằm ngoài lát này. Số liệu chỉ dựa trên fixture synthetic, không đo parity toàn engine hoặc ván thật.

## Kiểm thử

Chạy trên Linux với Node v24.22.3 và Cargo/Rust 1.100.1. Lockfile của Cargo được dùng qua `--locked`.

| Lệnh | Kết quả |
| --- | --- |
| `node rust/decision-core/tools/compare.mjs` | 11 ca MCP đã khóa và 14 ca MCP bổ sung đều khớp phép chiếu, không bỏ ca. Trong 11 ca đã khóa có 10 quyết định buy/hold và 1 XP trả unsupported. |
| `node test/harness/decision-parity/run.mjs check` | 11 ca Node MCP và Node CLI khớp oracle #43 tại base ghim. |
| `node --test test/harness/decision-parity/parity.test.js` | 7 qua trên base ghim và 8 qua trên worktree đầu #43 đã áp commit mã. |
| `npm test` | 190 qua, 0 lỗi, 0 bỏ qua trên nhánh ghim. |
| `npm run bench` | Chạy xong 200.000 lượt quyết định Node. |
| `cargo test --locked --manifest-path rust/decision-core/Cargo.toml` | 7 test Rust qua, 0 lỗi. |
| `cargo clippy --locked --manifest-path rust/decision-core/Cargo.toml --all-targets -- -D warnings` | Qua. |
| `cargo fmt --manifest-path rust/decision-core/Cargo.toml -- --check` | Qua. |

Năm ca ưu tiên gồm `sufficient` (buy ô 1 theo chỉ số từ 0), `optional-unknown` (buy ô 0 với hit null), `missing-gold-declines` (hold), `stale-hud-rejection-shape` (hold), và `tie-slot-order` (buy ô 0 dù XP có điểm dương).

## Chạy lại và tiếp quản

```sh
npm ci
node test/harness/decision-parity/run.mjs check
cargo test --locked --manifest-path rust/decision-core/Cargo.toml
node rust/decision-core/tools/compare.mjs
printf '%s\n' '{"gold":null,"level":null,"hp":100,"stage":1,"shop":null}' |
  cargo run --quiet --locked --manifest-path rust/decision-core/Cargo.toml
```

Bắt đầu từ `rust/decision-core/src/lib.rs` và `rust/decision-core/tools/compare.mjs`. Input JSON sai schema trả exit code khác 0. Kết quả unsupported vẫn là JSON hợp lệ để caller offline xử lý. Không có tiến trình nền hoặc yêu cầu dữ liệu đang chờ.

## Vòng kiểm tra tích hợp trên đầu #43

- Base tích hợp `efa02c3ca73ecc6281b9372b8d39deb38894e93f`, Node oracle pin `013450a6d57ad766401660e6999fa92f99cceb42`, merge base của draft `58503312199ae65641e73c5a5d1a507bfa67aa83`.
- Draft trước vòng kiểm tra ở `eaef49220bb39c19b8429f2e2cde310fd3224d3b`. Commit tooling `470637ac5ea72638387f2dd032ec5572ce45a4ee` kiểm pin trước khi import harness và lấy executable do lệnh build Cargo trả về. Checkout tích hợp thử ở `b0b6baf7cf6476f7c79f828d321a8d38d1c812a6`, tree `1005321016e711991fe1e12667678fa34fb1fc68`. Checkout này là detached worktree.
- Node Linux x64 v22.23.5, npm 10.9.9, Git checkout có commit pin, Cargo và rustc 1.100.1. `npm ci --no-audit --no-fund` cài 95 package từ cache mới với `@modelcontextprotocol/sdk@1.32.2` và `zod@4.6.7`. Cargo dùng `--locked` với `serde@1.0.229` và `serde_json@1.0.154`.
- Blob Git của `package-lock.json` là `7df84a3ad6a89f467da7235037b350e76ca06e22`. Blob `rust/decision-core/Cargo.lock` là `c5786594f467f2aac15c322d5bbae5901343754d`. Blob manifest, expected và replay lần lượt là `0146afe8350bafd571d9e109349e8beb0ab3231b`, `0076f64c04c1c7ae2b13ad578de31a84498c63d3` và `fef2740d4c4d7f60b1d2599656310e8cf507d159`.

| Kiểm tra trên checkout tích hợp | Pass | Fail | Skip |
| --- | ---: | ---: | ---: |
| `node test/harness/decision-parity/run.mjs pin` | 1 | 0 | 0 |
| `node test/harness/decision-parity/run.mjs check`, Node MCP và CLI | 11 | 0 | 0 |
| `npm test`, gồm 8 test harness #43 | 191 | 0 | 0 |
| `node rust/decision-core/tools/compare.mjs`, chạy từ ngoài checkout với Node riêng | 25 | 0 | 0 |
| Cùng phép so với `CARGO_BUILD_TARGET=x86_64-unknown-linux-gnu` và thư mục target mới | 25 | 0 | 0 |
| `cargo test --locked --manifest-path rust/decision-core/Cargo.toml` | 7 | 0 | 0 |

Cargo fmt và Clippy cũng qua. Trong mỗi lượt compare, cả 11 fixture gốc và 14 ca bổ sung đều được đối chiếu. Kết quả `unsupported` có kỳ vọng được tính là pass, gồm một ca XP trong nhóm gốc và các ca XP, roll, sell trong nhóm bổ sung.

Hai lỗi đã tái lập ở head cũ. Khi source có lỗi cú pháp, Node dừng ở import trước khi báo lệch pin. Khi chỉ rõ Cargo build target trong thư mục trống, build thành công nhưng script cũ tìm binary sai thư mục và thoát 1 với `ENOENT`. Nếu đã có binary ở thư mục mặc định, script cũ có thể chạy binary đó. Sau khi sửa, ba phép thử âm của compare đều thoát 1 như kỳ vọng. Thêm comment vào `src/engine/decide.js` hoặc thêm dòng sai cú pháp đều báo đúng SHA và đường dẫn lệch trước khi nạp harness. Git repo thiếu commit pin báo `Cannot verify Node source pin`. Lệnh `pin` của #43 cũng thoát 1 khi source lệch và trở lại 0 sau khi khôi phục.

Để tái lập, tạo worktree mới từ head #43 và áp các commit của draft đã kiểm tra. Dùng bản Node chính thức [v22.23.5](https://nodejs.org/dist/v22.23.5/SHASUMS256.txt) và đặt Node cùng Cargo trên `PATH`.

```sh
scratch=$(mktemp -d)
checkout="$scratch/checkout"
git worktree add --detach "$checkout" efa02c3ca73ecc6281b9372b8d39deb38894e93f
git -C "$checkout" cherry-pick -x \
  7300518944cecef170543f16524c51c71d5740d4 \
  eaef49220bb39c19b8429f2e2cde310fd3224d3b \
  470637ac5ea72638387f2dd032ec5572ce45a4ee
(cd "$checkout" && npm ci --cache "$scratch/npm-cache" --no-audit --no-fund)
(cd "$scratch" && CARGO_BUILD_TARGET=x86_64-unknown-linux-gnu \
  CARGO_TARGET_DIR="$scratch/target" node "$checkout/rust/decision-core/tools/compare.mjs")
```

Thử lệch pin trong worktree tạm và sạch vừa tạo, với `$checkout` như trên.

```sh
(
  cd "$checkout" || exit 1
  test -z "$(git status --porcelain)" || exit 1
  file=src/engine/decide.js
  trap 'git restore -- "$file"' EXIT
  printf '\nexport const =\n' >> "$file"
  code=0
  node rust/decision-core/tools/compare.mjs || code=$?
  test "$code" -eq 1
)
```

Compare chạy từ thư mục bất kỳ và cần Git history chứa SHA Node pin. Cài dependency Node trong checkout chứa harness để ESM resolve đúng các package của lockfile. Không có blocker tích hợp để review trên đầu #43 đã kiểm tra.

## Đối chiếu Node lịch sử từ stack Set 19

- Base tích hợp thử #56 `e234c265b60c82058dfcbdc4312980a90089f864`. Ref cục bộ `refs/codex/tft-44-set19-parity-proof` đứng tại `9cb5614e7fd447317a258b3cecd6e12620882685`, tree `db8199741425bffc57d27aa86739333419079a87`.
- Ref tạm xếp #43 và #51 tới `d503e534f83702cb5a77a47163e9e21e1f95e2c6), rồi #54 từ `08c9890c85c56be8371e66c68b720a7afb292a17` tới commit tooling `5646d77b25b3f64a4f4c5604ac34bbc44873ca56`. Đã đối chiếu diff của `test/harness/decision-parity` với #51 và của `src` cùng hai file npm với #56. Cả hai diff rỗng.
- Node checkout riêng đứng chính xác tại `013450a6d57ad766401660e6999fa92f99cceb42`. Comparator lấy source MCP, replay và lockfile từ commit đó, cài dependency offline trong thư mục tạm, rồi nạp nguyên harness, manifest và expected từ stack. Không cần `node_modules` ở stack hay Node checkout sau khi cache đã nạp.
- Node v22.23.5, npm 10.9.9, Cargo/Rust 1.100.1 trên Linux. Lockfile Node ghim blob `7df84a3ad6a89f467da7235037b350e76ca06e22`, với `zod@4.6.7` và `@modelcontextprotocol/sdk@1.32.2`. Replay ghim blob `fef2740d4c4d7f60b1d2599656310e8cf507d159`. Expected #51 giữ blob `0076f64c04c1c7ae2b13ad578de31a84498c63d3`. Cargo chạy `--locked` với blob lockfile `c5786594f467f2aac15c322d5bbae5901343754d`.

| Checkout và lệnh | Pass | Fail | Skip |
| --- | ---: | ---: | ---: |
| Stack tạm, `node rust/decision-core/tools/compare.mjs --node-checkout "$node_checkout"` | 25 | 0 | 0 |
| Stack tạm, `node test/harness/decision-parity/run.mjs pin` của #51 | 11 | 0 | 0 |
| Stack tạm, `cargo test --locked --manifest-path rust/decision-core/Cargo.toml` | 7 | 0 | 0 |
| Nhánh #54, comparator mặc định | 25 | 0 | 0 |
| Stack tạm, sáu ca âm kiểm exit và thông báo | 6 | 0 | 0 |

Cargo fmt và Clippy đều qua. Trong 25 ca có 11 fixture oracle MCP và 14 ca bổ sung. Các ca âm đều thoát 1 như kỳ vọng: chạy mặc định trên Set 19 báo lệch `src/data/rules.js` và `src/engine/decide.js`; truyền nhầm checkout Set 19 báo HEAD sai; repo thiếu commit pin báo đủ SHA; lockfile hoặc replay bị sửa trong checkout pin báo đúng đường dẫn; cache npm trống yêu cầu nạp lại từ lockfile ghim. Hai worktree sạch sau khi thử. Không có blocker.

### Dựng lại từ các ref Git đã lấy về

Chạy trong repo với Git, Node, npm, tar và Cargo trên `PATH`. Nạp cache từ checkout Node riêng một lần trước khi chạy offline.

```sh
scratch=$(mktemp -d)
stack="$scratch/set19"
node_checkout="$scratch/node-pin"
node_pin=013450a6d57ad766401660e6999fa92f99cceb42
set19_head=e234c265b60c82058dfcbdc4312980a90089f864
harness_head=d503e534f83702cb5a77a47163e9e21e1f95e2c6
port_base=58503312199ae65641e73c5a5d1a507bfa67aa83
compare_head=5646d77b25b3f64a4f4c5604ac34bbc44873ca56

git worktree add --detach "$stack" "$set19_head"
git -C "$stack" cherry-pick -x "$node_pin..$harness_head"
git -C "$stack" cherry-pick -x "$port_base..$compare_head"
git worktree add --detach "$node_checkout" "$node_pin"
export NPM_CONFIG_CACHE="$scratch/npm-cache"
(cd "$node_checkout" && npm ci --ignore-scripts --no-audit --no-fund)
(cd "$stack" && node test/harness/decision-parity/run.mjs pin)
node "$stack/rust/decision-core/tools/compare.mjs" --node-checkout "$node_checkout"
cargo test --locked --manifest-path "$stack/rust/decision-core/Cargo.toml"
```

Để kiểm bốn đường lỗi trực tiếp, chạy các lệnh dưới đây độc lập. Mỗi lệnh có kỳ vọng exit 1.

```sh
compare="$stack/rust/decision-core/tools/compare.mjs"
git init -q "$scratch/no-pin"
node "$compare"
node "$compare" --node-checkout "$stack"
node "$compare" --node-checkout "$scratch/no-pin"
NPM_CONFIG_CACHE="$scratch/empty-npm-cache" node "$compare" --node-checkout "$node_checkout"
```

Hai ca âm còn lại thêm một dòng trống vào `package-lock.json` hoặc `src/data/fixtures/replay-synthetic.json` trong worktree Node tạm, chạy compare với checkout đó, rồi khôi phục đúng file sau từng ca. Compare nêu file lệch và thoát trước khi cài npm hoặc build Rust.
