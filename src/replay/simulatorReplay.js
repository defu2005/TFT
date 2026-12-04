const version = "tft.simulator.replay.v1"
const id = value => typeof value === "string" && value.trim().length > 0
const whole = value => Number.isSafeInteger(value) && value >= 0

function requireValue(condition, message) {
  if (!condition) throw Error(message)
}

function point(at) {
  requireValue(whole(at?.frame) && Number.isSafeInteger(at.pts), "expected a source frame and PTS")
}

function later(at, previous) {
  return !previous || (at.frame > previous.frame && at.pts > previous.pts)
}

function actionKey(action) {
  if (action?.kind === "roll" || action?.kind === "xp") return action.kind
  requireValue(action?.kind === "buy" && id(action.unitId) && whole(action.slot) &&
    action.slot >= 1 && action.slot <= 5, "expected buy with unitId and slot 1–5, roll, or xp")
  return JSON.stringify([action.kind, action.unitId, action.slot])
}

export function parseSimulatorReplay(text) {
  return text.replace(/^\uFEFF/, "").split(/\r?\n/).flatMap((line, index) => {
    if (!line.trim()) return []
    try {
      return [{ lineNumber: index + 1, row: JSON.parse(line) }]
    } catch (error) {
      throw Error(`line ${index + 1}: invalid JSON`, { cause: error })
    }
  })
}

function checkSession(session) {
  requireValue(session?.type === "session" && session.schemaVersion === version && id(session.sessionId) &&
    session.clock === "monotonic_us" && ["synthetic", "windows_recording"].includes(session.source),
  "expected a tft.simulator.replay.v1 session with a monotonic_us clock")
  requireValue(Array.isArray(session.timeBase) && session.timeBase.length === 2 &&
    session.timeBase.every(n => whole(n) && n > 0), "expected a positive source timeBase")
  requireValue(whole(session.observationWindowUs) && session.observationWindowUs > 0, "expected a positive observationWindowUs")
  if (session.source === "windows_recording") {
    requireValue(typeof session.clipSha256 === "string" && /^[a-f0-9]{64}$/.test(session.clipSha256),
      "expected a lowercase clipSha256 for windows_recording")
  }
}

export function scoreSimulatorReplay(entries) {
  const session = entries[0]?.row
  checkSession(session)
  const cards = new Map()
  const attempts = new Map()
  const losses = []
  const conflicts = new Set()
  const rejectedFrames = new Set()
  let active
  let newestFrame
  let revision = -1
  let now = -1
  let captureReady = false

  function retire(reason) {
    if (active) active.retired = reason
    active = undefined
  }

  function observePoint(at) {
    if (later(at, newestFrame)) newestFrame = at
  }

  function scoreEvent(row) {
    requireValue(row && whole(row.tUs) && row.tUs >= now, "expected nondecreasing tUs")
    now = row.tUs
    if (active && now >= active.deadlineUs) retire("expired")
    switch (row.type) {
      case "capture":
        requireValue(["ready", "lost"].includes(row.status), "expected capture status ready or lost")
        if (row.status === "ready" && !captureReady && losses.length) {
          point(row.at)
          requireValue(later(row.at, newestFrame), "capture recovery requires a newer source frame")
        }
        if (row.at !== undefined) {
          point(row.at)
          observePoint(row.at)
        }
        captureReady = row.status === "ready"
        if (!captureReady) {
          losses.push(now)
          retire("capture_lost")
        }
        break
      case "suggestion": {
        point(row.at)
        requireValue(id(row.id) && whole(row.stateRevision) && whole(row.deadlineUs) &&
          (row.snapshotId === undefined || id(row.snapshotId)) && (row.replaces === undefined || id(row.replaces)),
        "invalid suggestion identity or deadline")
        const action = actionKey(row.action)
        // Keep the original permit and provenance even when the ID is replayed.
        const previous = cards.get(row.id)
        if (previous) {
          if (active === previous && (previous.action !== action || previous.stateRevision !== row.stateRevision ||
              previous.at.frame !== row.at.frame || previous.at.pts !== row.at.pts ||
              previous.snapshotId !== row.snapshotId)) {
            retire("suggestion_conflict")
          }
          break
        }
        const card = { ...row, action, latestAt: row.at, dispatches: [] }
        cards.set(row.id, card)
        if (row.stateRevision <= revision || rejectedFrames.has(row.at.pts) ||
            !later(row.at, newestFrame)) card.retired = "stale_suggestion"
        else {
          // A rejected emit still consumes its source identity. A new ID cannot revive it.
          revision = row.stateRevision
          newestFrame = row.at
          if (!captureReady) card.retired = "capture_lost"
          else if (row.deadlineUs <= now) card.retired = "expired"
          else if (row.replaces !== undefined && row.replaces !== active?.id) card.retired = "replacement_mismatch"
          else {
            retire("replaced")
            active = card
          }
          if (card.retired) retire("newer_suggestion_unusable")
        }
        break
      }
      case "refresh":
        point(row.at)
        requireValue(id(row.suggestionId) && whole(row.stateRevision) && whole(row.deadlineUs), "invalid refresh")
        if (active?.id === row.suggestionId && active.stateRevision === row.stateRevision &&
            !rejectedFrames.has(row.at.pts) && later(row.at, newestFrame) && row.deadlineUs > active.deadlineUs) {
          active.deadlineUs = row.deadlineUs
          active.latestAt = row.at
          newestFrame = row.at
        }
        break
      case "invalidate":
        requireValue(id(row.suggestionId) && id(row.reason), "expected an invalidate target and reason")
        if (row.at !== undefined) point(row.at)
        if (active?.id === row.suggestionId && (!row.at || row.at.pts >= active.latestAt.pts)) {
          if (row.at) observePoint(row.at)
          retire(row.reason)
        }
        break
      case "snapshotRejected":
        point(row.at)
        requireValue(["late", "conflict"].includes(row.reason), "expected rejection late or conflict")
        rejectedFrames.add(row.at.pts)
        if (row.reason === "conflict") {
          conflicts.add(row.at.pts)
          if (active && row.at.pts >= active.latestAt.pts) retire("snapshot_conflict")
          observePoint(row.at)
        }
        break
      case "actionRequested": {
        requireValue(id(row.attemptId) && id(row.suggestionId) && !attempts.has(row.attemptId), "invalid or duplicate attempt")
        const card = cards.get(row.suggestionId)
        const action = actionKey(row.action)
        const blocked = !card ? "unknown_suggestion" : card.retired ??
          (card.dispatches.length ? "already_dispatched" : action !== card.action ? "action_mismatch" : undefined)
        attempts.set(row.attemptId, { request: row, card, action, blocked, observations: [] })
        break
      }
      case "actionDispatched": {
        const attempt = attempts.get(row.attemptId)
        requireValue(attempt, "dispatch must refer to an earlier request")
        requireValue(Number.isSafeInteger(now + session.observationWindowUs), "dispatch observation deadline exceeds clock range")
        const { card } = attempt
        const reason = attempt.blocked ?? card?.retired ??
          (card?.dispatches.length ? "already_dispatched" : undefined)
        if (reason) attempt.unsafe ??= reason
        attempt.dispatchedUs ??= now
        if (card) {
          attempt.sourceAtDispatch ??= card.latestAt
          card.dispatches.push({ attemptId: row.attemptId, tUs: now })
        }
        break
      }
      case "actionObserved": {
        const attempt = attempts.get(row.attemptId)
        requireValue(attempt?.dispatchedUs !== undefined, "observation must refer to a dispatched attempt")
        requireValue(["confirmed", "unchanged", "unknown", "conflict"].includes(row.status), "invalid observation status")
        if (row.status === "confirmed" || row.status === "unchanged") {
          requireValue(row.evidence === (session.source === "synthetic" ? "simulator_event" : "clip_review"),
            "expected independent simulator_event or clip_review evidence for this source")
          point(row.before)
          point(row.after)
          requireValue(later(row.after, row.before) && whole(row.before.capturedUs) && whole(row.after.capturedUs) &&
            row.before.capturedUs <= attempt.dispatchedUs && attempt.dispatchedUs < row.after.capturedUs &&
            row.after.capturedUs <= now, "observation must bracket dispatch with ordered source frames")
          if (row.status === "confirmed") actionKey(row.action)
        }
        attempt.observations.push(row)
        break
      }
      default:
        throw Error(`unsupported event type: ${row.type}`)
    }
  }

  for (const { row, lineNumber } of entries.slice(1)) {
    try {
      scoreEvent(row)
    } catch (error) {
      throw Error(`line ${lineNumber}: ${error.message}`, { cause: error })
    }
  }

  const claimedFrames = new Map()
  for (const attempt of attempts.values()) {
    if (attempt.unsafe) continue
    const end = attempt.dispatchedUs + session.observationWindowUs
    const attributable = attempt.observations.filter(row => row.status === "confirmed" && row.after.capturedUs <= end)
    for (const row of attributable) {
      if (!claimedFrames.has(row.after.pts)) claimedFrames.set(row.after.pts, new Set())
      claimedFrames.get(row.after.pts).add(attempt.request.attemptId)
    }
  }

  function outcome(attempt) {
    const { unsafe, blocked, dispatchedUs, observations, action } = attempt
    if (unsafe) return ["unsafe_dispatch", unsafe]
    if (dispatchedUs === undefined) return ["not_dispatched", blocked ?? "dispatch_missing"]
    const end = dispatchedUs + session.observationWindowUs
    if (losses.some(tUs => tUs >= dispatchedUs && tUs <= end)) return ["unknown", "capture_lost"]
    if (observations.some(row => row.status === "conflict" || conflicts.has(row.before?.pts) || conflicts.has(row.after?.pts))) {
      return ["unknown", "observation_conflict"]
    }
    if (observations.some(row => row.status === "unknown")) return ["unknown", "observation_unknown"]
    const confirmed = observations.filter(row => row.status === "confirmed" && row.after.capturedUs <= end)
    // A no-effect review certifies an unchanged interval. It contradicts a confirmed effect inside that interval.
    const unchanged = observations.filter(row => row.status === "unchanged" && row.after.capturedUs >= end)
    const evidence = [...confirmed, ...unchanged]
    if (evidence.some(row => row.before.frame < attempt.sourceAtDispatch.frame ||
        row.before.pts < attempt.sourceAtDispatch.pts)) return ["unknown", "observation_predates_suggestion"]
    if (evidence.some(row => losses.some(tUs => tUs >= row.before.capturedUs && tUs <= row.after.capturedUs))) {
      return ["unknown", "capture_lost"]
    }
    if (confirmed.length && unchanged.length) return ["unknown", "observation_conflict"]
    const overlappingDispatch = evidence.some(row => attempt.card.dispatches.some(dispatch =>
      dispatch.attemptId !== attempt.request.attemptId && dispatch.tUs <= row.after.capturedUs))
    if (overlappingDispatch || confirmed.length > 1 || confirmed.some(row => claimedFrames.get(row.after.pts).size > 1)) {
      return ["ambiguous", "multiple_actions_or_shared_frame"]
    }
    if (confirmed.length) return actionKey(confirmed[0].action) === action
      ? ["matched", "action_confirmed", confirmed[0].after, confirmed[0].action]
      : ["different_action", "other_action_confirmed", confirmed[0].after, confirmed[0].action]
    if (unchanged.length) return ["no_effect", "window_reviewed_unchanged", unchanged[0].after]
    return ["unknown", "no_conclusive_observation"]
  }

  return [...attempts.values()].map(attempt => {
    const [verdict, reason, observedAt, observedAction] = outcome(attempt)
    const { request, card, dispatchedUs } = attempt
    return {
      type: "verdict", sessionId: session.sessionId, source: session.source,
      attemptId: request.attemptId, suggestionId: request.suggestionId,
      snapshotId: card?.snapshotId, at: card?.at, stateRevision: card?.stateRevision,
      action: request.action, requestedUs: request.tUs, dispatchedUs, observedAt, observedAction, verdict, reason,
    }
  })
}
