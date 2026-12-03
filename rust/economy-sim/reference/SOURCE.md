# Nguồn đối chiếu

- Nhánh đọc, không sửa: `codex/compute-queue`
- Commit: `c80d2fd18f2c2e29b865b39162267b3a9d4bca6c`
- File gốc: `scripts/economy-pilot/simulation.js`
- SHA-256 blob gốc: `df2ee814986f44a916817171ed395c73f6f4fab83be8b370f3b59ad0d032ca24`
- SHA-256 phần thân sau khi bỏ mọi dòng `import`: `e1de65412de077bf499d80252d4b04ebb704f9e5bfa8eced0fa6868c619854c0`

`reference/simulation.js` chỉ đổi hai đường import từ `../../src/...` sang `../../../src/...` để file nằm trong crate mà vẫn đọc `src/data/profile.js` và `src/engine/odds.js`. Hai file đó tại base `013450a6d57ad766401660e6999fa92f99cceb42` trùng blob với commit đối chiếu.

Commit `c80d2fd` chưa merge vào `master`. Crate này không gắn vào `scripts/economy-pilot/run.js`.
