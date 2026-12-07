const VALID_EVIDENCE_KINDS = new Set(["real", "synthetic", "unknown"])

/**
 * Adapt captured local-vision frames to the canonical state consumed by Coach.
 * The client is normally created with createLocalVisionClient from
 * localVisionBridge.js and is injected here to keep capture and process
 * ownership with the caller.
 */
export function createLocalVisionSource({ client, captureFrame, evidenceKind = "unknown", clock = Date.now } = {}) {
  if (!client || typeof client.readFrame !== "function") {
    throw new TypeError("client.readFrame must be a function")
  }
  if (typeof captureFrame !== "function") {
    throw new TypeError("captureFrame must be a function")
  }
  if (!VALID_EVIDENCE_KINDS.has(evidenceKind)) {
    throw new TypeError("evidenceKind must be real, synthetic, or unknown")
  }
  if (typeof clock !== "function") {
    throw new TypeError("clock must be a function")
  }

  let lastGoodState = null

  function unknownState(capturedAtMs, error) {
    return {
      gold: null,
      level: null,
      hp: null,
      stage: null,
      hudGoldUnknown: true,
      hudLevelUnknown: true,
      hudDetected: false,
      evidenceKind,
      capturedAtMs,
      backend: "local-vision",
      abstained: true,
      error: describeError(error),
    }
  }

  return {
    kind: "local-vision",

    async read() {
      let capturedAtMs
      try {
        const capturedFrame = await captureFrame()
        capturedAtMs = clock()
        const frameResult = await client.readFrame({ ...capturedFrame, nowMs: capturedAtMs })
        const frame = frameResult?.frame ?? frameResult ?? {}
        const gold = finiteOrNull(readField(frameResult, frame, "gold"))
        const level = finiteOrNull(readField(frameResult, frame, "level"))
        const state = {
          gold,
          level,
          hp: finiteOrNull(readField(frameResult, frame, "hp")),
          stage: stageOrNull(readField(frameResult, frame, "stage")),
          // Null and absent values are unknown. A valid zero remains known.
          hudGoldUnknown: gold === null,
          hudLevelUnknown: level === null,
          hudDetected: typeof readField(frameResult, frame, "hudDetected") === "boolean"
            ? readField(frameResult, frame, "hudDetected")
            : false,
          evidenceKind,
          capturedAtMs: finiteOrNull(readField(frameResult, frame, "capturedAtMs")) ?? capturedAtMs,
          backend: "local-vision",
        }
        lastGoodState = state
        return state
      } catch (error) {
        if (capturedAtMs === undefined) {
          try { capturedAtMs = clock() } catch { capturedAtMs = null }
        }
        if (!lastGoodState) return unknownState(capturedAtMs, error)
        return {
          ...lastGoodState,
          abstained: true,
          error: describeError(error),
        }
      }
    },

    close() {
      return client.close?.()
    },
  }
}

function finiteOrNull(value) {
  return typeof value === "number" && Number.isFinite(value) ? value : null
}

function stageOrNull(value) {
  if (typeof value === "string") {
    const trimmed = value.trim()
    return trimmed.length > 0 ? trimmed : null
  }
  return finiteOrNull(value)
}

function readField(result, frame, key) {
  if (result && Object.hasOwn(result, key)) return result[key]
  return frame?.[key]
}

function describeError(error) {
  return {
    name: typeof error?.name === "string" ? error.name : "Error",
    message: typeof error?.message === "string" ? error.message : String(error),
  }
}
