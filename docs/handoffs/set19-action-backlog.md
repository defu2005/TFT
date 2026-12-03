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
| Bench or board move | VOD v1 has observed unit positions and before/after move positions. Screenshot pilots can identify some bench vacancies. | Offline bench-to-board review checks exact occupied source, observed empty target and free capacity. Board-to-bench and bench reorder remain open. | Observe source and destination, board capacity, placement and occupancy, including occupied destinations and forced swaps. |
| Equip or craft | VOD v1 covers unequipped inventory and equipped items. Real VOD evidence shows B.F. Sword equipped to Vayne and two swords combined into Deathblade. A separate clip shows the client rejecting a dragged item during combat. [Item fixture](set19-item-inventory.md) | Offline review covers two B.F. Sword placements on Vayne in patch 19.1. Its positive cases use synthetic target and phase evidence. | Verify the complete same-frame input on a real independent clip, then add target and recipe coverage. |
| Select or reroll augment | VOD v1 has active augments and reveal, reroll and selection events. The optional offer contract now holds three choices and independent reroll availability. [Verified VOD offer fixture](set19-augment-offers.md) | Offline candidate enumeration now checks visible offers and unused reroll buttons. Candidate ranking and realtime advice remain pending. An augment view fails the self-planning guard for sale. | Capture the exact current choices, reroll availability and choice changes. |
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

## Đưa quân từ bench lên bàn

`reviewBenchPlacement(input, review)` trong `src/engine/benchPlacementReview.js` tạo một ứng viên offline khi một mốc VOD self-planning đã được kiểm. Review xác định chính xác snapshot, ô bench 0–8, track và danh tính quân. `capacity` chứa `{used, limit}` và `emptyTarget` chứa `{zone: "board", row, col}`. Hai trường phải có trạng thái `observed` cùng chứng cứ frame/PTS của snapshot. Dữ kiện sức chứa lấy từ màn hình; cấp người chơi không được dùng để suy ra số chỗ trống. Bộ kiểm chặn ô đích có quân, track đã xuất hiện trên bàn, cửa sổ không ở bàn mình hoặc thiếu chứng cứ. Tọa độ đích dùng quy ước của snapshot đầu vào.

Ca thật Bard cho thấy slot bench 2 tại frame 135 và ô pilot `(1,1)` ở frame 285, cùng chủ sân và round 4-7. Nhãn xác nhận ô đích trống trước và ô nguồn trống sau. Hai ảnh cách nhau 2,5 giây với một lượt đổi góc nhìn xen giữa. Bộ chấm ghi `visualPlacement` riêng, giữ `scoutMove` và gợi ý xếp cờ ở 0. Đây là quan sát bàn đối thủ. Phép thử ứng viên trên bàn mình dùng fixture dựng, còn việc quyết định nên đưa quân nào lên bàn cần chiến thuật và đầu vào bổ sung. [Nhãn và ảnh đã khóa](../validation/set19-scout-holdout/real-move-validation.md)

```sh
node --test src/engine/benchPlacementReview.test.js docs/validation/set19-scout-holdout/score.test.mjs
```
