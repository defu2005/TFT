// In a disposable oracle process, simulate faults at the static roster file read.
import fs from "node:fs"
import path from "node:path"

const readFileSync = fs.readFileSync
fs.readFileSync = function (file, ...args) {
  if (typeof file === "string" && path.basename(file) === "set17.json") {
    if (process.env.MCP_TEST_SET17_FAULT === "malformed") return "{"
    return readFileSync(path.join(path.dirname(process.env.TFT_LOG), "missing-set17.json"), ...args)
  }
  return readFileSync(file, ...args)
}
