import { spawn } from "node:child_process"
import { readFile } from "node:fs/promises"
import { fileURLToPath } from "node:url"
import { replayRealtime } from "../src/replay/realtimeReplay.js"

const fixtureUrl = new URL("../src/data/fixtures/set19-replay.demo.json", import.meta.url)
const rendererPath = fileURLToPath(new URL("./show-set19-suggestions.js", import.meta.url))

async function preview() {
  const { input, config } = JSON.parse(await readFile(fixtureUrl, "utf8"))
  if (input.data_kind !== "synthetic" || config.dataKind !== "synthetic") {
    throw new Error("Replay Preview requires the bundled synthetic fixture")
  }

  // Keep the card and its withdrawal in the terminal transcript.
  const renderer = spawn(process.execPath, [rendererPath], {
    env: { ...process.env, TERM: "dumb" },
    stdio: ["pipe", "inherit", "inherit"],
  })
  const rendered = new Promise((resolve, reject) => {
    renderer.once("error", reject)
    renderer.stdin.on("error", reject)
    renderer.once("close", (code, signal) => {
      if (code === 0) resolve()
      else reject(new Error(`suggestion renderer exited with ${signal ?? code}`))
    })
  })

  let stateRevision = 0
  let suggestionFrame
  const replay = replayRealtime(input, config, event => {
    // Adapt replay timestamps and identity to the terminal renderer's input.
    const emittedAtMediaMs = event.mediaTimeMs
    if (event.type === "suggestion") {
      suggestionFrame = event.at.frame
      renderer.stdin.write(JSON.stringify({ ...event, emittedAtMediaMs, stateRevision: ++stateRevision }) + "\n")
    } else if (suggestionFrame !== undefined && (event.type === "invalidate" || event.type === "abstain")) {
      renderer.stdin.write(JSON.stringify({
        type: "invalidate", reason: event.reason, emittedAtMediaMs, stateRevision, suggestionFrame,
      }) + "\n")
      suggestionFrame = undefined
    }
  }).finally(() => renderer.stdin.end())

  try {
    await Promise.all([rendered, replay])
  } catch (error) {
    renderer.kill()
    throw error
  }
}

preview().catch(error => {
  console.error(`TFT Replay Preview: ${error.message}`)
  process.exitCode = 1
})
