#!/usr/bin/env node
import { readFileSync } from "node:fs"
import { parseArgs } from "node:util"
import { augmentCandidates } from "../src/engine/augmentCandidates.js"

function uniqueFrames(rows, type) {
  const records = rows.filter(row => row.type === type)
  const indexed = new Map(records.map(row => [row.frame, row]))
  if (indexed.size !== records.length) throw Error(`duplicate ${type} frame`)
  return indexed
}

function evaluate(fixture, rows) {
  const start = rows.find(row => row.type === "playbackStart")
  const { time_base: timeBase, first_pts: firstPts } = fixture.source
  if (start?.firstPts !== firstPts || start.timeBase?.join("/") !== timeBase.join("/")) {
    throw Error("trace clock differs from fixture")
  }
  const observations = uniqueFrames(rows, "augmentObservation")
  const contexts = uniqueFrames(rows, "contextObservation")
  const snapshots = new Map(fixture.snapshots.map(snapshot => [snapshot.id, snapshot]))
  const candidates = new Map()
  const panelChecks = []
  const offerChecks = []
  for (const snapshot of snapshots.values()) {
    const { frame, pts } = snapshot.at
    const row = observations.get(frame)
    const context = contexts.get(frame)
    if (row?.pts !== pts || row.timeBase?.join("/") !== timeBase.join("/") || context?.pts !== pts ||
        context.timeBase?.join("/") !== timeBase.join("/")) throw Error(`missing or mismatched trace at frame ${frame}`)
    const actions = augmentCandidates(row, context)
    candidates.set(snapshot.id, actions)
    const locked = snapshot.self.augment_offer.value
    if (locked === null) {
      panelChecks.push({ frame, candidates: actions.length, passed: actions.length === 0 })
      continue
    }
    const expected = locked.flatMap((entry, index) => {
      const name = entry.identity.value?.display_name
      if (entry.identity.status !== "observed" || !name) return []
      const select = ["augment_selection", index + 1, name]
      return entry.reroll_available.status === "observed" && entry.reroll_available.value === true
        ? [select, ["augment_reroll", index + 1, name]] : [select]
    })
    const observed = actions.map(item => [item.action, item.slot, item.identity.display_name])
    offerChecks.push({ frame, candidates: actions.length, passed: JSON.stringify(expected) === JSON.stringify(observed) })
  }

  const actions = fixture.events.filter(event => event.status === "observed" &&
    ["augment_selection", "augment_reroll"].includes(event.type)).map(event => {
    const available = candidates.get(event.before_snapshot_id)
    const before = snapshots.get(event.before_snapshot_id)
    if (!before || !available || event.timing.kind !== "bounded" || before.at.pts > event.timing.from.pts) {
      throw Error(`missing causal before-state for ${event.id}`)
    }
    const slot = event.details.augment_slot.value
    // A reroll's label names its resulting card. Only a selection can be checked by identity before the action.
    const name = event.type === "augment_selection" ? event.details.identity.value.display_name : null
    const passed = available.some(item => item.action === event.type && item.slot === slot &&
      (name === null || item.identity.display_name === name))
    return { id: event.id, frame: before.at.frame, action: event.type, slot, candidates: available.length, passed }
  })
  if (!actions.length || !panelChecks.length) throw Error("fixture lacks action or panel closure labels")
  return { actions, offerChecks, panelChecks, passed: [...actions, ...offerChecks, ...panelChecks].every(row => row.passed) }
}

try {
  const { values } = parseArgs({ options: { fixture: { type: "string" }, trace: { type: "string" } } })
  if (!values.fixture || !values.trace) throw Error("usage: node scripts/evaluate-augment-candidates.js --fixture INPUT --trace REPLAY")
  const fixture = JSON.parse(readFileSync(values.fixture, "utf8"))
  const rows = readFileSync(values.trace, "utf8").split(/\r?\n/).filter(line => line.trim()).map(line => JSON.parse(line))
  const result = evaluate(fixture, rows)
  console.log(JSON.stringify(result, null, 2))
  if (!result.passed) process.exitCode = 1
} catch (error) {
  console.error(error.message)
  process.exitCode = 1
}
