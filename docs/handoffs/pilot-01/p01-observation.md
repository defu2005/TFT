# P01 · Đối chiếu hợp đồng observation

- Trạng thái: hoàn tất đối chiếu. Nhánh kết quả `codex/pilot-01-p01-observation`.
- Claim `refs/heads/claims/pilot-01/P01` tại `74d8881ee71d3889e5a504a2d2828ebfbb60baa9`.
- Commit triển khai là commit chứa báo cáo trên nhánh kết quả. Lấy SHA bằng `git log -1 --format=%H -- docs/handoffs/pilot-01/p01-observation.md`.

## Revision và đường đi của dữ liệu

Trong các bảng, ký hiệu trước dấu `:` là revision Git cố định. Các đường dẫn và tên hàm chỉ vị trí sinh hoặc đọc dữ liệu.

| Ký hiệu | Revision đã đọc | Đường đi |
|---|---|---|
| M | `013450a6d57ad766401660e6999fa92f99cceb42` · base `master` | `scripts/hud-reader.py` / `scripts/hud_ocr.py` → `src/ingest/standaloneSource.js` → `src/engine/decide.js`. Đường capture riêng: `src/ingest/capture.js` → `src/ingest/sources.js` → `src/ingest/liveClient.js`. |
| F | `c0da89ed6921d2607dd5e20fbe58409bea2fa655` · `codex/data-first-foundation` | Producer V1 trong cây này là ví dụ hợp đồng và fixture test. `docs/agents/contracts/game-observation-v1.md` và `src/ingest/observations.test.js` → validator/audit/adapter trong `src/ingest/observations.js`, qua `scripts/audit-observations.js` hoặc `src/ingest/sources.js#replaySource`. |
| H | `2f28c6831a2da765a17715e1ebeee6c101e14414` · `codex/data-first-hud-telemetry` | `scripts/hud-reader.py` / `scripts/hud_ocr.py` → log OCR → `src/ingest/hudEvidence.js#replayHudEvidence` → snapshot V1 → `src/ingest/observations.js`. CLI `scripts/replay-hud-evidence.js`. |
| O | `c8ad01c389b2a30915b39fda29d932b233836aa0` · `codex/offline-decision-evidence` | `src/ingest/hudEvidence.js` và `src/ingest/alignedHudArchive.js` → snapshot/delta → `src/ingest/observationTimeline.js` → `src/ingest/offlineDecisionReplay.js` → engine nếu qua cổng. CLI `scripts/replay-observation-timeline.js` và `scripts/replay-offline-decisions.js`. |

## Bảng đối chiếu trường

Với F/H/O, snapshot `tft.observation.v1` bắt buộc có `gold, level, hp, stage, shop` trong `fields`. `round, xp, phase` là tùy chọn. Mỗi trường có `{status,value}`. `observed` và `estimated` mang giá trị đúng kiểu, chỉ `observed` qua cổng. `unknown` và `conflict` mang `null`; H/O thêm `stale` và `unsupported`, cũng mang `null`. Trường bắt buộc vắng làm snapshot lỗi. O cho phép delta có ít nhất một trường và cùng quy tắc kiểu; omission giữ bản đọc trước của stream, kể cả tuổi gốc. `unknown` tường minh thay thế bản đọc trước của stream đó. Xem F/H/O:`src/ingest/observations.js#validateObservation`, O:`src/ingest/observations.js#validateObservationDelta` và O:`src/ingest/observationTimeline.js#observationTimeline`.

| Trường và đơn vị | Bên sinh ở M | Bên sinh ở H/O | Bên đọc và điểm tương thích |
|---|---|---|---|
| `gold`, số nguyên ≥ 0, đơn vị vàng | OCR `gold` hoặc `null`; `standaloneSource` giữ `null` và cờ thiếu. Capture live thử `activePlayer.currentGold/gold`, còn đường dẫn TFT chưa được xác minh. | HUD 2 dùng `gold` khi `hudDetected`; numeric dùng `numericFields.gold`; archive Nifty dùng sự kiện `gold`. OCR thiếu hoặc không đồng thuận → `unknown/null`. | F/H/O:`observations.js#assessObservation` giữ vàng 0. Cùng đơn vị; chuyển giá trị M sang wrapper cần giữ cờ thiếu và provenance. Nguồn M: `scripts/hud_ocr.py`, `src/ingest/standaloneSource.js#read`, `src/ingest/liveClient.js#toState`. |
| `level`, số nguyên > 0, cấp người chơi | HUD `level` hoặc `null`; `standaloneSource` giữ thiếu. Live thử `activePlayer.level/xp.level`. | HUD 2, numeric `numericFields.level` và sự kiện Nifty `level` dùng cùng đơn vị. | F/H/O:`src/ingest/observations.js` đòi số nguyên dương. O:`src/ingest/offlineDecisionReplay.js` còn kiểm bảng odds có hàng cho cấp đó. Nguồn M như `gold`; nguồn H/O `src/ingest/hudEvidence.js#decodeHud`, O:`src/ingest/alignedHudArchive.js#eventFields`. |
| `hp`, số nguyên ≥ 0, điểm máu | `standaloneSource` đọc `statsBlock.players[].health`; thiếu người chơi/HP có thể xuất `100` kèm `missing`. Live đọc hai đường dẫn dự đoán và có fallback `100` khi vắng. | HUD 2 xuất `unsupported/null`; numeric có `numericFields.hp`. O: nhãn tay chỉ `observed` khi HP khớp hàng rail đã định danh, `estimated` khi có số nhưng thiếu đối chiếu, `conflict/null` khi lệch, `unknown/null` khi nhãn HP null. | F/H/O validator giữ HP 0. Chép HP fallback M thành `observed` làm sai bằng chứng. M:`src/ingest/{standaloneSource,liveClient}.js` → M:`src/engine/decide.js`; H/O:`src/ingest/hudEvidence.js` và O:`src/ingest/alignedHudArchive.js#manualHpRecords` → O:`src/ingest/observationTimeline.js#resolveField`. |
| `stage`, `round`, số nguyên > 0, chỉ số stage và vòng trong stage | Standalone ước lượng stage từ `gameLengthSeconds` và trả 1 khi không có thời lượng; live tách đầu chuỗi `round/stage`. State này không có round riêng. | HUD 2 xuất cả hai `unsupported/null`. Numeric tách cùng token `S-R`, hai bên cùng null khi thiếu; Nifty cũng tách token theo cặp, null thu hồi cả hai. | F/H/O: `stage` bắt buộc, `round` tùy chọn; validator chung kiểm độc lập, cặp null/giá trị được kiểm ở decoder numeric. O đòi thêm round observed và stage trong bảng luật. M:`src/ingest/standaloneSource.js#computeStage`, `src/ingest/liveClient.js#stageNumber`; H/O:`scripts/hud_ocr.py`, `src/ingest/hudEvidence.js#decodeHud`; O:`src/ingest/alignedHudArchive.js#eventFields` và `src/ingest/offlineDecisionReplay.js`. |
| `xp`, `{current,needed}`, điểm XP nguyên; `needed > 0`, `0 ≤ current ≤ needed` | Hai adapter state trên M không sinh cặp này. | Numeric tách `current/needed`; Nifty đổi cặp số thành object; HUD 2 xuất `unsupported/null`. `needed` là tổng ngưỡng lên cấp. | F/H/O:`src/ingest/observations.js#validValue`; adapter replay và O:`src/ingest/offlineDecisionReplay.js#stateForEngine` chuyển thành `xp` và `xpToNext=needed`. Thiếu XP làm O abstain. Cần giữ tổng ngưỡng khi nối consumer tương lai. Nguồn H/O `scripts/hud_ocr.py`, `src/ingest/hudEvidence.js`; O:`src/ingest/alignedHudArchive.js#eventFields`. |
| `phase`, enum `planning/combat/carousel/other` | Hai adapter state M không sinh trường này. | H/O:`src/ingest/hudEvidence.js` và O:`src/ingest/alignedHudArchive.js` chưa phát phase. Fixture O phát thử `planning`. | F/H/O:`src/ingest/observations.js#validValue` cho phép vắng; O:`src/ingest/observationTimeline.js` trả unknown khi chưa có bản đọc, `src/ingest/offlineDecisionReplay.js` chỉ chạy khi phase observed là planning. Producer fixture O:`src/ingest/offlineDecisionReplay.test.js`. |
| `shop`, 5 slot theo thứ tự; `kind`, `id`, `cost`, `price` | OCR phát `shopSlots` và `shopOptions` theo vị trí 1–5; tier `cost` từ catalog, `price` từ OCR. Standalone dùng `shopSlots` khi vàng đã biết, trả `null` ở slot chưa đọc và giữ chỉ số 0–4 trong `shopUnknownSlots` nếu còn slot dùng được. Live chuẩn hóa thành mảng tướng/null, có thể để thiếu `price`; engine chỉ fallback `cost` khi `price === undefined`. | HUD 2 dùng `kind: champion/offer/unknown`; slot OCR null là unknown, mọi slot unknown cho `shop:unknown/null`. Numeric cho `shop:unsupported/null`. Champion giữ ID, `cost:null` vì tier catalog có provenance riêng, `price` là số nguyên vàng ≥ 0 hoặc null. Audit catalog O chỉ báo candidate, không điền tier. | F/H/O chấp nhận thêm `kind:empty` khi biết ô trống. `cost` là tier nguyên dương hoặc null, `price` là vàng nguyên không âm hoặc null. Thiếu giá/tier hoặc slot unknown chặn economy readiness; offer có giá có thể qua shape nhưng bị chặn ở legacy replay và decision. Null OCR, null engine và empty là ba nghĩa cần adapter. M:`scripts/hud_ocr.py` → `src/ingest/{standaloneSource,liveClient}.js` → `src/engine/decide.js`; H/O:`src/ingest/hudEvidence.js#decodeHud`; O:`src/ingest/hudShopKnowledge.js`, `src/ingest/offlineDecisionReplay.js`. |
| `matchId`, `label`, `source.*`, `sequence` | Raw HUD có `source` (chế độ) và `frame`, raw capture có `ts,payload`; không có đủ envelope V1. | Manifest cung cấp định danh giả danh `matchId`, `streamId` và label `real/synthetic`. HUD dùng `frame` làm sequence và bộ giải mã làm `source.version`; `evidenceId=sha256:<log>:<frame>`. Nifty và nhãn tay dùng chỉ số dòng 0-based cho sequence, dòng 1-based trong evidence ID. | F/H/O:`src/ingest/observations.js#auditObservations` yêu cầu token cho định danh, sequence nguyên an toàn ≥ 0 tăng nghiêm ngặt mỗi match/stream, không trộn label cùng match; fixture phải synthetic. Clock, kind, version nhất quán trong stream; O kiểm thêm schema. Label real là khai báo. M:`scripts/hud-reader.py`, `src/ingest/capture.js`; H/O:`src/ingest/hudEvidence.js#decodeHud`; O:`src/ingest/alignedHudArchive.js`. |
| Timestamp và gốc đồng hồ | HUD `capturedAtMs` là Unix ms lúc bắt đầu capture; standalone so tuổi 0–2.000 ms. `mediaTimeMs` của video là chỉ số mẫu × chu kỳ, làm tròn đến 2 chữ số ms; window là null. Capture API `ts` ISO UTC bị `captureSource` bỏ khi đọc payload. Snapshot có `gameLengthSeconds` theo giây. | H/O xuất `timeBasis:media`, `timeMs=mediaOriginMs+mediaTimeMs`, yêu cầu cả offset và kết quả là ms nguyên an toàn. O archive trừ `sourceStartMs`, chuyển `t_file_s` của Nifty/nhãn tay từ giây theo lưới 100 ms và gắn `timeBasis:match` cho trục clip đã căn. | F chỉ nhận `utc/match`, H/O thêm `media`. `timeMs` không âm, không giảm trong stream. O timeline nhiều stream cần cùng clock `match` và xác nhận căn trục; trục clip hiện có gốc đầu đoạn cắt. Decision ghép context đúng `timeBasis` và `timeMs`. M:`scripts/hud-reader.py#sample`, `src/ingest/{capture,sources,standaloneSource}.js`; H/O:`src/ingest/hudEvidence.js#decodeHud`; O:`src/ingest/{alignedHudArchive,observationTimeline,offlineDecisionReplay}.js`. |
| `set`, `patch`, token string hoặc null, bắt buộc có key | HUD 2 `set:18` kiểu số là ràng buộc collector. Engine M dùng profile riêng; nhãn patch profile có cú pháp số phân cách dấu chấm. | H/O HUD 2 kiểm raw `18` và đọc manifest `"18"`. Numeric có thể để set/patch null; patch từ manifest. O delta phụ trợ khai `patch:null`, dùng set từ HUD. Catalog audit O xuất `declaredPatch` và `catalogPatchVerified:false`. | F/H/O audit từ chối hai giá trị non-null khác nhau trong cùng match. O timeline chỉ dùng metadata non-null từ lúc xuất hiện. Shape-ready chỉ kiểm có token; O decision khóa chính xác set/patch/label giữa timeline và knowledge, thêm context cùng định danh và `patchEvidenceId`, rồi dùng parser profile số. M:`scripts/hud-reader.py`, `src/data/profileFile.js#parseVersion`; H/O:`src/ingest/hudEvidence.js#readIndex`; O:`src/ingest/{observations,observationTimeline,hudShopKnowledge,offlineDecisionReplay}.js`. |

Đường replay M đọc state trực tiếp và lặp cuối file. F/H/O vẫn hỗ trợ đường đó, đồng thời nhận wrapper `tft.observation.replay.v1` cho snapshot V1 qua `replaySource`. Wrapper mới cần một match/stream/label/set/patch, qua cổng economy và chỉ có champion/empty. Reader giữ timestamp/provenance trong `state.observation` và báo hết dữ liệu ở cuối. Timeline O xuất schema riêng `tft.observation.timeline.v1`, với evidence theo trường và tuổi tối đa. Context decision cung cấp board, bench, free rolls, target, priority và số bản bị đối thủ giữ cho từng ô; các trường này nằm ngoài Observation V1. Nguồn: M/F/H/O:`src/ingest/sources.js`, F/H/O:`src/ingest/observations.js#observationReplaySource`, O:`src/ingest/{observationTimeline,offlineDecisionReplay}.js`.

## Xung đột cần xử lý và phần tương thích

1. **Cùng schema V1, lệch tập giá trị giữa F và H/O.** F từ chối riêng từng trường hợp `timeBasis:"media"`, `status:"stale"` và `status:"unsupported"`. H/O đọc được snapshot F và các mở rộng này. Cần triển khai reader H trở lên trước hoặc đồng thời với producer HUD. Delta O có schema riêng: audit mặc định, CLI audit và legacy replay đều từ chối; timeline bật `allowDeltas` và cấm trộn snapshot/delta trong một stream. Nguồn: F/H/O:`src/ingest/observations.js`, O:`scripts/audit-observations.js`.
2. **Clock có cùng đơn vị vẫn có thể khác gốc hoặc độ phân giải.** Raw video M có thể phát ms lẻ (ví dụ 3 mẫu/giây); decoder H/O từ chối. Với profile báo cáo có thể chọn lưới ms nguyên; nếu phải hỗ trợ ms lẻ hoặc PTS nguồn cần quy tắc chuyển đổi và bằng chứng ánh xạ. Archive O chỉ căn các nguồn cùng đoạn cắt. Ghép context theo giờ capture UTC, mốc VOD tuyệt đối hoặc thời gian từ đầu trận có thể sai dù số ms trùng. Nguồn: M:`scripts/hud-reader.py#sample`; H/O:`src/ingest/hudEvidence.js#decodeHud`; O:`src/ingest/{alignedHudArchive,offlineDecisionReplay}.js`.
3. **Patch hợp lệ về hình dạng có thể lỗi khi dựng profile.** Token như `client:18.7` qua validator và shape-readiness nhưng không qua parser profile số. Audit so chuỗi chính xác, nên hai nhãn khác namespace gây conflict ngay cả khi nói về cùng một build. Cần bảng đối chiếu nhãn Riot/client/profile kèm nguồn xác minh. `verified` và `patchEvidenceId` là khai báo của bundle/context; cổng kiểm kiểu và đối chiếu danh tính, còn việc xác minh chứng cứ patch thuộc người chuẩn bị dữ liệu. Nguồn: F/H/O:`src/ingest/observations.js`; M/O:`src/data/profileFile.js`; O:`src/ingest/offlineDecisionReplay.js`.
4. **Khác nghĩa giữa giá trị runtime và bằng chứng quan sát.** Vàng, cấp, HP, stage, round dùng chung đơn vị khi có bản đọc trực tiếp. Fallback HP/stage ở M, slot null của OCR và giá suy ra từ tier không thể nâng thành observed/empty. H/O giữ được trạng thái thiếu, tách giá và tier. Thiếu tier, giá, phase và context là thiếu bằng chứng cho decision, dù record vẫn hợp lệ. Nguồn: M:`src/ingest/{standaloneSource,liveClient}.js`, `src/engine/decide.js`; H/O:`src/ingest/hudEvidence.js`; O:`src/ingest/offlineDecisionReplay.js`.
5. **Omission của trường tùy chọn trong snapshot O cần chốt.** Hợp đồng viết rõ carry-forward cho delta. Timeline triển khai cập nhật theo các key hiện diện cho cả hai schema, nên `round/xp/phase` vắng ở snapshot kế tiếp vẫn giữ bản đọc cũ đến hết tuổi. Đã tái lập với round. Nếu producer snapshot dùng omission để báo thu hồi, phải phát `unknown/null` tường minh với reader hiện tại; cần quyết định và test hồi quy trước khi có producer snapshot dựa vào nghĩa đó. Nguồn: O:`docs/agents/contracts/game-observation-v1.md`, `src/ingest/observationTimeline.js#observationTimeline`.

## Thứ tự tích hợp đề xuất

1. Dùng phần nền trong lịch sử H (`68cf7cb`) một lần. `git diff --exit-code c0da89e 68cf7cb` xác nhận hai cây giống nhau dù hai commit khác SHA. Merge-base F/H là M. Tích hợp chuỗi H theo thứ tự foundation → validator và adapter HUD → numeric HUD. Nếu review riêng từng chặng, đưa reader mở rộng vào trước khi phát log `media` cho consumer. Giữ kiểm thử replay fixture cũ và kiểm giá 0/unknown/offer.
2. Review phần tăng thêm của O trên H. H là ancestor của O. Thêm timeline/delta và audit căn trục trước khi đưa vào decision. Giữ quy tắc một schema mỗi stream, chốt omission snapshot và cách xử lý timestamp lẻ, rồi chạy lại các fixture căn trục, stale và conflict. Cả H và O hiện có đủ mã để review offline theo trình tự này.
3. Giữ decision ở chế độ abstain với dữ liệu thật cho tới khi có đối chiếu patch/profile, nhãn phase, shop đủ ID/tier/giá hoặc empty có bằng chứng, và context đúng mốc. Còn thiếu nguồn xác minh namespace patch, provenance cấp thuộc tính khi hợp nhất tier catalog với giá OCR, bằng chứng cho slot trống và nguồn phase/context. `src/ingest/hudShopKnowledge.js` chỉ audit catalog; handoff O ghi hai archive còn thiếu patch xác minh, phase và context, kèm thiếu HP/cấp theo clip. [Handoff cổng decision tại O](https://github.com/defu2005/TFT/blob/c8ad01c389b2a30915b39fda29d932b233836aa0/docs/handoffs/codex-offline-decision-evidence.md)

## Kiểm chứng và tái lập

Node `v24.22.3`, npm `11.19.1`. Test Node dưới đây dùng fixture trong repo. Không có test skip trong các lượt đã chạy. OCR Python, mô phỏng và đánh giá VOD thật ngoài phép kiểm hợp đồng tài liệu này. Không tính độ chính xác OCR hay decision.

| Revision | Lệnh từ gốc revision | Kết quả |
|---|---|---|
| M | `npm ci --cache /tmp/tft-p01-npm-cache && npm test` | 182 đạt, 0 lỗi, 0 skip. Lần đầu npm mặc định lỗi `ENOENT` ở cache home; chạy lại thành công với cache chỉ định trong vùng ghi được. |
| F | `node --test src/ingest/observations.test.js` | 11 đạt, 0 lỗi, 0 skip. |
| H | `node --test src/ingest/{observations,hudEvidence}.test.js` | 17 đạt, 0 lỗi, 0 skip. |
| O | `node --test src/ingest/{observations,hudEvidence,alignedHudArchive,observationTimeline,offlineDecisionReplay}.test.js` | 27 đạt, 0 lỗi, 0 skip. |

Để kiểm lại kết luận về hợp đồng, đặt ba checkout F/H/O cạnh nhau dưới tên `data-first-foundation`, `data-first-hud-telemetry`, `offline-decision-evidence`. Từ thư mục cha, chạy phép đối chiếu với một snapshot tổng hợp, ba biến thể và một delta. Kết quả mong đợi lần lượt là `111, 011, 011, 011, 000` theo thứ tự F/H/O; các assert sau đó kiểm delta opt-in, cấm trộn schema, carry-forward ở snapshot và cú pháp patch profile.

```bash
node --input-type=module <<'JS'
import assert from 'node:assert/strict'
const [f, h, o] = await Promise.all(
  ['data-first-foundation', 'data-first-hud-telemetry', 'offline-decision-evidence']
    .map(name => import(`./${name}/src/ingest/observations.js`))
)
const { observationTimeline } = await import('./offline-decision-evidence/src/ingest/observationTimeline.js')
const { parseVersion } = await import('./offline-decision-evidence/src/data/profileFile.js')
const observed = value => ({ status: 'observed', value })
const fields = {
  gold: observed(0), hp: observed(0), level: observed(7), stage: observed(3),
  shop: observed(Array.from({ length: 5 }, () => ({ kind: 'empty' })))
}
const snapshot = {
  schema: 'tft.observation.v1', matchId: 'probe', label: 'synthetic', set: '18',
  patch: '18.7', timeBasis: 'match', timeMs: 0, sequence: 0, fields,
  source: { kind: 'fixture', streamId: 'probe', version: 'probe', evidenceId: 'row-0' }
}
const delta = { ...snapshot, schema: 'tft.observation.delta.v1', fields: { gold: observed(0) } }
const cases = [
  [snapshot, '111'],
  [{ ...snapshot, timeBasis: 'media' }, '011'],
  ...['unsupported', 'stale'].map(status => [
    { ...snapshot, fields: { ...fields, shop: { status, value: null } } }, '011'
  ]),
  [delta, '000']
]
for (const [record, expected] of cases) {
  const actual = [f, h, o].map(module => {
    try {
      module.auditObservations([record])
      return '1'
    } catch {
      return '0'
    }
  }).join('')
  assert.equal(actual, expected)
  console.log(actual)
}
assert.equal(o.auditObservations([delta], { allowDeltas: true }).groups.synthetic.records, 1)
assert.throws(() => o.auditObservations(
  [snapshot, { ...delta, timeMs: 1, sequence: 1 }], { allowDeltas: true }
), /inconsistent stream/)
const timeline = [...observationTimeline([
  { ...snapshot, fields: { ...fields, round: observed(2) } },
  { ...snapshot, timeMs: 1, sequence: 1 }
], { maxAgeMs: 10 })]
assert.equal(timeline.at(-1).fields.round.value, 2)
assert.equal(o.assessObservation({ ...snapshot, patch: 'client:18.7' }).economyShapeReady, true)
assert.throws(() => parseVersion('client:18.7'), /phiên bản không hợp lệ/)
JS
```

Đối chiếu lịch sử bằng `git merge-base c0da89e 2f28c68`, `git diff --exit-code c0da89e 68cf7cb` và `git merge-base --is-ancestor 2f28c68 c8ad01c`. Không có blocker để bàn giao P01. Các dữ liệu còn thiếu ở trên chặn đánh giá decision thật.
