import assert from "node:assert/strict"
import test from "node:test"
import { fetchRiotTftMatch, normalizeRiotTftMatch, MAX_RIOT_MATCH_BYTES } from "./riotPostmatch.js"

function sample(overrides = {}) {
  return {
    metadata: {match_id: "VN2_234", data_version: "5", participants: ["account-a", "account-b"]},
    info: {game_datetime: 1760000000000, game_length: 2100.25, tft_set_number: 18,
      game_version: "TFT Unreal Version 16.23.1234.1", queue_id: 1100, queueId: 1100,
      participants: [
        {puuid: "account-b", placement: 1, level: 9, riotIdGameName: "do-not-copy"},
        {puuid: "account-a", placement: 2, level: 8, last_round: 32, gold_left: 0,
          units: [{character_id: "DA_UNIT", tier: 2, itemNames: ["TEST_ITEM"]}],
          traits: [{name: "TEST_TRAIT", num_units: 3, tier_current: 1}], augments: []},
      ], ...overrides},
  }
}

const options = {matchAlias: "match-fixture", participantPuuid: "account-a", label: "synthetic"}

test("records the selected participant and build independently of ordering and patch", () => {
  const report = normalizeRiotTftMatch(Buffer.from(JSON.stringify(sample())), options)
  assert.equal(report.player.placement, 2)
  assert.equal(report.player.goldLeft, 0)
  assert.deepEqual(report.player.units, [{id: "DA_UNIT", stars: 2, items: ["TEST_ITEM"]}])
  assert.deepEqual(report.player.augments, [])
  assert.equal(report.clientBuild, "16.23.1234.1")
  assert.equal(report.patch, null)
  assert.match(report.source.evidenceId, /^sha256:[a-f0-9]{64}$/)
  assert.doesNotMatch(JSON.stringify(report), /account-a|account-b|do-not-copy|VN2_234/)
})

test("keeps build placeholders and omitted optional fields unknown", () => {
  const fake = sample({game_version: "TFT Unreal Version ?.?.?.?",
    participants: [{puuid: "account-a", placement: 1, units: [{character_id: "DA_UNIT"}]},
      {puuid: "account-b", placement: 2}]})
  const summary = normalizeRiotTftMatch(Buffer.from(JSON.stringify(fake)), options)
  assert.equal(summary.clientBuildStatus, "unknown")
  assert.equal(summary.player.augments, null)
  assert.deepEqual(summary.player.units, [{id: "DA_UNIT", stars: null, items: null}])
  assert.throws(() => normalizeRiotTftMatch(Buffer.from(JSON.stringify(fake)), {...options, matchAlias: "VN2_234"}),
    /pseudonymous/)
  assert.throws(() => normalizeRiotTftMatch(Buffer.from(JSON.stringify(fake)), {...options, participantPuuid: "missing"}),
    /not present/)
  assert.throws(() => normalizeRiotTftMatch(Buffer.from(JSON.stringify(sample({queueId: 1160}))), options),
    /conflicting queue/)
})

test("fetches one explicit match from the fixed regional host without redirecting the key", async () => {
  const body = JSON.stringify(sample())
  const request = async (url, options) => {
    assert.equal(url, "https://asia.api.riotgames.com/tft/match/v1/matches/VN2_234")
    assert.equal(options.headers["X-Riot-Token"], "TEST-key")
    assert.equal(options.redirect, "error")
    return new Response(body, {headers: {"content-type": "application/json; charset=utf-8"}})
  }
  const args = {region: "asia", matchId: "VN2_234", apiKey: "TEST-key", request}
  assert.equal((await fetchRiotTftMatch(args)).toString(), body)
  await assert.rejects(fetchRiotTftMatch({...args, region: "example.org"}), /route/)
  await assert.rejects(fetchRiotTftMatch({...args, request: async () => new Response("private-key", {status: 403})}),
    /HTTP 403/)
  await assert.rejects(fetchRiotTftMatch({...args, request: async () => new Response(body, {
    headers: {"content-type": "application/json", "content-length": String(MAX_RIOT_MATCH_BYTES + 1)},
  })}), /bounded JSON/)
  const headers = {"content-type": "application/json"}
  await assert.rejects(fetchRiotTftMatch({...args, request: async () => new Response(" ".repeat(MAX_RIOT_MATCH_BYTES + 1), {headers})}),
    /exceeded 4 MiB/)
  await assert.rejects(fetchRiotTftMatch({...args, matchId: "VN2_235"}), /HTTPS request failed/)
  await assert.rejects(fetchRiotTftMatch({...args, matchId: "VN2_235", request: async () => new Response(body, {headers})}),
    /identity differs/)
})
