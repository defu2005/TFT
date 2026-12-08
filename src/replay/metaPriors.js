export const VALID_EVIDENCE_KINDS = Object.freeze(["real", "synthetic", "unknown"])

const isRecord = (value) => value !== null && typeof value === "object" && !Array.isArray(value)
const finiteOrNull = (value) => (typeof value === "number" && Number.isFinite(value) ? value : null)
const boundedOrNull = (value, min, max) => {
  const n = finiteOrNull(value)
  return n !== null && n >= min && n <= max ? n : null
}

function lineKey(line) {
  if (typeof line === "string" || typeof line === "number") return String(line)
  if (!isRecord(line)) return null
  if (line.lineId !== undefined && line.lineId !== null) return String(line.lineId)
  const comp = line.comp ?? line.composition ?? line.name
  const id = line.line ?? line.id
  if (comp !== undefined && id !== undefined) return `${comp}:${id}`
  if (id !== undefined) return String(id)
  return null
}

function normalizeEntry(key, stats, errors, label) {
  const avgPlace = stats.avgPlace == null ? null : boundedOrNull(stats.avgPlace, 1, 8)
  if (stats.avgPlace != null && avgPlace === null) errors.push(`${label}.avgPlace must be finite in [1, 8]`)

  const rateFields = {}
  for (const field of ["top4Rate", "winRate", "playRate"]) {
    const raw = stats[field]
    const parsed = raw == null ? null : boundedOrNull(raw, 0, 1)
    if (raw != null && parsed === null) errors.push(`${label}.${field} must be finite in [0, 1]`)
    rateFields[field] = parsed
  }

  const rawSample = stats.sampleSize
  const sampleSize = rawSample == null ? null : finiteOrNull(rawSample)
  if (rawSample != null && (sampleSize === null || sampleSize < 0)) {
    errors.push(`${label}.sampleSize must be non-negative`)
  }

  return {
    ...stats,
    lineId: key,
    avgPlace,
    ...rateFields,
    sampleSize: sampleSize !== null && sampleSize >= 0 ? sampleSize : null,
  }
}

/** Validate patch meta priors without coercing missing statistics to zero. */
export function validateMetaPriors(priors) {
  const errors = []
  if (!isRecord(priors)) {
    return { valid: false, errors: ["priors must be an object"], normalized: null }
  }
  if (typeof priors.patch !== "string" || priors.patch.trim() === "") {
    errors.push("patch must be a non-empty string")
  }
  if (!VALID_EVIDENCE_KINDS.includes(priors.evidence_kind)) {
    errors.push("evidence_kind must be real, synthetic, or unknown")
  }

  const lines = priors.lines
  if (!Array.isArray(lines) && !isRecord(lines)) {
    errors.push("lines must be an array or map")
  }

  const normalizedLines = {}
  if (Array.isArray(lines)) {
    lines.forEach((entry, index) => {
      const key = lineKey(entry)
      if (!key) {
        errors.push(`lines[${index}] must identify a line`)
        return
      }
      if (Object.hasOwn(normalizedLines, key)) {
        errors.push(`duplicate lineId in lines: ${key}`)
        return
      }
      const stats = isRecord(entry) ? entry : {}
      normalizedLines[key] = normalizeEntry(key, stats, errors, `lines[${index}]`)
    })
  } else if (isRecord(lines)) {
    for (const [key, entry] of Object.entries(lines)) {
      const stats = isRecord(entry) ? entry : {}
      normalizedLines[String(key)] = normalizeEntry(String(key), stats, errors, `lines[${key}]`)
    }
  }

  const normalized = {
    ...priors,
    patch: typeof priors.patch === "string" ? priors.patch.trim() : priors.patch,
    evidence_kind: priors.evidence_kind,
    lines: normalizedLines,
  }
  return { valid: errors.length === 0, errors, normalized }
}

/**
 * Score a candidate TFT line using validated meta priors and optional contested counts.
 * Unknown prior metrics or unknown contested counts remain null (unknown != 0).
 */
export function scoreLineWithPriors(lineState, priors, contestedCounts = null) {
  const validation = priors?.valid === true && priors.normalized
    ? priors
    : validateMetaPriors(priors)
  const lineId = lineState?.lineId == null ? null : String(lineState.lineId)
  const entry = validation.valid && validation.normalized && lineId !== null
    ? validation.normalized.lines[lineId]
    : null

  const observed = entry ? [entry.avgPlace, entry.top4Rate, entry.winRate].some(Number.isFinite) : false
  let metaScore = null
  if (observed) {
    const parts = []
    if (Number.isFinite(entry.avgPlace)) parts.push((9 - entry.avgPlace) / 8)
    if (Number.isFinite(entry.top4Rate)) parts.push(entry.top4Rate)
    if (Number.isFinite(entry.winRate)) parts.push(entry.winRate)
    metaScore = parts.reduce((sum, value) => sum + value, 0) / parts.length
  }

  const counts = contestedCounts ?? lineState?.contestedCounts ?? null
  const minTotalCopies = finiteOrNull(counts?.minTotalCopies)
  const knownCopies = finiteOrNull(counts?.knownCopies)
  const copies = minTotalCopies ?? knownCopies
  const contestedKnown = copies !== null && copies >= 0
  const poolCap = boundedOrNull(counts?.poolSize, 1, 100) ?? 12
  const contestedPenalty = contestedKnown
    ? Math.max(0, Math.min(0.85, copies / poolCap))
    : null

  return {
    lineId,
    metaScore: metaScore === null ? null : contestedPenalty === null ? metaScore : metaScore * (1 - contestedPenalty),
    rawMetaScore: metaScore,
    contestedKnown,
    contestedPenalty,
    evidence_kind: validation.valid ? validation.normalized.evidence_kind : "unknown",
    unknownPolicy: "unknown != 0",
    prior: entry ?? null,
  }
}
