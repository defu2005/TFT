// Redirect only the pinned Set 17 read in the disposable Node oracle process.
import fs from "node:fs"
import path from "node:path"

const readFileSync = fs.readFileSync
fs.readFileSync = function (file, ...args) {
  if (typeof file === "string" && path.basename(file) === "set17.json") {
    return readFileSync(process.env.MCP_TEST_SET17_PATH, ...args)
  }
  return readFileSync(file, ...args)
}
