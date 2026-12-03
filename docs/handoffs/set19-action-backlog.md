# Set 19 action coverage

Branch `codex/set19-action-backlog` starts at `1a8c1ce`. This work covers the first offline slice of task 17, a reviewed bench sale that would free room for an affordable shop purchase.

## Reviewed bench sales

Call `reviewBenchSale(input, config, review)` from `src/engine/benchSaleReview.js` with a validated `tft.vod.input.v1` document and a Set 19 replay config. Supply one review for one snapshot. For example, the synthetic test uses this review:

```js
{
  snapshotId: "snapshot-60",
  benchSlot: 3,
  trackId: "track-3",
  unitId: "reserve-3",
  expendable: true,
  sellValue: {
    status: "observed",
    value: 1,
    evidence_ids: ["sale-price-frame-60"],
    reason: null,
  },
}
```

The bench slot is zero-based. Use the VOD's exact observed slot, track ID and unit ID. The reviewer must explicitly clear the unit for sale and transcribe the displayed pre-action sale value. Put that value in the review using a frame evidence ID whose frame and source PTS match the snapshot. A crop or image reference shows the evidence to the reviewer. The adapter validates the label's status and frame correspondence and relies on the reviewer for the pixel reading. A later sale event or a tier-based estimate cannot supply the value.

The adapter requires self-view planning, observed economy, an identified shop, and complete self board and bench rosters at the snapshot. It requires a full nine-slot bench and limits approval to a one-star unit with an observed empty item list, no duplicate in the owned roster, and no configured line or roll target protection. It calls the existing `decide()` rules for the blocked purchase and exact bench sale. A vacancy, immediate upgrade, unaffordable purchase, or competing directly legal buy leaves no sale candidate. The result is a candidate for review and names the shop unit it makes room for. The review covers the sale step only. Buy, roll, and XP can be reassessed after a new frame.

## Action coverage

| Action | Evidence available at `1a8c1ce` | Current decision coverage | Needed before a wider pilot |
| --- | --- | --- | --- |
| Sell bench unit | VOD v1 has observed owner, unit, stars, equipped items, bench position and sale events. Per-unit pre-action sale value is absent from the snapshot schema. | Offline candidate with review and same-frame value, via the existing engine. Normal Set 19 VOD replay still abstains when a full bench blocks the purchase. | Label an independent full-bench, self-planning clip with exact sale value and safe sale and abstention cases. Establish how the normal source supplies the value and how a sale or view change invalidates the candidate. |
| Bench or board move | VOD v1 has observed unit positions and before/after move positions. Screenshot pilots can identify some bench vacancies. | Sell covers making bench space for a buy. A bench-to-board, board-to-bench, or bench reorder action has no engine candidate. | Observe source and destination, board capacity, placement and occupancy, including occupied destinations and forced swaps. |
| Equip or craft | VOD v1 has equipped-item observations and equip/craft events. The snapshot has no inventory of unequipped items or craft choices. | No engine candidate. An equipped or unreadable item list blocks the reviewed sale. | Observe item inventory, legal recipes and target item slots. Label already-equipped, invalid target and obscured cases. |
| Select or reroll augment | VOD v1 has active augments and reveal, reroll and selection events. An actionable offer set and current reroll availability are absent from snapshot state. | No engine candidate. An augment view fails the self-planning guard for sale. | Capture the exact current choices, reroll availability and choice changes. |
| Scout or reposition from scouting | VOD v1 has scout transitions and opponent rosters. The existing scout cache keeps owner, calibration and time, and gates positional advice on complete boards. | Scope belongs to the separate scout workstream. The two-owner replay recorded no move and no positioning suggestion on partial boards. | Verified full-board holdouts remain necessary for broader positioning and any proactive scout choice. See [the two-owner replay handoff](set19-scout-two-owner-replay.md). |

Across the seven committed VOD `src/data/fixtures/set19-*/input.json` documents, 74 snapshots include three complete self bench rosters and zero nine-unit benches. These fixture counts describe the checked-in evidence. The tested positive sale uses a synthetic full roster, so there is no real-VOD sale acceptance result.

## Reproduction

```sh
node --test src/engine/benchSaleReview.test.js
npm test
npm run bench
```

The targeted tests exercise the existing engine through the review path and the public VOD replay with the same synthetic board and bench. The replay fixture confirms abstention with a full, identified bench under the current VOD contract. Additional cases cover absent or stale evidence, owner and slot conflicts, protected units, vacancies, affordability, unknown shop state and purchases that can merge directly.

The branch passed 8 targeted cases and all 275 Node tests. The existing synthetic engine benchmark completed 200,000 decisions. It does not measure the offline observation adapter or replay performance.
