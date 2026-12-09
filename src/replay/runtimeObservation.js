const observe = (value, reason) => value == null
  ? { status: "unknown", value: null, reason }
  : { status: "observed", value, reason: null }

function shopSlot(slot, readable) {
  if (readable && slot?.kind === "empty") return observe({ kind: "empty" })
  if (!readable || !slot?.id) return observe(null, "shop_slot_unreadable")
  return observe({
    kind: "champion", id: slot.id,
    tier: observe(slot.cost, "shop_tier_unreadable"),
    price: observe(slot.price, "shop_price_unreadable"),
  })
}

export function runtimeObservation(hud, context) {
  const readable = hud.hudDetected === true
  const read = (value, field, reason = `${field}_unreadable`) =>
    observe(readable ? value : null, readable ? reason : "hud_unreadable")
  const { frame, pts, timeBase = null, mediaTimeMs, captureStartedAtMs, capturedAtMs } = hud
  return {
    schemaVersion: "tft.runtime.observation.v1",
    source: captureStartedAtMs == null ? "replay" : "screen",
    at: { frame, pts, timeBase, mediaTimeMs,
      ...(captureStartedAtMs == null ? {} : { captureStartedAtMs, capturedAtMs }) },
    context: context ? {
      phase: context.phase, view: context.view, eligible: context.eligible,
      reason: context.reason, at: { frame: context.frame, pts: context.pts, timeBase: context.timeBase ?? null },
    } : null,
    ...(Object.hasOwn(hud, "selectedUnit") && {
      selectedUnit: observe(hud.selectedUnit, "unit_panel_unreadable"),
    }),
    set: hud.set ?? null, patch: hud.patch ?? null,
    stage: read(hud.stage, "stage"),
    round: read(hud.round, "round"),
    gold: read(hud.gold, "gold"),
    hp: read(hud.hp, "hp", hud.hpObservation?.reason),
    level: read(hud.level, "level"),
    xp: {
      current: read(hud.xp?.current, "xp_current"),
      needed: read(hud.xp?.needed, "xp_needed"),
    },
    rerollPrice: read(hud.rerollPrice, "reroll_price"),
    benchFreeSlot: read(hud.benchFreeSlot, "bench_vacancy"),
    shop: Array.from({ length: 5 }, (_, i) => shopSlot(hud.shopSlots?.[i], readable)),
  }
}
