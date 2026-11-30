"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "owned.js"), "utf8");
const start = source.indexOf("function ownedValidateLiveAnalysis(report)");
const end = source.indexOf("function ownedValidateAnalysis(report)", start);
assert.ok(start >= 0 && end > start);
const validate = vm.runInNewContext(source.slice(start, end) + "\nownedValidateLiveAnalysis");
const sample = {
  schema: "tft.lab.lldb-session.v1", kind: "lldb_live", scope: "debugger_session_metadata",
  raw_capture: false, tool_version: "LLDB test", truncated: false,
  columns: ["category", "id", "name", "detail"],
  rows: [["thread", "9007199254740993", null, "stop_reason=3"], ["module", "0", "libdemo.so", "abcd"]],
  session: {package_declared_by_operator: "org.example.app", pid: "42", lldb_process_id: "7",
    stop_id: "2", platform: "remote-android", triple: "aarch64-unknown-linux-android",
    plugin: "gdb-remote", live_check: "lldb_live_session_api", exported_at: "2026-11-30T06:46:00+00:00",
    state: "stopped", threads_reported: 1, modules_reported: 1, unavailable_entries: 0,
    package_ownership_verified: false}
};
assert.equal(validate(sample).rows[0][1], "9007199254740993");
const invalid = [
  r => r.raw_capture = true, r => r.session.pid = "0", r => r.session.state = "running",
  r => r.session.package_ownership_verified = true, r => r.rows.push(r.rows[0]), r => r.truncated = true,
  r => r.rows[1][1] = "99", r => r.session.modules_reported = 2
];
for (const modify of invalid) {
  const report = structuredClone(sample);
  modify(report);
  assert.throws(() => validate(report));
}
console.log("9/9 LLDB report validation checks passed");
