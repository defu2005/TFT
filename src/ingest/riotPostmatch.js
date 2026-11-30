import { createHash } from "node:crypto"

export const MAX_RIOT_MATCH_BYTES = 4 * 1024 * 1024
const regions = new Set(["americas", "asia", "europe"])
const token = value => typeof value === "string" && /^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$/.test(value)
const account = value => typeof value === "string" && /^[A-Za-z0-9_-]{1,128}$/.test(value)
const integer = (value, min = 0, max = Number.MAX_SAFE_INTEGER) =>
  Number.isSafeInteger(value) && value >= min && value <= max
const object = value => value !== null && typeof value === "object" && !Array.isArray(value)

function requireMatch(condition, reason) {
  if (!condition) throw new Error("Riot TFT match: " + reason)
}

function parseBody(bytes) {
  requireMatch(bytes instanceof Uint8Array && bytes.byteLength > 0 && bytes.byteLength <= MAX_RIOT_MATCH_BYTES,
    "expected a nonempty response within 4 MiB")
  let value
  try {
    value = JSON.parse(new TextDecoder("utf-8", {fatal: true}).decode(bytes))
  } catch {
    throw new Error("Riot TFT match: invalid UTF-8 JSON")
  }
  requireMatch(object(value?.metadata) && object(value.info) && token(value.metadata.match_id),
    "invalid match envelope")
  return value
}

function optionalInteger(value, name, min = 0, max = Number.MAX_SAFE_INTEGER) {
  if (value == null) return null
  requireMatch(integer(value, min, max), "invalid " + name)
  return value
}

function optionalSeconds(value, name) {
  if (value == null) return null
  requireMatch(typeof value === "number" && Number.isFinite(value) && value >= 0 &&
    value <= Number.MAX_SAFE_INTEGER / 1000, "invalid " + name)
  return value
}

function optionalList(value, name, mapper) {
  if (value == null) return null
  requireMatch(Array.isArray(value) && value.length <= 100, "invalid " + name)
  return value.map(mapper)
}

function identifier(value) {
  requireMatch(token(value), "invalid game content identifier")
  return value
}

function readUnit(unit) {
  requireMatch(object(unit), "invalid end-of-match unit")
  return {id: identifier(unit.character_id), stars: optionalInteger(unit.tier, "unit star level", 1),
    items: optionalList(unit.itemNames, "unit item names", identifier)}
}

function readTrait(trait) {
  requireMatch(object(trait), "invalid end-of-match trait")
  return {id: identifier(trait.name), units: optionalInteger(trait.num_units, "trait unit count"),
    tier: optionalInteger(trait.tier_current, "trait tier")}
}

function clientBuild(value) {
  const match = typeof value === "string" &&
    /^(?:TFT Unreal )?Version ([0-9]+(?:\.[0-9]+){2,5})(?:\s|$)/.exec(value)
  return match ? match[1] : null
}

export function normalizeRiotTftMatch(bytes, {matchAlias, participantPuuid, label, expectedMatchId} = {}) {
  requireMatch(token(matchAlias) && account(participantPuuid) && ["real", "synthetic"].includes(label),
    "a match alias, participant selector and explicit data label are required")
  const {metadata, info} = parseBody(bytes)
  if (expectedMatchId !== undefined) requireMatch(metadata.match_id === expectedMatchId, "match identity differs from the requested match")
  requireMatch(token(metadata.data_version) && Array.isArray(metadata.participants) && metadata.participants.length > 0 &&
    metadata.participants.length <= 100 && metadata.participants.every(account) &&
    new Set(metadata.participants).size === metadata.participants.length, "invalid participant metadata")
  requireMatch(Array.isArray(info.participants) && info.participants.length === metadata.participants.length &&
    info.participants.every(row => object(row) && account(row.puuid)) &&
    new Set(info.participants.map(row => row.puuid)).size === info.participants.length &&
    info.participants.every(row => metadata.participants.includes(row.puuid)), "participant list differs from metadata")
  requireMatch(!metadata.participants.includes(matchAlias) && matchAlias !== metadata.match_id,
    "use a pseudonymous match alias")
  const player = info.participants.find(row => row.puuid === participantPuuid)
  requireMatch(player, "selected participant is not present in match")
  const snakeQueue = optionalInteger(info.queue_id, "queue ID")
  const camelQueue = optionalInteger(info.queueId, "queue ID")
  requireMatch(snakeQueue === null || camelQueue === null || snakeQueue === camelQueue, "conflicting queue IDs")
  const build = clientBuild(info.game_version)
  return {
    schema: "tft.postmatch.v1", matchId: matchAlias, label,
    source: {kind: "api", version: "tft-match-v1", dataVersion: metadata.data_version,
      evidenceId: "sha256:" + createHash("sha256").update(bytes).digest("hex")},
    set: optionalInteger(info.tft_set_number, "set number", 1),
    clientBuild: build,
    clientBuildStatus: build !== null ? "reported" : "unknown",
    patch: null,
    queueId: snakeQueue ?? camelQueue,
    gameDatetimeMs: optionalInteger(info.game_datetime, "game timestamp"),
    durationSeconds: optionalSeconds(info.game_length, "game duration"),
    player: {
      placement: optionalInteger(player.placement, "placement", 1, info.participants.length),
      finalLevel: optionalInteger(player.level, "final level", 1),
      lastRoundOrdinal: optionalInteger(player.last_round, "last round"),
      goldLeft: optionalInteger(player.gold_left, "gold left"),
      timeEliminatedSeconds: optionalSeconds(player.time_eliminated, "elimination time"),
      units: optionalList(player.units, "units", readUnit),
      traits: optionalList(player.traits, "traits", readTrait),
      augments: optionalList(player.augments, "augments", identifier),
    },
  }
}

export async function fetchRiotTftMatch({region, matchId, apiKey, request = fetch}) {
  requireMatch(regions.has(region) && typeof matchId === "string" && /^[A-Z0-9]{2,8}_\d{1,24}$/.test(matchId),
    "invalid regional route or match ID")
  requireMatch(typeof apiKey === "string" && apiKey.length > 0 && apiKey.length <= 256 && /^[A-Za-z0-9-]+$/.test(apiKey),
    "set a Riot API key in the local environment")
  const url = "https://" + region + ".api.riotgames.com/tft/match/v1/matches/" + matchId
  let response
  try {
    response = await request(url, {headers: {"X-Riot-Token": apiKey, Accept: "application/json"},
      redirect: "error", signal: AbortSignal.timeout(10000)})
  } catch {
    throw new Error("Riot TFT match: HTTPS request failed or timed out")
  }
  if (!response.ok) throw new Error("Riot TFT match: HTTP " + response.status)
  const type = response.headers.get("content-type")?.split(";")[0].trim().toLowerCase()
  const length = Number(response.headers.get("content-length") ?? 0)
  requireMatch(type === "application/json" && Number.isFinite(length) && length >= 0 &&
    length <= MAX_RIOT_MATCH_BYTES && response.body, "expected a bounded JSON response")
  const reading = response.body.getReader()
  const chunks = []
  let size = 0
  try {
    while (true) {
      const {value, done} = await reading.read()
      if (done) break
      size += value.byteLength
      requireMatch(size <= MAX_RIOT_MATCH_BYTES, "response exceeded 4 MiB")
      chunks.push(value)
    }
  } catch (error) {
    await reading.cancel().catch(() => {})
    if (size > MAX_RIOT_MATCH_BYTES) throw error
    throw new Error("Riot TFT match: response body read failed or timed out")
  } finally {
    reading.releaseLock()
  }
  const bytes = Buffer.concat(chunks, size)
  requireMatch(parseBody(bytes).metadata.match_id === matchId, "match identity differs from the requested match")
  return bytes
}
