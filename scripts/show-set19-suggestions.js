import { closeSync, openSync, readFileSync, writeSync } from "node:fs"
import { createInterface } from "node:readline"
import { parseArgs } from "node:util"

const catalog = JSON.parse(readFileSync(new URL("../src/data/set19-hud.json", import.meta.url), "utf8"))
const unitNames = new Map(catalog.champions.map(({ id, name }) => [id, name]))
const text = value => String(value).replace(/[\x00-\x1f\x7f-\x9f]/g, " ")
const name = id => text(unitNames.get(id) ?? id)
const cardTitle = "TFT Coach · Set 19"

function formatSuggestion(event) {
  const { action, unitId, slot, targetId, xpRemaining, from, to, goldCost, at, stateRevision,
    evidenceIds, scoutEvidence, opponentId, assumptions } = event
  let title
  switch (action) {
    case "buy":
      title = `Buy ${name(unitId)} · Shop slot ${slot}`
      break
    case "roll":
      title = `Roll once · Target ${name(targetId)}`
      break
    case "xp":
      title = `Buy XP once · ${xpRemaining} XP to next level`
      break
    case "position":
      title = `Move ${name(unitId)} · Row ${from.row + 1}, column ${from.col + 1} → row ${to.row + 1}, column ${to.col + 1}`
      break
    default: return null
  }
  const lines = [text(title), action === "position" ? "No gold cost" : `Cost ${text(goldCost)} gold`,
    `${action === "position" ? "Self-board" : "HUD"} frame ${at.frame} · PTS ${text(at.pts)} · Revision ${stateRevision}`]
  if (evidenceIds?.length) lines.push(`Evidence ${evidenceIds.map(text).join(", ")}`)
  if (assumptions?.benchSpace === "assumed") lines.push("Bench space assumed")
  if (scoutEvidence) {
    const { id, beforeAt, afterAt } = scoutEvidence
    lines.push(`If facing ${text(opponentId)}`,
      `Scouted ${name(id)} · frame ${text(beforeAt.frame)} (PTS ${text(beforeAt.pts)}) → frame ${text(afterAt.frame)} (PTS ${text(afterAt.pts)})`)
  }
  return lines.join("\n")
}

async function displaySuggestions() {
  const { stdin, stdout } = process
  const { values } = parseArgs({ options: {
    "live-clock": { type: "boolean" }, timings: { type: "string" }, help: { type: "boolean" },
  } })
  if (stdin.isTTY || values.help) {
    stdout.write("Usage: node scripts/replay-set19-hud.js [options] | node scripts/show-set19-suggestions.js [--live-clock] [--timings NEW.jsonl]\n")
    return
  }

  const live = values["live-clock"]
  if (values.timings && !live) throw Error("--timings requires --live-clock and a same-host live pipe")
  const timingFile = values.timings ? openSync(values.timings, "wx") : undefined
  const interactive = stdout.isTTY && process.env.TERM !== "dumb"
  const draw = (body, done) => stdout.write(interactive ? `\x1b[H\x1b[J${cardTitle}\n\n${body}\n` : `${body}\n\n`, done)
  const lines = createInterface({ input: stdin, crlfDelay: Infinity })
  let latestRevision = -1
  let active
  let expiry

  function withdraw(reason) {
    if (!active) return
    clearTimeout(expiry)
    active = undefined
    draw(`No active suggestion · ${text(reason).replaceAll("_", " ")}`)
  }

  function scheduleExpiry(event, remaining) {
    clearTimeout(expiry)
    active.deadline = performance.now() + remaining
    active.sourceDeadline = event.validUntilMediaMs
    expiry = setTimeout(() => withdraw("state_expired"), Math.ceil(remaining))
  }

  function stop(signal) {
    process.exitCode = signal === "SIGINT" ? 130 : 143
    lines.close()
    stdin.destroy()
  }

  process.once("SIGINT", stop)
  process.once("SIGTERM", stop)
  if (interactive) {
    stdout.write("\x1b[?1049h")
    draw("No active suggestion")
  }

  try {
    for await (const line of lines) {
      if (!line.trim()) continue
      const receivedAtMs = Date.now()
      const event = JSON.parse(line)
      if (active && performance.now() >= active.deadline) withdraw("state_expired")
      if (event.type === "invalidate") {
        if (active && event.suggestionFrame === active.frame &&
            (event.stateRevision === undefined || event.stateRevision === active.revision) &&
            event.emittedAtMediaMs >= active.emittedAtMediaMs) withdraw(event.reason)
        continue
      }
      if (!Number.isFinite(event.emittedAtMediaMs) || !Number.isFinite(event.validUntilMediaMs) ||
          event.validUntilMediaMs <= event.emittedAtMediaMs) continue
      const issuedLifetimeMs = event.validUntilMediaMs - event.emittedAtMediaMs
      if (live && (!Number.isFinite(event.emittedAtMs) || event.emittedAtMs > receivedAtMs)) continue
      const remaining = issuedLifetimeMs - (live ? receivedAtMs - event.emittedAtMs : 0)
      if (remaining <= 0) continue
      if (event.type === "suggestionRefresh") {
        if (active && event.suggestionFrame === active.frame && event.stateRevision === active.revision &&
            event.emittedAtMediaMs >= active.emittedAtMediaMs && event.emittedAtMediaMs < active.sourceDeadline &&
            event.validUntilMediaMs > active.sourceDeadline) scheduleExpiry(event, remaining)
        continue
      }
      if (event.type !== "suggestion" || !Number.isInteger(event.at?.frame) ||
          !Number.isInteger(event.stateRevision) || event.stateRevision <= latestRevision) continue
      const card = formatSuggestion(event)
      if (!card) continue
      latestRevision = event.stateRevision
      active = { frame: event.at.frame, revision: latestRevision, emittedAtMediaMs: event.emittedAtMediaMs }
      scheduleExpiry(event, remaining)
      if (timingFile === undefined) {
        draw(card)
      } else {
        await new Promise((resolve, reject) => draw(card, error => error ? reject(error) : resolve()))
        const { emittedAtMs, stateRevision, at, action } = event
        const written = { type: "suggestionWritten", frame: at.frame, pts: at.pts, stateRevision, action,
          emittedAtMs, receivedAtMs, writtenAtMs: Date.now(), output: interactive ? "tty" : "stream" }
        writeSync(timingFile, JSON.stringify(written) + "\n")
      }
    }
  } finally {
    withdraw("stream_ended")
    if (interactive) stdout.write("\x1b[?1049l")
    process.off("SIGINT", stop)
    process.off("SIGTERM", stop)
    if (timingFile !== undefined) closeSync(timingFile)
  }
}

displaySuggestions().catch(error => {
  console.error(`TFT Coach display: ${error.message}`)
  process.exitCode = 1
})
