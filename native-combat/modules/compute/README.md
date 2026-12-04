# A22 — local compute runner (PREP_ONLY)

Python 3.11+ standard library only. No remote operations, engine invocation, real game data, external dependencies or paid resources. A single trusted coordinator and sequential fake workers simulate leases. The pinned engine SHA is provenance, not an executed binary.

```sh
cd native-combat/modules/compute
python3 -m unittest discover -s tests -v
python3 runner.py
```

## Local contract

- `JobSpec` canonical sorted compact JSON SHA-256 identifies engine revision, synthetic patch, scenario SHA-256, half-open seed range, shard size, retry limit and fake-worker version. Seeds fit the pinned CLI's signed-64-bit seed parser; exclusive stop may equal 2**63. Local maximum 10,000 seeds; no real patch is accepted. Fake values depend on engine/patch/scenario/seed, not worker, attempt or shard size.
- `Queue.claim(worker, ttl)` returns a lease with job ID, shard index, worker, monotonically increasing per-shard attempt and expiration. `advance(now)` advances explicit fake integer time and expires at `now >= until`. `fail(lease)` or expiry retries until the attempt limit. `submit` validates the entire receipt checksum and exact ordered coverage before mutation. Identical accepted receipt is a no-op even after expiry; conflicting or stale receipts fail. Checksums detect corruption, not malicious forgery or incorrect calculations.
- `checkpoint` atomically replaces a checksum-sealed event history file (file fsync, no directory fsync guarantee). `resume` validates and replays it, preserving clock, attempts, accepted receipts and pending leases. Checkpoint explicitly after acknowledged mutations if durability is needed; no multi-process safety or real-time clock. A crash between checkpoints can lose state, and coordinators must not fork a checkpoint into concurrent queues.
- Aggregate is deterministic in seed order, independent of arrival and shard layout. `complete` means all results received, not all simulations completed: `completed` and `sim_timeouts` are separate. Failed or missing seeds cannot produce a final result hash (null, not zero). No actual game timeout or throughput measured.

## Existing Compute Queue compatibility

Read-only reference: `codex/compute-queue` at `c80d2fd18f2c2e29b865b39162267b3a9d4bca6c`, `compute-queue/README.md`, `CHATGPT.md`, `scripts/compute-queue/queue.py`, economy manifest/runner/job. Existing `from/to` indexes refer to scenario shards, **not seeds**. `queue_envelope`/`from_envelope` are pure local translations into the existing job + receipt field shape (`id/from/to/status/worker/attempt/lease_until/receipt_sha256`, `job/worker/attempt/summary/sha256`); local logical shard occupies [index,index+1). The full native seed range stays inside the receipt and fingerprint. Canonical compact summary is limited to 64 KiB. Existing economy-only `verify_summary` and `combine` reject the native schema, intentionally; no claim/submission/renewal was sent to that branch. Envelope export does not itself prove receipt acceptance: coordinator must call `submit` with the live lease. Integration needs a new approved native verifier/reducer and manifest, a transactional remote lease adapter with fencing/CAS and coordinator-owned clock, durable checkpointing, and a trusted engine runner with actual input/binary/config hashes. Do not write synthetic receipts to existing economy batches.

The demo uses two fake workers, accepts the second shard first, resumes from checkpoint, expires the first lease, retries and aggregates. Expected deterministic demo manifest and result:

```json
{"manifest":{"data_kind":"synthetic","engine_sha":"6536691da6d5f6b3810454b05938f1968756df29","max_attempts":2,"patch":"synthetic-v1","scenario_sha256":"fa4c585fde28d739ea677e7717097649f084708d05590b442138bf81c3ecb2b9","schema":"tft.native-compute.mock.v1","seed_start":10,"seed_stop":27,"shard_size":4,"worker":"sha256-fake-v1"},"job_id":"e6785cdb1b42fd5d8562b630c8f6b0a6dafb2aea4e2ab7d7e77b8a9346e09c8f","aggregate":{"accepted":17,"completed":15,"failed_shards":0,"missing":0,"result_sha256":"0a74c6407e1e8005cfc6a95a206d342bd2466358807b7cc000f70dc38e9ba010","sim_timeouts":2,"status":"complete"}}
```
