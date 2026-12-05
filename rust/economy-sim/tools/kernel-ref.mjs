import { createHash } from "node:crypto"
import { execFileSync } from "node:child_process"
import { readFileSync } from "node:fs"
import {
  ARMS, PROFILE, countTargets, makeScenario, rngFor, runScenario, simulateArm,
} from "../reference/simulation.js"

export const REFERENCE_COMMIT = "c80d2fd18f2c2e29b865b39162267b3a9d4bca6c"
export const SCHEMA = "tft.economy-kernel.v1"
export const REFERENCE_BODY_SHA256 = "e1de65412de077bf499d80252d4b04ebb704f9e5bfa8eced0fa6868c619854c0"

export { ARMS, PROFILE, countTargets, makeScenario, rngFor, runScenario, simulateArm }

export function assertVendoredBody() {
  const local = readFileSync(new URL("../reference/simulation.js", import.meta.url), "utf8")
  const localBody = local.split("\n").filter(line => !line.startsWith("import ")).join("\n").trim()
  const localHash = sha256(localBody)
  if (localHash !== REFERENCE_BODY_SHA256) {
    throw Error(`vendored simulation body hash ${localHash} != ${REFERENCE_BODY_SHA256}`)
  }
  const upstream = execFileSync("git", [
    "show", `${REFERENCE_COMMIT}:scripts/economy-pilot/simulation.js`,
  ], { encoding: "utf8" })
  const upstreamBody = upstream.split("\n").filter(line => !line.startsWith("import ")).join("\n").trim()
  if (upstreamBody !== localBody) {
    throw Error("vendored simulation.js body drifted from the reference commit")
  }
}

export function sha256(text) {
  return createHash("sha256").update(text).digest("hex")
}

export function profileHeader(profile) {
  return {
    label: profile.label,
    reserve: profile.reserve,
    scenarioReserve: profile.scenarioReserve,
    refreshCost: profile.refreshCost,
    xpPerBuy: profile.xpPerBuy,
    xpCost: profile.xpCost,
    shopSize: profile.shopSize,
  }
}

export function runRows(seed, from, to, trials, profile = PROFILE) {
  const rows = []
  for (let id = from; id < to; id++) rows.push(runScenario(seed, id, trials, profile))
  return rows
}

export function batchDocument({ seed, from, to, trials, profile = PROFILE, rows }) {
  const rowsJson = JSON.stringify(rows)
  return {
    schema: SCHEMA,
    referenceCommit: REFERENCE_COMMIT,
    seed,
    from,
    to,
    trials,
    threads: 1,
    profile: profileHeader(profile),
    rowsSha256: sha256(rowsJson),
    rows,
  }
}
