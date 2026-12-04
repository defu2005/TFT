import { isDeepStrictEqual } from "node:util"

const freshnessMs = 250
const schemaVersion = "tft.buy.fixture.v1"
const controls = new Set(["suggestionRefresh", "abstain", "shopChange", "shopCovered",
  "shopVisible", "contextTimeout", "contextObservation"])
const telemetry = new Set(["playbackStart", "shopProgress", "ocrHeld", "staleOcrDropped",
  "economyChange", "benchVisibilityChange"])
const whole = value => Number.isSafeInteger(value) && value >= 0
const clockNumber = value => Number.isFinite(value) && Math.abs(value) <= Number.MAX_SAFE_INTEGER
const text = value => typeof value === "string" && !!value.trim()
const point = at => whole(at?.frame) && whole(at?.pts)
const timeBase = base => Array.isArray(base) && base.length === 2 && base.every(n => whole(n) && n > 0)
const observed = field => field?.status === "observed" ? field.value : undefined

function hudEvidence(row) {
  const obs = row?.observation
  const at = obs?.at
  const capture = row?.fixtureCapture
  if (obs?.schemaVersion !== "tft.runtime.observation.v1" || obs.source !== "replay" ||
      !point(at) || !timeBase(at.timeBase) || !clockNumber(at.mediaTimeMs) ||
      Object.hasOwn(at, "captureStartedAtMs") || Object.hasOwn(at, "capturedAtMs") ||
      !whole(capture?.startedAtMs) || !whole(capture?.capturedAtMs) ||
      capture.startedAtMs > capture.capturedAtMs || capture.capturedAtMs > row.fixtureAtMs ||
      !whole(row.capturedShopVersion)) return null
  return { observation: obs, capture, shopVersion: row.capturedShopVersion }
}

function checkSuggestion(row, hud, target, startedAtMs, newestVersion, withdrawn) {
  const { at, emittedAtMs, emittedAtMediaMs, validUntilMediaMs, shopVersion, goldCost } = row
  if (row.action !== "buy" || row.slot !== target.slot || row.unitId !== target.unitId ||
      row.stateRevision !== target.stateRevision || !whole(shopVersion) || !whole(goldCost) || !point(at) ||
      (row.snapshotId !== undefined && !text(row.snapshotId))) {
    return "suggestion_does_not_match_case"
  }
  if (withdrawn.has(at.frame) || shopVersion < newestVersion) return "withdrawn_or_old_shop_suggestion"
  const remainingMs = validUntilMediaMs - emittedAtMediaMs
  if (![emittedAtMs, emittedAtMediaMs, validUntilMediaMs].every(clockNumber) ||
      remainingMs <= 0 || remainingMs > freshnessMs ||
      emittedAtMs < startedAtMs || emittedAtMs > row.fixtureAtMs) {
    return "suggestion_clock_or_ttl_invalid"
  }
  if (!hud) return "matching_fixture_hud_required"
  const { observation: obs, capture } = hud
  const context = obs.context
  const gold = observed(obs.gold)
  const offer = Array.isArray(obs.shop) && obs.shop.length === 5 ? observed(obs.shop[row.slot - 1]) : null
  if (at.frame !== obs.at.frame || at.pts !== obs.at.pts || shopVersion !== hud.shopVersion ||
      capture.capturedAtMs > emittedAtMs || obs.set !== 19 || !text(obs.patch) ||
      !point(context?.at) || context.eligible !== true || context.phase !== "planning" || context.view !== "self" ||
      !whole(gold) || gold < goldCost || offer?.kind !== "champion" || offer.id !== target.unitId ||
      observed(offer.price) !== goldCost) {
    return "hud_does_not_match_card"
  }
  const expiresAtMs = Math.min(emittedAtMs + remainingMs, capture.startedAtMs + freshnessMs)
  return row.fixtureAtMs >= expiresAtMs ? "stale_suggestion" : { expiresAtMs, row }
}

export function adaptBuyFixture(rows) {
  const header = rows[0]
  const target = header?.target
  if (header?.type !== "fixtureSession" || header.schemaVersion !== schemaVersion ||
      header.source !== "synthetic" || header.clock !== "fixture_ms" || !whole(header.startedAtMs) ||
      !text(target?.unitId) || !whole(target.slot) || target.slot < 1 || target.slot > 5 ||
      !whole(target.stateRevision)) throw Error("expected a synthetic tft.buy.fixture.v1 session")

  const events = rows.slice(1)
  if (events.at(-1)?.type !== "fixtureCheck" || events.filter(row => row?.type === "fixtureCheck").length !== 1) {
    throw Error("expected one final fixtureCheck")
  }
  const output = [{ ...header, live: "NOT_RUN" }]
  const withdrawn = new Set()
  let hud
  let card
  let newestVersion = 0
  let now = header.startedAtMs
  const finish = (reason) => [...output, {
    type: "fixtureVerdict", source: "synthetic", live: "NOT_RUN", fixtureAtMs: now,
    verdict: reason ? "blocked" : "ready_in_fixture", reason: reason ?? "fixture_check_only",
    snapshotId: card?.row.snapshotId, at: card?.row.at, stateRevision: card?.row.stateRevision,
    expiresAtMs: card?.expiresAtMs,
  }]

  for (const row of events) {
    if (!whole(row?.fixtureAtMs) || row.fixtureAtMs < now) throw Error("fixture clock must be nondecreasing")
    if (row.source === "screen" || row.observation?.source === "screen") throw Error("screen input is outside the fixture contract")
    now = row.fixtureAtMs

    switch (row.type) {
      case "hud": {
        const next = hudEvidence(row)
        if (!next) return finish("invalid_fixture_hud")
        if (card && !isDeepStrictEqual(next, hud)) return finish("hud_changed_before_input")
        hud = next
        break
      }
      case "suggestion": {
        if (card) return finish("duplicate_or_replacement_suggestion")
        const result = checkSuggestion(row, hud, target, header.startedAtMs, newestVersion, withdrawn)
        if (typeof result === "string") return finish(result)
        card = result
        break
      }
      case "invalidate": {
        if (!whole(row.suggestionFrame) ||
            (row.stateRevision !== undefined && !whole(row.stateRevision)) ||
            (card && (row.suggestionFrame !== card.row.at.frame ||
              (row.stateRevision !== undefined && row.stateRevision !== card.row.stateRevision)))) {
          return finish("invalidate_identity_mismatch")
        }
        const reason = text(row.reason) && row.reason.length <= 60 && !/[^a-z_]/.test(row.reason)
          ? row.reason : "unspecified"
        output.push({ ...row, reason, fixture: "synthetic" })
        if (card) return finish("invalidated_before_input")
        withdrawn.add(row.suggestionFrame)
        hud = undefined
        continue
      }
      case "fixtureCheck":
        if (!card) return finish("suggestion_missing")
        return finish(now >= card.expiresAtMs ? "stale_suggestion" : undefined)
      default:
        if (telemetry.has(row.type)) continue
        if (!controls.has(row.type)) throw Error(`unsupported fixture event: ${row.type}`)
        if (card) return finish("card_or_context_changed_before_input")
        if (row.type === "suggestionRefresh") return finish("refresh_without_case_suggestion")
        hud = undefined
        if (whole(row.shopVersion)) newestVersion = Math.max(newestVersion, row.shopVersion)
    }
    output.push({ ...row, fixture: "synthetic" })
  }
}
