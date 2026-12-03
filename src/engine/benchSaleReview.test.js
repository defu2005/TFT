import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import test from "node:test"
import { replayRealtime } from "../replay/realtimeReplay.js"
import { reviewBenchSale } from "./benchSaleReview.js"

const sample = JSON.parse(readFileSync(new URL("../data/fixtures/vod-input-v1.example.json", import.meta.url)))
const observed = (value, evidence = "frame-60") => ({ status: "observed", value, evidence_ids: [evidence], reason: null })
const hidden = { status: "obscured", value: null, evidence_ids: [], reason: "covered" }
const config = {
  set: "19", patch: "19.1", dataKind: "synthetic", priorities: { carry: 5 },
  profile: { set: "19", base: {
    maxCost: 5, poolCopies: [0, 30, 25, 18, 10, 9], champsPerCost: [0, 13, 13, 13, 12, 8],
    shopOdds: [null, ...Array.from({ length: 7 }, () => [0.2, 0.4, 0.2, 0.15, 0.05])],
  }, patches: [{ version: "19.1" }] },
}

function reviewedSnapshot() {
  const input = structuredClone(sample)
  input.match.set = observed("19")
  input.match.patch = observed("19.1")
  const [snapshot] = input.snapshots
  const { self } = snapshot
  const unit = slot => ({
    track_id: `track-${slot}`,
    kind: observed("champion"),
    identity: observed({ id: `reserve-${slot}`, display_name: `Reserve ${slot}` }),
    stars: observed(1),
    items: observed([]),
    position: observed({ zone: "bench", slot }),
  })
  self.board = observed({ owner_id: observed("self"), enumeration: "complete", units: [] })
  self.bench = observed({ owner_id: observed("self"), enumeration: "complete", units: Array.from({ length: 9 }, (_, slot) => unit(slot)).reverse() })
  self.shop = [observed({
    kind: "champion",
    identity: observed({ id: "carry", display_name: "Carry" }),
    cost_tier: observed(1),
    price: observed(2),
  }), ...Array.from({ length: 4 }, () => observed({ kind: "empty" }))]
  input.evidence.push({ ...input.evidence[0], id: "sale-price-frame-60" })
  input.events = []
  const selected = self.bench.value.units.find(unit => unit.track_id === "track-3")
  const review = {
    snapshotId: snapshot.id, benchSlot: 3, trackId: "track-3", unitId: "reserve-3",
    expendable: true, sellValue: observed(1, "sale-price-frame-60"),
  }
  return { input, snapshot, self, review, selected }
}

test("offline review returns the exact approved bench slot and the engine's blocked purchase", () => {
  const { input, review } = reviewedSnapshot()
  const before = structuredClone(input)
  const candidate = reviewBenchSale(input, config, review)
  assert.equal(candidate.type, "candidate")
  assert.equal(candidate.action, "sell")
  assert.equal(candidate.benchSlot, 3)
  assert.equal(candidate.trackId, "track-3")
  assert.equal(candidate.unitId, "reserve-3")
  assert.equal(candidate.goldGain, 1)
  assert.equal(candidate.makesRoomFor, "carry")
  assert.deepEqual(candidate.evidenceIds, ["frame-60", "sale-price-frame-60"])
  assert.deepEqual(input, before)
})

test("normal VOD replay abstains with the same exact full bench but no sale-value contract", async () => {
  const { input } = reviewedSnapshot()
  const decisions = []
  await replayRealtime(input, config, entry => decisions.push(entry), { speed: 0 })
  assert.equal(decisions[0].type, "abstain")
  assert.equal(decisions[0].reason, "no_supported_action")
  assert.ok(decisions.every(entry => entry.action !== "sell"))
  assert.equal(reviewBenchSale(input, config).type, "abstain")
})

test("offline review rejects a mismatched slot, unit, track, or expendability review", () => {
  const { input, review } = reviewedSnapshot()
  for (const change of [{ benchSlot: 4 }, { unitId: "reserve-4" }, { trackId: "track-4" }, { expendable: false }]) {
    assert.equal(reviewBenchSale(input, config, { ...review, ...change }).type, "abstain")
  }
})

test("offline review rejects missing, inferred, reference-only, and future sale value", () => {
  const { input, review } = reviewedSnapshot()
  input.evidence.push({ id: "catalog", kind: "reference" })
  for (const sellValue of [undefined, observed(0), observed(1.5), observed(1, "catalog"), observed(1, "frame-61"),
    { ...observed(1), status: "inferred" }]) {
    assert.equal(reviewBenchSale(input, config, { ...review, sellValue }).type, "abstain")
  }
})

test("offline review abstains when the snapshot or its frame evidence is ambiguous", () => {
  const { input, snapshot, review } = reviewedSnapshot()
  input.snapshots.push(structuredClone(snapshot))
  assert.equal(reviewBenchSale(input, config, review).reason, "snapshot_unconfirmed")
  input.snapshots.pop()
  input.evidence.push(structuredClone(input.evidence.at(-1)))
  assert.equal(reviewBenchSale(input, config, review).reason, "evidence_unconfirmed")
})

test("offline review abstains when sale safety depends on unobserved or disputed roster facts", () => {
  for (const change of [
    ({ selected }) => { selected.identity = hidden },
    ({ selected }) => { selected.items = hidden },
    ({ selected }) => { selected.items = observed([observed({ id: "item", display_name: "Item" })]) },
    ({ selected }) => { selected.position = observed({ zone: "bench", slot: 3 }, "frame-61") },
    ({ selected }) => { selected.stars = observed(2) },
    ({ self }) => { self.bench.value.owner_id = observed("other") },
    ({ self }) => { self.bench.value.enumeration = "partial" },
    ({ self }) => { self.bench.value.units[0].position = observed({ zone: "bench", slot: 3 }) },
    ({ self }) => { self.bench.value.units[0].track_id = "track-3" },
    ({ self }) => { self.bench.value.units[0].identity = observed({ id: "reserve-3" }) },
    ({ self }) => { self.board = hidden },
    ({ snapshot }) => { snapshot.view = observed("scout") },
    ({ snapshot }) => { snapshot.phase = observed("combat") },
  ]) {
    const scenario = reviewedSnapshot()
    change(scenario)
    assert.equal(reviewBenchSale(scenario.input, config, scenario.review).type, "abstain")
  }
})

test("offline review requires the engine to choose a sale that frees space for an already affordable purchase", () => {
  for (const change of [
    ({ self }) => { self.bench.value.units.pop() },
    ({ self }) => { self.gold = observed(1) },
    ({ self }) => { self.shop[0].value.price = hidden },
    ({ self }) => { self.shop[1] = hidden },
    ({ self }) => { self.shop[0].value.identity = observed({ id: "reserve-3", display_name: "Reserve 3" }) },
    ({ self }) => {
      for (const unit of self.bench.value.units.slice(0, 2)) unit.identity = observed({ id: "carry", display_name: "Carry" })
    },
  ]) {
    const scenario = reviewedSnapshot()
    change(scenario)
    assert.equal(reviewBenchSale(scenario.input, config, scenario.review).type, "abstain")
  }
})

test("offline review does not sell a configured line or roll target even with explicit approval", () => {
  const { input, review } = reviewedSnapshot()
  assert.equal(reviewBenchSale(input, { ...config, priorities: { carry: 5, "reserve-3": 1 } }, review).type, "abstain")
  const rollContext = { [review.snapshotId]: { id: "reserve-3" } }
  assert.equal(reviewBenchSale(input, { ...config, rollContext }, review).type, "abstain")
})
