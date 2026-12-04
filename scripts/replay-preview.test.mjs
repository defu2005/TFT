import assert from "node:assert/strict"
import { execFile } from "node:child_process"
import test from "node:test"
import { fileURLToPath } from "node:url"
import { promisify } from "node:util"

const previewPath = fileURLToPath(new URL("./replay-preview.mjs", import.meta.url))

test("synthetic replay shows and withdraws all three cards in order", async () => {
  const { stdout } = await promisify(execFile)(process.execPath, [previewPath], { timeout: 15_000 })
  assert.deepEqual(stdout.match(/^(?:Buy |Roll once|No active suggestion).*/gm), [
    "Buy fixture-carry · Shop slot 1",
    "No active suggestion · buy",
    "Roll once · Target fixture-carry",
    "No active suggestion · state expired",
    "Buy XP once · 8 XP to next level",
    "No active suggestion · state expired",
  ])
})
