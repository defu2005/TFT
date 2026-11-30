import { createHash } from "node:crypto"
import { existsSync, lstatSync, mkdirSync, readFileSync, realpathSync, writeFileSync } from "node:fs"
import { dirname, join, resolve } from "node:path"
import { fetchRiotTftMatch, MAX_RIOT_MATCH_BYTES, normalizeRiotTftMatch } from "../src/ingest/riotPostmatch.js"

function evidenceDirectory(path) {
  const directory = resolve(path)
  mkdirSync(directory, {recursive: true})
  const actual = realpathSync(directory)
  for (let folder = actual; ; folder = dirname(folder)) {
    if (existsSync(join(folder, ".git"))) throw new Error("Save raw Riot responses outside Git worktrees.")
    if (folder === dirname(folder)) return actual
  }
}

try {
  const [command, ...args] = process.argv.slice(2)
  if (command === "fetch" && args.length === 3) {
    const [region, matchId, output] = args
    const destination = evidenceDirectory(output)
    const bytes = await fetchRiotTftMatch({region, matchId, apiKey: process.env.RIOT_API_KEY})
    const digest = createHash("sha256").update(bytes).digest("hex")
    const filename = "riot-tft-match-" + digest + ".json"
    writeFileSync(join(destination, filename), bytes, {flag: "wx", mode: 0o600})
    console.log(JSON.stringify({file: filename, sha256: digest, bytes: bytes.length}))
  } else if (command === "normalize" && args.length === 3) {
    const [path, matchAlias, label] = args
    const stat = lstatSync(path)
    if (!stat.isFile() || stat.size > MAX_RIOT_MATCH_BYTES) throw new Error("Expected a bounded local JSON response.")
    const bytes = readFileSync(path)
    const summary = normalizeRiotTftMatch(bytes, {matchAlias, participantPuuid: process.env.TFT_MATCH_PUUID, label})
    console.log(JSON.stringify(summary, null, 2))
  } else {
    throw new Error("Usage: node scripts/riot-postmatch.js fetch REGION MATCH_ID EVIDENCE_DIR | normalize RAW.json MATCH_ALIAS real|synthetic")
  }
} catch (error) {
  console.error(error.message)
  process.exitCode = 1
}
