import { isDeepStrictEqual } from "node:util"
import { assessEconomyFields, auditObservations } from "./observations.js"

const fields = ["gold", "level", "hp", "stage", "round", "xp", "phase", "shop"]
const expires = new Set(["observed", "estimated", "conflict"])

function resolveField(readings, timeMs, maxAgeMs) {
  const evaluated = readings.map(reading => ({
    ...reading,
    status: expires.has(reading.status) && timeMs - reading.timeMs > maxAgeMs ? "stale" : reading.status,
  }))
  const observed = evaluated.filter(reading => reading.status === "observed")
  const estimated = evaluated.filter(reading => reading.status === "estimated")
  const conflicting = evaluated.filter(reading => reading.status === "conflict")
  if (conflicting.length || observed.some(reading => !isDeepStrictEqual(reading.value, observed[0].value))) {
    return result("conflict", null, [...conflicting, ...observed])
  }
  if (observed.length) return result("observed", observed[0].value, observed)
  if (estimated.length && estimated.every(reading => isDeepStrictEqual(reading.value, estimated[0].value))) {
    return result("estimated", estimated[0].value, estimated)
  }
  if (estimated.length) return result("conflict", null, estimated)
  const stale = evaluated.filter(reading => reading.status === "stale")
  if (stale.length) return result("stale", null, stale)
  if (evaluated.length && evaluated.every(reading => reading.status === "unsupported")) {
    return result("unsupported", null, evaluated)
  }
  return result("unknown", null, evaluated)
}

function result(status, value, readings) {
  return {
    status,
    value: value === null ? null : structuredClone(value),
    evidence: readings.map(({source, timeMs, sequence, status}) => ({...source, timeMs, sequence, status})),
  }
}

/** Reduce one match into offline snapshots at record times and observed expiration times. */
export function* observationTimeline(records, {maxAgeMs, alignedMatchClock = false} = {}) {
  if (!Number.isSafeInteger(maxAgeMs) || maxAgeMs < 0) {
    throw new Error("timeline: specify a nonnegative maxAgeMs")
  }
  const audit = auditObservations(records, {allowDeltas: true})
  const first = records[0]
  if (audit.matches !== 1 || records.some(record => record.timeBasis !== first.timeBasis)) {
    throw new Error("timeline: expected one match and one clock basis")
  }
  if (audit.streams > 1 && (!alignedMatchClock || first.timeBasis !== "match")) {
    throw new Error("timeline: multiple streams require an explicitly aligned match clock")
  }
  const ordered = records.slice().sort((a, b) => {
    const left = a.source.streamId
    const right = b.source.streamId
    return a.timeMs - b.timeMs || (left < right ? -1 : left > right ? 1 : a.sequence - b.sequence)
  })
  const lastTime = ordered.at(-1).timeMs
  const checkpoints = new Set()
  for (const record of ordered) {
    checkpoints.add(record.timeMs)
    if (lastTime - record.timeMs > maxAgeMs && Object.values(record.fields).some(field => expires.has(field.status))) {
      checkpoints.add(record.timeMs + maxAgeMs + 1)
    }
  }

  const streams = new Map()
  let set = null
  let patch = null
  let index = 0
  let previous
  for (const timeMs of [...checkpoints].sort((a, b) => a - b)) {
    const start = index
    while (ordered[index]?.timeMs === timeMs) {
      const record = ordered[index++]
      set ??= record.set
      patch ??= record.patch
      const streamId = record.source.streamId
      if (!streams.has(streamId)) streams.set(streamId, new Map())
      const values = streams.get(streamId)
      for (const [name, field] of Object.entries(record.fields)) {
        values.set(name, {...field, source: record.source, timeMs, sequence: record.sequence})
      }
    }
    const resolved = Object.fromEntries(fields.map(name => [
      name, resolveField([...streams.values()].flatMap(stream => stream.has(name) ? [stream.get(name)] : []),
                         timeMs, maxAgeMs),
    ]))
    // An overwritten reading's scheduled expiration may have no effect on the current snapshot.
    if (start === index && isDeepStrictEqual(previous, resolved)) continue
    previous = structuredClone(resolved)
    yield {
      schema: "tft.observation.timeline.v1", matchId: first.matchId, label: first.label,
      timeBasis: first.timeBasis, timeMs, set, patch, maxAgeMs,
      fields: resolved, readiness: assessEconomyFields(resolved, set, patch),
    }
  }
}
