// Chạy bộ kiểm baseline trên máy hiện tại. Không tải VOD, không đọc secret.
import { spawn, spawnSync } from "node:child_process"
import fs from "node:fs"
import os from "node:os"
import path from "node:path"
import { fileURLToPath } from "node:url"

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..")
const VERSIONS = JSON.parse(fs.readFileSync(path.join(ROOT, "test", "harness", "versions.json"), "utf8"))
const MCP_FIXTURE = "src/data/fixtures/replay-synthetic.json"

function run(command, args, options = {}) {
  return new Promise((resolve) => {
    const child = spawn(command, args, {
      cwd: options.cwd ?? ROOT,
      env: { ...process.env, ...options.env },
      windowsHide: true,
      stdio: ["ignore", "pipe", "pipe"],
    })
    let stdout = ""
    let stderr = ""
    const timer = setTimeout(() => {
      child.kill()
      resolve({ code: 124, stdout, stderr: `${stderr}\nTIMEOUT sau ${options.timeoutMs}ms` })
    }, options.timeoutMs ?? 180_000)
    child.stdout.on("data", (chunk) => {
      stdout += chunk
      process.stdout.write(chunk)
    })
    child.stderr.on("data", (chunk) => {
      stderr += chunk
      process.stderr.write(chunk)
    })
    child.on("error", (error) => {
      clearTimeout(timer)
      resolve({ code: 1, stdout, stderr: `${stderr}\n${error.message}`, error })
    })
    child.on("close", (code) => {
      clearTimeout(timer)
      resolve({ code: code ?? 1, stdout, stderr })
    })
  })
}

function findPython() {
  const candidates = [process.env.PYTHON, "python3", "python"].filter(Boolean)
  for (const bin of candidates) {
    const probe = spawnSync(bin, ["-c", "import sys; print('%d.%d.%d' % sys.version_info[:3])"], {
      encoding: "utf8",
      windowsHide: true,
    })
    if (probe.status === 0) return { bin, version: probe.stdout.trim() }
  }
  return null
}

function listNodeTests(exclude) {
  const files = []
  const skip = new Set(["node_modules", ".git", "tft-sim"])
  function walk(dir) {
    for (const name of fs.readdirSync(dir)) {
      if (skip.has(name)) continue
      const full = path.join(dir, name)
      const stat = fs.statSync(full)
      if (stat.isDirectory()) walk(full)
      else if (/(?:\.test\.js|\.spec\.js)$/.test(name) || /^test-.+\.js$/.test(name)) files.push(full)
    }
  }
  walk(ROOT)
  return files.filter((file) => !exclude.some((item) => path.resolve(file) === path.resolve(item)))
}

function countSpec(text) {
  const pick = (name) => {
    const all = [...text.matchAll(new RegExp(`^# ${name} (\\d+)$`, "gm"))]
    return all.length ? Number(all[all.length - 1][1]) : null
  }
  return {
    tests: pick("tests"),
    pass: pick("pass"),
    fail: pick("fail"),
    skipped: pick("skipped"),
    cancelled: pick("cancelled"),
  }
}

function classifyHud(text) {
  let parsingOk = 0
  let parsingOther = 0
  let imageSkipped = 0
  let imageOk = 0
  let imageBad = 0
  const reasons = new Set()
  for (const line of text.split(/\r?\n/)) {
    const parsing = line.includes("HudParsingTests")
    const image = line.includes("HudImageTests")
    if (!parsing && !image) continue
    if (/\.\.\. ok\b/.test(line)) {
      if (parsing) parsingOk += 1
      if (image) imageOk += 1
    } else if (/\.\.\. skipped\b/.test(line)) {
      const reason = line.match(/skipped\s+'([^']+)'/)?.[1] ?? "skipped"
      reasons.add(reason)
      if (parsing) parsingOther += 1
      if (image) imageSkipped += 1
    } else if (/\.\.\. (FAIL|ERROR)\b/.test(line)) {
      if (parsing) parsingOther += 1
      if (image) imageBad += 1
    }
  }
  return { parsingOk, parsingOther, imageSkipped, imageOk, imageBad, reasons: [...reasons] }
}

function classifyPytest(text) {
  const lines = text.split(/\r?\n/).map((line) => line.trim()).filter(Boolean)
  const summary = [...lines].reverse().find((line) => /\b(passed|failed|error|skipped)\b/.test(line) && /\bin\s+[\d.]+s\b/.test(line)) ?? ""
  const skipped = [...text.matchAll(/^SKIPPED\b.*$/gm)].map((match) => match[0])
  return { summary, skipped }
}

function parseBench(text) {
  const pick = (name) => text.match(new RegExp(`^${name}=(.+)$`, "m"))?.[1] ?? null
  return {
    decisions: pick("decisions"),
    totalMs: pick("total_ms"),
    nsPerDecision: pick("ns_per_decision"),
    decisionsPerSec: pick("decisions_per_sec"),
  }
}

function diagnoseMcp(result) {
  const text = `${result.stdout}\n${result.stderr}`
  const eperm = /EPERM|EACCES/.test(text)
  const passed = result.code === 0
  let diagnosis
  if (passed) {
    diagnosis = "Subprocess stdio của MCP chạy được. Không thấy EPERM/EACCES. Không sửa production."
  } else if (eperm) {
    diagnosis = "Subprocess stdio của MCP gặp EPERM hoặc EACCES. Đây là lỗi spawn/pipe trên môi trường chạy, chưa phải bằng chứng phải sửa src/mcp/server.js. Production không đổi."
  } else {
    diagnosis = "MCP e2e thất bại với lỗi khác EPERM. Production không đổi trong mốc này. Xem log phía trên."
  }
  return { passed, eperm, diagnosis }
}

function excerpt(text, max = 1200) {
  const clean = text.trim()
  if (clean.length <= max) return clean
  return clean.slice(-max)
}

const summary = {
  os: `${os.platform()} ${os.release()}`,
  versions: {},
  checks: {},
}
let failed = false

function mark(name, ok, detail) {
  summary.checks[name] = { ok, ...detail }
  if (!ok) failed = true
  console.log(`\n[${ok ? "ĐẠT" : "HỎNG"}] ${name}`)
}

const python = findPython()
const nodeVersion = process.versions.node
const [nodeMajor] = nodeVersion.split(".").map(Number)
const pythonParts = python ? python.version.split(".").map(Number) : []
summary.versions = {
  node: nodeVersion,
  python: python?.version ?? null,
  expected: VERSIONS,
}

const versionsOk = Boolean(python)
  && nodeMajor === VERSIONS.nodeMajor
  && pythonParts[0] === VERSIONS.pythonMajor
  && pythonParts[1] === VERSIONS.pythonMinor
mark("phiên bản Node và Python", versionsOk, {
  node: nodeVersion,
  python: python?.version ?? "không có",
  expectedNodeMajor: VERSIONS.nodeMajor,
  expectedPython: `${VERSIONS.pythonMajor}.${VERSIONS.pythonMinor}`,
})

if (!python) {
  console.log("\nKhông có trình thông dịch Python. Dừng trước pytest và HUD.")
} else {
  const imports = spawnSync(python.bin, ["-c", "import numpy, PIL, pytest; print(numpy.__version__); print(PIL.__version__); print(pytest.__version__)"], {
    encoding: "utf8",
    windowsHide: true,
  })
  mark("thư viện Python của harness", imports.status === 0, {
    note: "pytest, numpy, Pillow. Không cài torch.",
    stdout: imports.stdout.trim(),
    stderr: imports.status === 0 ? "" : imports.stderr.trim(),
  })
}

const e2eFile = path.join(ROOT, "src", "mcp", "e2e.test.js")
const nodeFiles = listNodeTests([e2eFile])
const nodeResult = await run(process.execPath, ["--test", "--test-reporter=tap", "--test-timeout=60000", "--test-force-exit", ...nodeFiles], {
  timeoutMs: 180_000,
})
const nodeCounts = countSpec(nodeResult.stdout + "\n" + nodeResult.stderr)
mark("node test, gồm smoke standalone", nodeResult.code === 0, {
  exitCode: nodeResult.code,
  spec: nodeCounts,
  liveLog: "thư mục tạm tft-live-smoke-*, xóa sau test",
})

const mcpResult = await run(process.execPath, ["--test", "--test-reporter=tap", "--test-timeout=60000", "--test-force-exit", e2eFile], {
  timeoutMs: 90_000,
})
const mcp = diagnoseMcp(mcpResult)
mark("MCP stdio e2e trên fixture replay", mcp.passed, {
  exitCode: mcpResult.code,
  fixture: MCP_FIXTURE,
  synthetic: true,
  eperm: mcp.eperm,
  diagnosis: mcp.diagnosis,
  excerpt: mcp.passed ? "" : excerpt(`${mcpResult.stdout}\n${mcpResult.stderr}`),
})

const bench = await run(process.execPath, [path.join(ROOT, "src", "bench.js")], { timeoutMs: 60_000 })
const benchNumbers = parseBench(bench.stdout)
mark("quyết định offline", bench.code === 0 && benchNumbers.decisions === "200000", {
  exitCode: bench.code,
  ...benchNumbers,
  note: "npm run bench / src/bench.js. 200000 lần decide() trên state cố định, không mạng.",
})

if (python && summary.checks["thư viện Python của harness"]?.ok) {
  const pytest = await run(python.bin, ["-m", "pytest", "-q", "-ra", "--tb=short"], {
    cwd: path.join(ROOT, "tft-sim"),
    env: { PYTHONPATH: "src" },
    timeoutMs: 180_000,
  })
  const pytestInfo = classifyPytest(`${pytest.stdout}\n${pytest.stderr}`)
  const torchSkip = pytestInfo.skipped.some((line) => /torch/i.test(line))
  mark("tft-sim pytest", pytest.code === 0, {
    exitCode: pytest.code,
    summary: pytestInfo.summary,
    skipped: pytestInfo.skipped,
    torchSkippedNotPassed: torchSkip,
    note: torchSkip
      ? "test_bc bị skip vì không có torch. Skip không được tính là pass."
      : "Không có skip torch, hoặc pytest không in dòng SKIPPED.",
  })

  const art = process.env.TFT_SET18_ART_ZIP
  const artPresent = Boolean(art && fs.existsSync(art))
  const hud = await run(python.bin, [path.join(ROOT, "scripts", "test_hud_ocr.py"), "-v"], { timeoutMs: 180_000 })
  const hudInfo = classifyHud(`${hud.stdout}\n${hud.stderr}`)
  const parsingOk = hud.code === 0 && hudInfo.parsingOk > 0 && hudInfo.parsingOther === 0
  const imageFailed = hudInfo.imageBad > 0 || (artPresent && hudInfo.imageOk === 0 && hudInfo.imageSkipped === 0)
  const imageSkipped = hudInfo.imageSkipped > 0
  const imageRan = hudInfo.imageOk > 0 && hudInfo.imageBad === 0
  let imageStatus = "missing"
  if (imageFailed) imageStatus = "failed"
  else if (imageSkipped && !imageRan) imageStatus = "skipped"
  else if (imageRan && imageSkipped) imageStatus = "passed-with-skips"
  else if (imageRan) imageStatus = "passed"
  const hudOk = parsingOk && !imageFailed && (imageSkipped || imageRan)
  mark("HUD parsing", hudOk, {
    exitCode: hud.code,
    parsingPassed: hudInfo.parsingOk,
    parsingNotPassed: hudInfo.parsingOther,
    imageStatus,
    imagePassed: hudInfo.imageOk,
    imageSkipped: hudInfo.imageSkipped,
    imageSkipReasons: hudInfo.reasons,
    fixture: artPresent ? "TFT_SET18_ART_ZIP có trên máy" : "không có TFT_SET18_ART_ZIP",
    imageCountedAsPass: imageStatus === "passed",
    note: imageStatus === "skipped" || imageStatus === "passed-with-skips"
      ? "Test ảnh/OCR thiếu fixture hoặc công cụ được ghi SKIP. Phần skip không tính là pass."
      : "Test parsing chạy bằng dữ liệu trong repo.",
  })
}

console.log("\n=== TÓM TẮT BASELINE ===")
console.log(JSON.stringify(summary, null, 2))
process.exit(failed ? 1 : 0)
