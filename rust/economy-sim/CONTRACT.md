# Hợp đồng: tft.economy-kernel.v1

- Bên sinh: crate `rust/economy-sim` trên nhánh của ticket #21.
- Nguồn hành vi: `scripts/economy-pilot/simulation.js` tại `c80d2fd18f2c2e29b865b39162267b3a9d4bca6c` (`codex/compute-queue`, chưa merge). `src/data/profile.js` và `src/engine/odds.js` trùng base `013450a6d57ad766401660e6999fa92f99cceb42`.
- Dữ liệu: synthetic. Không phải ván TFT thật, không có nhãn tay.

## Lệnh

```sh
cargo run --release --manifest-path rust/economy-sim/Cargo.toml -- batch
economy-sim check --input batch.json
```

Mặc định, không đổi theo kết quả đo: `--seed 20261201`, id `[0, 1000)`, `--trials 16`, `--threads 1`, `--reserve 30`, `--scenario-reserve` bằng reserve. CLI từ chối `--threads` khác 1.

## Tài liệu JSON

Một dòng JSON, khóa theo thứ tự: `schema`, `referenceCommit`, `seed`, `from`, `to`, `trials`, `threads`, `profile`, `rowsSha256`, `rows`.

`rowsSha256` là SHA-256 của `JSON.stringify(rows)` không khoảng trắng. Mỗi row là kết quả `runScenario`: `scenario`, `arms` (`hold`, `roll`, `level_then_roll`), `pairedHit` (`roll_vs_hold`, `level_vs_roll`).

Trường nguyên của một arm: `hit`, `copies`, `gold`, `interest`, `level`, `refreshes`. Đây là tổng theo trial, không phải trung bình. `hit` của mỗi trial là 0 hoặc 1.

`profile` chỉ ghi các núm: `label`, `reserve`, `scenarioReserve`, `refreshCost`, `xpPerBuy`, `xpCost`, `shopSize`. Odds và pool nằm trong mã, cùng bảng mặc định của repo.

## Sai số, khóa trước khi đo

| Phần | Sai số |
|---|---|
| Hành động và mọi trường nguyên (`hit`, `copies`, `gold`, `interest`, `level`, `refreshes`, gain/loss, scenario) | bằng nhau từng số, sai số 0 |
| Lần rút RNG so với `k / 2^32` | sai số tuyệt đối 0 |
| Bản thập phân của lần rút khi đi qua JSON | trần `2^-52`. Không nằm trong tài liệu batch |

Trên fixture, lỗi kernel so với `k / 2^32` là 0. Lỗi tuyệt đối lớn nhất của bản JSON thập phân, đo trước các lượt tính giờ, là `1.1102230246251565e-16`.

## Có trong vòng lặp

- Shop mở đầu: mua `currentTargets` trước mọi refresh. `hold` có `refreshes = 0`.
- Cạn pool: `depleted` với `need = 1` (id 96 ở seed 17) cho `available = 0`. `countTargets` không trả nhiều hơn số bản còn.
- Pool tranh chấp: `contested` (id 48).
- Reserve: `reserve` chặn mua và refresh. `scenarioReserve` chỉ ảnh hưởng vàng lúc sinh scenario. Hai profile cùng `scenarioReserve` ra cùng scenario.

## Không có trong vòng lặp

`freeRolls` không tồn tại. Hồ sơ mặc định không có refresh giá 0. Mỗi refresh trừ `refreshCost` (2). Fixture không bịa lượt roll miễn phí.

Ba arm là `hold`, `roll`, `level_then_roll`. Mỗi arm của một trial có RNG riêng, cùng `(seed, id, trial)`. Trong một shop, mỗi ô rút tier rồi mới rút bản.

`level_then_roll` ném `level action is not affordable within reserve` khi XP phá reserve. Scenario do `makeScenario` sinh được dựng để đủ vàng lên cấp.
