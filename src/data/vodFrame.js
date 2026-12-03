export function isFrameEvidenceAt(evidence, at) {
  return evidence?.kind === "frame" && evidence.at?.frame === at.frame && evidence.at.pts === at.pts
}
