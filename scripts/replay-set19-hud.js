import { spawn } from "node:child_process"
import fs from "node:fs/promises"
import { dirname, resolve } from "node:path"
import { createInterface } from "node:readline"
import { PassThrough } from "node:stream"
import { fileURLToPath } from "node:url"
import { parseArgs } from "node:util"
import { createHudCombinedDecider, createHudRollDecider, createHudXpDecider } from "../src/replay/realtimeReplay.js"
import { ScoutBoardCache, scoutPosition } from "../src/replay/scoutBoard.js"
import { runtimeObservation } from "../src/replay/runtimeObservation.js"
import { ShopVersionGate } from "../src/replay/shopVersion.js"

const hudFacts = ["stage", "round", "gold", "hp", "level", "rerollPrice", "benchFreeSlot"]
const scoutLookaheadMs = 2000
const scopedFact = (owner, value) => owner == null || value == null ? null : JSON.stringify([owner, value])

function observedGameFacts(hud, shopVersion) {
  const facts = [["shopVersion", shopVersion], ...hudFacts.map(field => [field, hud[field]]),
    ["xp.current", scopedFact(hud.level, hud.xp?.current)], ["xp.needed", scopedFact(hud.level, hud.xp?.needed)]]
  for (const [index, slot] of (hud.shopSlots ?? []).entries()) {
    if (slot?.kind === "empty") {
      facts.push([`shop.${index}.unit`, ""])
    } else if (slot?.id) {
      facts.push([`shop.${index}.unit`, slot.id], [`shop.${index}.cost`, scopedFact(slot.id, slot.cost)],
        [`shop.${index}.price`, scopedFact(slot.id, slot.price)])
    }
  }
  return facts
}

export async function replayHud({ ocr, detector, decide, maxAgeMs, emit, now = Date.now, autoContext = false,
  sessionTimeoutMs, scoutSettings }) {
  if (autoContext && !detector) throw Error("automatic context requires the synchronized detector")
  if (scoutSettings && !autoContext) throw Error("scout observations require automatic context")
  const scout = scoutSettings && new ScoutBoardCache(scoutSettings)
  const positioning = scoutSettings && (scoutSettings.unitId !== undefined || scoutSettings.opponentUnitId !== undefined)
  if (positioning && ![scoutSettings.unitId, scoutSettings.opponentUnitId].every(id => typeof id === "string" && id)) {
    throw Error("positioning requires unitId and opponentUnitId")
  }
  const ready = new Map()
  const finished = new Set()
  const pending = []
  const prepared = []
  let playbackStartMs = null
  let progress = null
  let detectorTail = null
  let preparedTimer = null
  let detectorEnded = null
  let expiry = null
  let pendingExpiry = null
  let peerTimeout = null
  let contextTimeout = null
  let contextOpenPts = null
  let contextObservation = null
  let contextClosedReason = "context_missing"
  let stopping = false
  let lastPublishedPts = null
  let economyChangePts = null
  let benchChangePts = null
  let observedBenchSlot
  const versionGate = new ShopVersionGate()
  const lastKnownFacts = new Map()
  let stateRevision = 0
  let lastSuggestedRevision
  let lastPositionedPts = -Infinity
  let rejectPeer
  const peerStopped = new Promise((_, reject) => { rejectPeer = reject })
  const sessionTimeout = sessionTimeoutMs === undefined ? null
    : setTimeout(() => rejectPeer(Error("capture session exceeded its deadline")), sessionTimeoutMs)
  const timing = () => {
    const emittedAtMs = now()
    const emittedAtMediaMs = emittedAtMs - playbackStartMs
    return detector ? { emittedAtMs, emittedAtMediaMs } : { emittedAtMediaMs }
  }

  function invalidate(reason, at, mediaTimeMs, imageChange, active = versionGate.active) {
    if (!active) return
    clearTimeout(expiry)
    versionGate.clearActive()
    emit({ type: "invalidate", reason, at: imageChange ? { frame: imageChange.frame, pts: imageChange.pts } : at,
      imageAt: imageChange && { frame: imageChange.frame, pts: imageChange.pts,
        timeBase: imageChange.timeBase, mediaTimeMs: imageChange.mediaTimeMs },
      mediaTimeMs, ...(detector && { shopVersion: imageChange?.shopVersion ?? active.shopVersion }),
      changedSlot: imageChange?.slot, detectedAtMs: imageChange?.detectedAtMs,
      occlusionReason: reason === "shop_covered" ? imageChange.reason : undefined,
      ...timing(), suggestionFrame: active.frame })
  }

  function logDetectorEvent(event) {
    emit({ ...event, shopVersion: versionGate.current, observedAtMs: now(), ...timing() })
  }

  function observeContext(event) {
    clearTimeout(contextTimeout)
    const context = event.context ?? { phase: "unknown", view: "unknown", eligible: false,
      reason: "missing", evidence: [] }
    if (!["planning", "combat", "transition", "occluded", "unknown"].includes(context.phase) ||
        !["self", "scouting", "unknown"].includes(context.view) ||
        typeof context.eligible !== "boolean" || typeof context.reason !== "string" ||
        !Array.isArray(context.evidence) || context.evidence.some(item => typeof item !== "string") ||
        (context.eligible && (context.phase !== "planning" || context.view !== "self" ||
          !["capacity", "arena", "controls"].every(item => context.evidence.includes(item))))) {
      throw Error("invalid replay context evidence")
    }
    const { frame, pts, timeBase, mediaTimeMs, detectedAtMs, frameReadAtMs, framePreparedAtMs, detectorReceivedAtMs,
      nextMediaTimeMs, captureStartedAtMs, capturedAtMs } = event
    contextObservation = { frame, pts, timeBase, mediaTimeMs, detectedAtMs, frameReadAtMs, framePreparedAtMs, detectorReceivedAtMs,
      captureStartedAtMs, capturedAtMs, ...context }
    emit({ type: "contextObservation", ...contextObservation, ...timing() })
    if (!context.eligible) {
      contextOpenPts = null
      contextClosedReason = `context_${context.reason}`
      invalidate(contextClosedReason, undefined, mediaTimeMs, event)
      return
    }
    contextOpenPts ??= pts
    if (nextMediaTimeMs !== null) {
      // Allow one source-frame interval for the new detector record to arrive.
      const deadlineMediaMs = nextMediaTimeMs + (nextMediaTimeMs - mediaTimeMs)
      const deadline = playbackStartMs + deadlineMediaMs
      contextTimeout = setTimeout(() => {
        if (prepared.length) flushPrepared()
        if (stopping || progress !== event) return
        contextOpenPts = null
        contextClosedReason = "context_detector_timeout"
        emit({ type: "contextTimeout", pts, frame, nextMediaTimeMs, deadlineMediaMs, ...timing() })
        invalidate(contextClosedReason, undefined, nextMediaTimeMs)
      }, Math.max(0, Math.ceil(deadline - now())))
    }
  }

  function receiveDetectorEvent(event) {
    const due = playbackStartMs + event.mediaTimeMs
    const receivedAtMs = now()
    const wasPrepared = scout && Number.isFinite(event.frameReadAtMs) &&
      event.frameReadAtMs <= event.framePreparedAtMs && event.framePreparedAtMs <= event.detectedAtMs &&
      due <= receivedAtMs + scoutLookaheadMs + 1 // Date.now() truncates milliseconds.
    if (!Number.isSafeInteger(event.pts) || !Number.isFinite(event.mediaTimeMs) ||
        typeof event.pendingChange !== "boolean" ||
        (event.nextMediaTimeMs !== null &&
          !(Number.isFinite(event.nextMediaTimeMs) && event.nextMediaTimeMs > event.mediaTimeMs)) ||
        (detectorTail && (event.pts <= detectorTail.pts || event.mediaTimeMs !== detectorTail.nextMediaTimeMs)) ||
        !Number.isFinite(event.detectedAtMs) || (!wasPrepared && event.detectedAtMs < due)) {
      throw Error("invalid or early shop detector event")
    }
    detectorTail = { ...event, detectorReceivedAtMs: receivedAtMs }
    if (!prepared.length && due <= now()) applyDetectorEvent(detectorTail)
    else {
      prepared.push(detectorTail)
      flushPrepared()
    }
  }

  function flushPrepared() {
    clearTimeout(preparedTimer)
    try {
      while (!stopping && prepared.length && now() >= playbackStartMs + prepared[0].mediaTimeMs) {
        applyDetectorEvent(prepared.shift())
      }
      if (!stopping && prepared.length) {
        preparedTimer = setTimeout(flushPrepared, Math.ceil(playbackStartMs + prepared[0].mediaTimeMs - now()))
      } else if (detectorEnded) {
        detectorEnded()
        detectorEnded = null
      }
    } catch (error) {
      stopping = true
      rejectPeer(error)
    }
  }

  function applyDetectorEvent(event) {
    // Preserve the public detectedAtMs clock contract for events prepared before their PTS.
    if (event.detectedAtMs < playbackStartMs + event.mediaTimeMs) event.detectedAtMs = now()
    if (autoContext) observeContext(event)
    if (Object.hasOwn(event, "augmentOffer")) {
      const { frame, pts, mediaTimeMs, timeBase, augmentOffer } = event
      emit({ type: "augmentObservation", frame, pts, mediaTimeMs, timeBase, augmentOffer, ...timing() })
    }
    if (scout) {
      const { reason, moves } = scout.observe(event)
      const { pts, frame, mediaTimeMs, timeBase, boardObservation } = event
      if (moves.length) stateRevision++
      emit({ type: "boardObservation", pts, frame, mediaTimeMs, timeBase, reason, boardObservation, ...timing() })
      if (moves.length) emit({ type: "scoutMove", pts, frame, mediaTimeMs, timeBase, moves, stateRevision, ...timing() })
      if (versionGate.active?.positionKey &&
          scoutPosition(scout, scoutSettings, now() - playbackStartMs, maxAgeMs).key !== versionGate.active.positionKey) {
        invalidate("position_evidence_changed", undefined, mediaTimeMs, event)
      }
    }
    switch (event.type) {
      case "shopProgress":
        break
      case "shopCovered": {
        const active = versionGate.cover()
        invalidate("shop_covered", undefined, event.mediaTimeMs, event, active)
        logDetectorEvent(event)
        break
      }
      case "shopVisible":
        versionGate.reveal(event.pts)
        logDetectorEvent(event)
        break
      case "shopChange": {
        const active = versionGate.observe(event)
        invalidate("shop_changed", undefined, event.mediaTimeMs, event, active)
        logDetectorEvent(event)
        if (event.reopened) {
          versionGate.reveal(event.pts)
          const { frame, pts, timeBase, mediaTimeMs, detectedAtMs } = event
          logDetectorEvent({ type: "shopVisible", frame, pts, timeBase, mediaTimeMs, detectedAtMs })
        }
        break
      }
      default:
        throw Error(`unknown shop detector event: ${event.type}`)
    }
    if (event.economyChanged === true) {
      economyChangePts = event.pts
      invalidate("economy_changed", undefined, event.mediaTimeMs, event)
      logDetectorEvent({ ...event, type: "economyChange" })
    }
    if (Object.hasOwn(event, "benchFreeSlot") && event.benchFreeSlot !== observedBenchSlot) {
      const previousSlot = observedBenchSlot
      observedBenchSlot = event.benchFreeSlot
      benchChangePts = event.pts
      if (previousSlot != null) invalidate("bench_vacancy_lost", undefined, event.mediaTimeMs, event)
      logDetectorEvent({ ...event, type: "benchVisibilityChange" })
    }
    progress = event
    drainPending()
    watchPeer()
  }

  function watchPeer() {
    clearTimeout(peerTimeout)
    if (!detector || finished.size !== 1) return
    // OCR can finish before the final detector frames, especially at a large stride.
    // Give the remaining worker through the next known frame deadline to make progress.
    const remaining = finished.has(ocr) ? "shop detector" : "HUD reader"
    const nextAt = finished.has(ocr) && progress?.nextMediaTimeMs != null
      ? playbackStartMs + progress.nextMediaTimeMs : now()
    peerTimeout = setTimeout(() => rejectPeer(Error(`${remaining} stalled after its peer ended`)),
      Math.max(0, nextAt - now()) + maxAgeMs)
  }

  function ocrTiming({ receivedAtMs }) {
    return { ocrReceivedAtMs: receivedAtMs, ocrReceivedAtMediaMs: receivedAtMs - playbackStartMs,
      freshnessWaitMs: now() - receivedAtMs }
  }

  function dropOcr(entry, reason) {
    const { hud } = entry
    const screenTiming = hud.captureStartedAtMs === undefined ? {} : {
      captureStartedAtMs: hud.captureStartedAtMs, capturedAtMs: hud.capturedAtMs,
      recognitionLatencyMs: hud.recognitionLatencyMs,
    }
    emit({ type: entry.reported ? "ocrDecisionDropped" : "staleOcrDropped",
      reason, frame: hud.frame, pts: hud.pts, timeBase: hud.timeBase,
      capturedShopVersion: versionGate.versionAt(hud.pts), currentShopVersion: versionGate.current,
      mediaTimeMs: hud.mediaTimeMs, droppedFrames: hud.droppedFrames, ageMs: now() - hud.scheduledAtMs,
      ...screenTiming, ...ocrTiming(entry), ...timing() })
  }

  function holdReason(hud, atMs = now()) {
    // Date.now() truncates milliseconds. Require the whole clock tick to be
    // inside the observed frame's interval before publishing from it.
    if (!progress || progress.pts < hud.pts || (progress.nextMediaTimeMs !== null &&
        atMs + 1 >= playbackStartMs + progress.nextMediaTimeMs)) return "detector_behind"
    return progress.pendingChange ? "shop_change_pending" : null
  }

  function drainPending() {
    clearTimeout(pendingExpiry)
    for (let i = 0; i < pending.length;) {
      const entry = pending[i]
      const { hud } = entry
      if (lastPublishedPts !== null && hud.pts < lastPublishedPts) {
        pending.splice(i, 1)
        dropOcr(entry, "older_hud_after_newer_state")
        continue
      }
      const contextRejection = autoContext && progress?.pts >= hud.pts
        ? contextOpenPts === null ? contextClosedReason
          : hud.pts < contextOpenPts ? "before_context_reopened" : null
        : null
      const rejection = contextRejection ?? versionGate.rejectionReason(hud.pts)
        ?? (economyChangePts !== null && hud.pts < economyChangePts ? "economy_changed" : null)
        ?? (benchChangePts !== null && hud.pts < benchChangePts ? "bench_visibility_changed" : null)
      if (rejection || now() >= hud.scheduledAtMs + maxAgeMs) {
        pending.splice(i, 1)
        dropOcr(entry, rejection ?? "state_expired_before_emit")
        continue
      }
      let reason = holdReason(hud)
      if (!reason) {
        const currentHud = observedBenchSlot !== undefined && hud.benchFreeSlot !== observedBenchSlot
          ? { ...hud, benchFreeSlot: null } : hud
        const decisionStartedAtMs = now()
        const result = decide(currentHud)
        entry.decisionDurationMs = now() - decisionStartedAtMs
        // Deciding can cross a frame boundary while the detector record waits on stdout.
        reason = holdReason(hud)
        if (!reason && lastPublishedPts !== null && hud.pts < lastPublishedPts) {
          pending.splice(i, 1)
          dropOcr(entry, "older_hud_after_newer_state")
          continue
        }
        if (!reason) {
          if (now() >= hud.scheduledAtMs + maxAgeMs) {
            pending.splice(i, 1)
            dropOcr(entry, "state_expired_before_emit")
            continue
          }
          reason = publishHud(currentHud, result, ocrTiming(entry), entry)
          if (!reason) {
            pending.splice(i, 1)
            continue
          }
        }
      }
      if (!entry.held) {
        entry.held = true
        emit({ type: "ocrHeld", reason, frame: hud.frame, pts: hud.pts, mediaTimeMs: hud.mediaTimeMs,
          detectorPts: progress?.pts, currentShopVersion: versionGate.current, ...ocrTiming(entry), ...timing() })
      }
      i++
    }
    if (pending.length) {
      const expiresAt = Math.min(...pending.map(({ hud }) => hud.scheduledAtMs + maxAgeMs))
      pendingExpiry = setTimeout(drainPending, Math.max(1, Math.ceil(expiresAt - now())))
    }
  }

  function receive(worker, record) {
    if (record.type === "ready") {
      if (ready.has(worker)) throw Error("duplicate replay readiness")
      ready.set(worker, record)
      if (ready.size === 2) {
        const a = ready.get(ocr)
        const b = ready.get(detector)
        if (a.firstPts !== b.firstPts || a.timeBase[0] !== b.timeBase[0] || a.timeBase[1] !== b.timeBase[1]) {
          throw Error("OCR and shop detector disagree on the source clock")
        }
        playbackStartMs = now() + 25
        emit({ type: "playbackStart", playbackStartMs, firstPts: a.firstPts, timeBase: a.timeBase,
          ...(a.screenGeometry && { screenGeometry: a.screenGeometry }) })
        const start = JSON.stringify({ playbackStartMs }) + "\n"
        ocr.stdin.end(start)
        detector.stdin.end(start)
      }
      return
    }
    if (playbackStartMs === null) {
      if (detector) throw Error("replay output arrived before both workers were ready")
      playbackStartMs = record.scheduledAtMs - record.mediaTimeMs
    }
    if (worker === detector) {
      receiveDetectorEvent(record)
      return
    }
    if (detector) {
      if (prepared.length) flushPrepared()
      if (stopping) return
      if (!Number.isSafeInteger(record.pts) || !Number.isFinite(record.scheduledAtMs)) {
        throw Error("OCR record is missing its source timestamp or deadline")
      }
      if (lastPublishedPts !== null && record.pts < lastPublishedPts) {
        dropOcr({ hud: record, receivedAtMs: now() }, "older_hud_after_newer_state")
        return
      }
      pending.push({ hud: record, receivedAtMs: now() })
      drainPending()
    } else {
      if (lastPublishedPts !== null && record.pts < lastPublishedPts) {
        dropOcr({ hud: record, receivedAtMs: now() }, "older_hud_after_newer_state")
        return
      }
      const decisionStartedAtMs = now()
      const result = decide(record)
      publishHud(record, result, {}, { decisionDurationMs: now() - decisionStartedAtMs })
    }
  }

  function publishHud(hud, result, received, entry) {
    const captureVersion = versionGate.versionAt(hud.pts)
    if (!entry?.reported) {
      emit({ type: "hud", ...hud, ...(detector && { capturedShopVersion: captureVersion, ...received }),
        observation: runtimeObservation(hud, contextObservation), decisionDurationMs: entry?.decisionDurationMs })
      if (entry) entry.reported = true
    }
    // A camera cut can change the pixel shop version without changing any offer.
    // The version still guards sample freshness during a scout replay.
    const changes = hud.hudDetected ? observedGameFacts(hud, scout ? null : captureVersion)
      .filter(([key, value]) => value != null && value !== lastKnownFacts.get(key)) : []
    let revision = stateRevision + Number(changes.length > 0)

    let proposal
    if (positioning) {
      const sameScope = hud.hudDetected && hud.set === 19 && scout.self?.stage === hud.stage && scout.self.round === hud.round
      const candidate = sameScope ? scoutPosition(scout, scoutSettings, now() - playbackStartMs, maxAgeMs)
        : { reason: "self_board_or_round_unconfirmed" }
      let reason = candidate.reason
      if (candidate.key) {
        const active = versionGate.active
        const alreadyEmitted = candidate.move.afterAt.pts <= lastPositionedPts
        if (!alreadyEmitted || (active?.positionKey === candidate.key && active.revision === revision)) {
          proposal = candidate
          const { frame, pts, mediaTimeMs } = scout.self.at
          result = { type: "suggestion", action: "position", unitId: scoutSettings.unitId,
            from: candidate.from, to: candidate.to, opponentId: candidate.move.owner,
            condition: "if_facing_scouted_opponent", reason,
            scoutEvidence: candidate.move, selfBoardAt: scout.self.at, at: { frame, pts }, mediaTimeMs,
            validUntilMediaMs: Math.min(mediaTimeMs + maxAgeMs, scout.selected.expiresAt) }
        } else {
          reason = "positioning_already_emitted"
        }
      }
      emit({ type: "positioningCheck", frame: hud.frame, pts: hud.pts, reason, ...timing() })
    }
    if (scout) {
      const reason = holdReason(hud)
      if (reason) return reason
    }
    const validUntilMs = hud.scheduledAtMs + (result.validUntilMediaMs - hud.mediaTimeMs)
    const active = versionGate.active
    if (active && now() >= active.validUntilMs) invalidate("state_expired", undefined, active.validUntilMediaMs)
    if (result.type === "suggestion" && now() >= validUntilMs) {
      const { at, snapshotId, mediaTimeMs } = result
      result = { type: "abstain", reason: "state_expired_before_emit", at, snapshotId, mediaTimeMs, validUntilMediaMs: null }
    }
    if (result.type === "suggestion" && proposal && proposal.move.afterAt.pts > lastPositionedPts &&
        revision === lastSuggestedRevision) {
      // Economy may have used the scout revision before the home tile was confirmed.
      revision++
    }
    if (versionGate.active && versionGate.active.revision !== revision) {
      invalidate("state_changed", result.at, result.mediaTimeMs)
    }
    const evidence = { ...(detector && { shopVersion: captureVersion, ...received }),
      ...(autoContext && { contextAt: contextObservation }), ...timing() }
    if (scout) {
      // Logging and evaluation can cross a source deadline before the action is committed.
      const reason = holdReason(hud, evidence.emittedAtMs)
      if (reason) return reason
      if (evidence.emittedAtMs >= hud.scheduledAtMs + maxAgeMs ||
          (result.type === "suggestion" && evidence.emittedAtMs >= validUntilMs)) {
        dropOcr(entry, "state_expired_before_emit")
        return
      }
    }
    for (const [key, value] of changes) lastKnownFacts.set(key, value)
    stateRevision = revision
    lastPublishedPts = Math.max(lastPublishedPts ?? hud.pts, hud.pts)
    if (result.type === "abstain") {
      invalidate("hud_cannot_refresh_state", result.at, result.mediaTimeMs)
      emit({ ...result, ...evidence })
      return
    }

    const action = proposal?.key ?? JSON.stringify([result.action, result.unitId, result.slot, result.goldCost])
    const isNew = stateRevision !== lastSuggestedRevision
    const current = versionGate.active
    if (!isNew && (current == null || current.action !== action)) {
      invalidate("hud_cannot_refresh_state", result.at, result.mediaTimeMs)
      return
    }

    const frame = isNew ? (proposal ? result.at.frame : hud.frame) : current.frame
    clearTimeout(expiry)
    versionGate.activate({ revision: stateRevision, action, frame, shopVersion: captureVersion,
      validUntilMs, validUntilMediaMs: result.validUntilMediaMs, positionKey: proposal?.key })
    expiry = setTimeout(() => invalidate("state_expired", undefined, result.validUntilMediaMs),
      Math.max(0, Math.ceil(validUntilMs - now())))
    if (isNew) {
      lastSuggestedRevision = stateRevision
      if (proposal) lastPositionedPts = proposal.move.afterAt.pts
      emit({ ...result, stateRevision, ...evidence })
    } else {
      emit({ type: "suggestionRefresh", at: result.at, mediaTimeMs: result.mediaTimeMs,
        suggestionFrame: frame, stateRevision, validUntilMediaMs: result.validUntilMediaMs, ...evidence })
    }
  }

  function consume(worker, name) {
    const lines = createInterface({ input: worker.stdout, crlfDelay: Infinity })
    return new Promise((resolve, reject) => {
      const fail = error => {
        stopping = true
        reject(error)
      }
      worker.once("error", fail)
      worker.stdin?.on("error", fail)
      lines.on("error", fail)
      lines.on("line", line => {
        if (stopping) return
        try {
          receive(worker, JSON.parse(line))
        } catch (error) {
          lines.close()
          fail(error)
        }
      })
      worker.once("close", (code, signal) => {
        const finish = () => {
          finished.add(worker)
          watchPeer()
          resolve()
        }
        if (code !== 0) fail(Error(`${name} ended with ${signal ?? code}`))
        else if (detector && playbackStartMs === null) fail(Error(`${name} ended before playback started`))
        else if (worker === detector && detectorTail?.nextMediaTimeMs !== null) fail(Error("shop detector ended before its final frame"))
        else if (worker === detector && prepared.length) detectorEnded = finish
        else finish()
      })
    }).finally(() => lines.close())
  }

  try {
    const readers = [consume(ocr, "HUD reader")]
    if (detector) readers.push(consume(detector, "shop detector"))
    await Promise.race([Promise.all(readers), peerStopped])
  } finally {
    stopping = true
    clearTimeout(sessionTimeout)
    clearTimeout(peerTimeout)
    clearTimeout(contextTimeout)
    clearTimeout(preparedTimer)
    clearTimeout(pendingExpiry)
    for (const entry of pending.splice(0)) dropOcr(entry, "stream_ended")
    invalidate("stream_ended")
    for (const worker of [ocr, detector]) {
      if (worker?.exitCode === null && worker.signalCode === null) worker.kill()
    }
  }
}

function screenWorkers(values, profile, stride) {
  const script = fileURLToPath(new URL("./capture_set19_screen.py", import.meta.url))
  const source = values["screen-primary"] ? ["--primary"] : ["--display", values["screen-display"]]
  const python = process.platform === "win32" ? "python" : "python3"
  const child = spawn(python, [script, ...source, "--profile", profile,
    "--width", values["screen-width"], "--height", values["screen-height"], "--fps", values["screen-fps"],
    "--seconds", values["screen-seconds"], "--stride", stride,
    ...(values["augment-profile"] ? ["--augment-profile", values["augment-profile"]] : [])], {
    stdio: ["pipe", "pipe", "inherit"],
    env: { OMP_THREAD_LIMIT: "1", ...process.env },
  })
  const channels = new Map([["ocr", new PassThrough()], ["detector", new PassThrough()]])
  const lines = createInterface({ input: child.stdout, crlfDelay: Infinity })
  lines.on("line", line => {
    try {
      const { channel, record } = JSON.parse(line)
      const stream = channels.get(channel)
      if (!stream || !record || typeof record !== "object" || Array.isArray(record)) {
        throw Error("invalid screen capture record")
      }
      stream.write(JSON.stringify(record) + "\n")
    } catch (error) {
      lines.close()
      child.emit("error", error)
    }
  })
  lines.on("error", error => child.emit("error", error))
  lines.once("close", () => {
    for (const stream of channels.values()) stream.end()
  })

  function worker(channel, stdin) {
    return {
      stdout: channels.get(channel),
      stdin,
      once: child.once.bind(child),
      get exitCode() { return child.exitCode },
      get signalCode() { return child.signalCode },
      kill() { if (!child.killed) child.kill() },
    }
  }

  // Both logical workers share one child and one startup handshake.
  return { ocr: worker("ocr", child.stdin), detector: worker("detector", new PassThrough()) }
}

async function main() {
  const { values } = parseArgs({ options: {
    video: { type: "string" },
    "screen-display": { type: "string" },
    "screen-primary": { type: "boolean", default: false },
    "screen-width": { type: "string", default: "1920" },
    "screen-height": { type: "string", default: "1080" },
    "screen-fps": { type: "string", default: "30" },
    "screen-seconds": { type: "string", default: "30" },
    profile: { type: "string" },
    config: { type: "string" },
    stride: { type: "string", default: "15" },
    "max-age-ms": { type: "string", default: "250" },
    "level-up-reserve-gold": { type: "string" },
    "xp-pilot": { type: "boolean", default: false },
    "combined-pilot": { type: "boolean", default: false },
    "auto-context": { type: "boolean", default: false },
    "scout-profile": { type: "string" },
    "augment-profile": { type: "string" },
    "planning-clip": { type: "boolean" },
    "assume-bench-space": { type: "boolean" },
    "rust-shop-guard": { type: "boolean", default: false },
  } })
  const { video, profile, config, stride, "xp-pilot": xpPilot, "combined-pilot": combinedPilot } = values
  const autoContext = values["auto-context"]
  const scoutProfile = values["scout-profile"]
  const augmentProfile = values["augment-profile"]
  const useRust = combinedPilot || xpPilot || values["rust-shop-guard"]
  const primary = values["screen-primary"]
  const display = values["screen-display"]
  const screen = primary || Boolean(display)
  if ([Boolean(video), Boolean(display), primary].filter(Boolean).length !== 1) {
    throw Error("choose exactly one source: --video CLIP, --screen-display DISPLAY, or --screen-primary")
  }
  if (!profile || !config || (xpPilot && combinedPilot)) {
    throw Error("usage: node scripts/replay-set19-hud.js (--video CLIP | --screen-display DISPLAY | --screen-primary) --profile PROFILE --config CONFIG [--planning-clip | --auto-context] [--scout-profile PROFILE] [--augment-profile PROFILE] [--xp-pilot | --combined-pilot] [--level-up-reserve-gold GOLD] [--assume-bench-space] [--stride N] [--max-age-ms MS] [--rust-shop-guard]")
  }
  if (augmentProfile && !autoContext) throw Error("--augment-profile requires --auto-context")
  if (screen && !autoContext) throw Error("screen capture requires --combined-pilot --auto-context")
  if (scoutProfile && (!video || !autoContext)) throw Error("--scout-profile requires video and automatic context")
  const maxAgeMs = Number(values["max-age-ms"])
  const readJson = async path => JSON.parse(await fs.readFile(path, "utf8"))
  const replayConfig = await readJson(config)
  if (autoContext && (!combinedPilot || values["planning-clip"] || Object.hasOwn(replayConfig, "planningWindows"))) {
    throw Error("--auto-context requires --combined-pilot and a config without manual planning windows")
  }
  if (!autoContext && !values["planning-clip"] && !(combinedPilot && replayConfig.planningWindows?.length)) {
    throw Error("confirm a self-view planning clip with --planning-clip or configure combined planning windows")
  }
  if (combinedPilot) {
    for (const action of ["buy", "roll", "xp"]) {
      if (typeof replayConfig[action] === "string") {
        replayConfig[action] = await readJson(resolve(dirname(config), replayConfig[action]))
      }
    }
  }
  const reserve = values["level-up-reserve-gold"]
  if (reserve !== undefined) {
    if (!/^\d+$/.test(reserve)) throw Error("--level-up-reserve-gold must be a non-negative integer")
    const economyConfig = combinedPilot ? replayConfig.xp : replayConfig
    if (economyConfig) economyConfig.levelUpReserveGold = Number(reserve)
  }
  const options = { assumeBenchSpace: values["assume-bench-space"], maxAgeMs }
  const decide = combinedPilot ? createHudCombinedDecider(replayConfig, options)
    : xpPilot ? createHudXpDecider(replayConfig, options) : createHudRollDecider(replayConfig, options)
  if (screen) {
    const seconds = Number(values["screen-seconds"])
    if (!Number.isSafeInteger(seconds) || seconds < 1 || seconds * 1000 + 5000 >= 2 ** 31) {
      throw Error("--screen-seconds must be a positive integer within the session timer range")
    }
    await replayHud({ ...screenWorkers(values, profile, stride), decide, maxAgeMs, autoContext,
      sessionTimeoutMs: seconds * 1000 + 5000,
      emit: record => process.stdout.write(JSON.stringify(record) + "\n") })
    return
  }
  const script = fileURLToPath(new URL("./read-set19-vod-hud.py", import.meta.url))
  const readerArgs = [script, "--video", video, "--profile", profile, "--stride", stride]
  if (useRust) readerArgs.push("--sync-playback")
  const ocr = spawn("python3", readerArgs, {
    stdio: [useRust ? "pipe" : "ignore", "pipe", "inherit"],
    env: { OMP_THREAD_LIMIT: "1", ...process.env },
  })
  const detector = useRust ? spawn("python3", [fileURLToPath(new URL("./detect-set19-shop.py", import.meta.url)),
    "--video", video, "--profile", profile, "--sync-playback",
    ...(combinedPilot || xpPilot ? ["--track-economy"] : []),
    ...(autoContext ? ["--track-context"] : []),
    ...(augmentProfile ? ["--augment-profile", augmentProfile] : []),
    ...(scoutProfile ? ["--scout-profile", scoutProfile, "--prepare-context-ms", String(scoutLookaheadMs)] : []),
    ...(combinedPilot || replayConfig.purchaseMode === "visible_bench" ? ["--track-bench"] : [])],
    { stdio: ["pipe", "pipe", "inherit"] }) : undefined
  await replayHud({ ocr, detector, decide, maxAgeMs, autoContext,
    scoutSettings: scoutProfile ? replayConfig.positioning ?? {} : undefined,
    emit: record => process.stdout.write(JSON.stringify(record) + "\n") })
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  main().catch(error => {
    console.error(error.message)
    process.exitCode = 1
  })
}
