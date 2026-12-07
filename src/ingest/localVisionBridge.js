import { spawn } from "node:child_process"
import { fileURLToPath } from "node:url"

const DEFAULT_BRIDGE = fileURLToPath(new URL("../../packages/local-vision/scripts/local_vision_bridge.py", import.meta.url))

export function createLocalVisionClient({
  pythonBin = "python",
  bridgePath = DEFAULT_BRIDGE,
  modelPath,
  iconIndexPath,
  evidenceKind = "unknown",
  spawnFn = spawn,
} = {}) {
  if (!new Set(["real", "synthetic", "unknown"]).has(evidenceKind)) {
    throw new TypeError("evidenceKind must be real, synthetic, or unknown")
  }

  const args = [bridgePath]
  if (modelPath) args.push("--model", modelPath)
  if (iconIndexPath) args.push("--icon-index", iconIndexPath)
  args.push("--evidence-kind", evidenceKind)

  const child = spawnFn(pythonBin, args, { stdio: ["pipe", "pipe", "pipe"] })
  const pending = new Map()
  let nextId = 1
  let stdout = ""
  let stderr = ""
  let closed = false
  let exitInfo = null

  const rejectAll = (error) => {
    for (const request of pending.values()) request.reject(error)
    pending.clear()
  }
  const fail = (error) => {
    if (closed) return
    closed = true
    rejectAll(error instanceof Error ? error : new Error(String(error)))
  }

  child.stdout?.setEncoding?.("utf8")
  child.stderr?.setEncoding?.("utf8")
  child.stdout?.on("data", (chunk) => {
    stdout += chunk
    let newline
    while (!closed && (newline = stdout.indexOf("\n")) !== -1) {
      const line = stdout.slice(0, newline).trim()
      stdout = stdout.slice(newline + 1)
      if (!line) continue
      let response
      try {
        response = JSON.parse(line)
      } catch {
        fail(new Error("Local vision bridge returned malformed JSON"))
        child.kill?.()
        return
      }
      if (!response || typeof response !== "object" || Array.isArray(response) || !Object.hasOwn(response, "id")) {
        fail(new Error("Local vision bridge returned a malformed response"))
        child.kill?.()
        return
      }
      const request = pending.get(response.id)
      if (!request) {
        fail(new Error("Local vision bridge returned an unknown request id"))
        child.kill?.()
        return
      }
      pending.delete(response.id)
      if (response.ok !== true) {
        request.reject(new Error(typeof response.error === "string" ? response.error : "Local vision bridge request failed"))
      } else if (request.type === "reset") {
        if (response.reset !== true) request.reject(new Error("Local vision bridge returned a malformed reset response"))
        else request.resolve()
      } else if (!isFrame(response.frame) || !isSnapshot(response.snapshot)) {
        request.reject(new Error("Local vision bridge returned a malformed frame"))
      } else {
        request.resolve({ ...response.snapshot, ...response.frame, frame: response.frame, snapshot: response.snapshot })
      }
    }
  })
  child.stderr?.on("data", (chunk) => { stderr = (stderr + chunk).slice(-4096) })
  child.stdin?.on?.("error", (error) => {
    fail(new Error(`Local vision bridge stdin error: ${error.message}`))
    child.kill?.()
  })
  child.on("error", (error) => fail(new Error(`Local vision bridge process error: ${error.message}`)))
  child.on("exit", (code, signal) => { exitInfo = { code, signal } })
  child.on("close", (code, signal) => {
    const finalCode = code ?? exitInfo?.code
    const finalSignal = signal ?? exitInfo?.signal
    fail(new Error(`Local vision bridge closed (${finalSignal || finalCode})${stderr ? `: ${stderr.trim()}` : ""}`))
  })

  function send(payload, type) {
    if (closed) return Promise.reject(new Error("Local vision client is closed"))
    let id = payload.id
    if (id === undefined) {
      do {
        id = `local-vision-${nextId++}`
      } while (pending.has(id))
    } else if (
      (typeof id !== "string" || id.length === 0) &&
      !(typeof id === "number" && Number.isFinite(id))
    ) {
      return Promise.reject(new TypeError("Request id must be a non-empty string or finite number"))
    } else if (pending.has(id)) {
      return Promise.reject(new Error(`Duplicate in-flight request id: ${id}`))
    }
    const requestPayload = { ...payload, id }
    return new Promise((resolve, reject) => {
      pending.set(id, { resolve, reject, type })
      try {
        child.stdin.write(`${JSON.stringify(requestPayload)}\n`, (error) => {
          if (error && pending.has(id)) {
            pending.delete(id)
            reject(error)
          }
        })
      } catch (error) {
        pending.delete(id)
        reject(error)
      }
    })
  }

  return {
    readFrame({ imagePath, imageBase64, nowMs, id } = {}) {
      const hasPath = typeof imagePath === "string" && imagePath.length > 0
      const hasBase64 = typeof imageBase64 === "string" && imageBase64.length > 0
      if (hasPath === hasBase64) return Promise.reject(new TypeError("Provide exactly one of imagePath or imageBase64"))
      if (nowMs !== undefined && (typeof nowMs !== "number" || !Number.isFinite(nowMs))) {
        return Promise.reject(new TypeError("nowMs must be a finite number"))
      }
      return send({ ...(hasPath ? { image_path: imagePath } : { image_base64: imageBase64 }), ...(nowMs === undefined ? {} : { now_ms: nowMs }), ...(id === undefined ? {} : { id }) }, "frame")
    },
    reset() {
      return send({ reset: true }, "reset")
    },
    close() {
      if (!closed) {
        closed = true
        rejectAll(new Error("Local vision client is closed"))
      }
      try { child.stdin.end?.() } catch {}
      child.kill?.()
    },
  }
}

function isFiniteOrNull(value) {
  return value === null || (typeof value === "number" && Number.isFinite(value))
}

function isFrame(frame) {
  return frame && typeof frame === "object" && !Array.isArray(frame) &&
    typeof frame.hudGoldUnknown === "boolean" && typeof frame.hudLevelUnknown === "boolean" &&
    isFiniteOrNull(frame.gold) &&
    isFiniteOrNull(frame.level) &&
    frame.hudGoldUnknown === (frame.gold === null) && frame.hudLevelUnknown === (frame.level === null)
}

function isSnapshot(snapshot) {
  return snapshot && typeof snapshot === "object" && !Array.isArray(snapshot) &&
    isFiniteOrNull(snapshot.gold) &&
    isFiniteOrNull(snapshot.level) &&
    typeof snapshot.hudGoldUnknown === "boolean" && typeof snapshot.hudLevelUnknown === "boolean" &&
    snapshot.hudGoldUnknown === (snapshot.gold === null) && snapshot.hudLevelUnknown === (snapshot.level === null)
}
