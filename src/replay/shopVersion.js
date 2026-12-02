export class ShopVersionGate {
  #version = 0
  #changes = []
  #active = null

  observe({ shopVersion, pts }) {
    if (!Number.isInteger(shopVersion) || !Number.isFinite(pts) || shopVersion <= this.#version) {
      throw new Error("shop change requires an increasing version and finite source PTS")
    }
    this.#version = shopVersion
    this.#changes.push({ shopVersion, pts })
    const invalidated = this.#active
    this.#active = null
    return invalidated
  }

  activate(suggestion) {
    if (suggestion.shopVersion !== this.#version) throw new Error("cannot activate a suggestion for a stale shop")
    this.#active = suggestion
  }

  clearActive() { this.#active = null }

  get active() { return this.#active }

  versionAt(pts) {
    let version = 0
    for (const change of this.#changes) {
      if (pts < change.pts) break
      version = change.shopVersion
    }
    return version
  }

  accepts(capturedAtPts) {
    return this.versionAt(capturedAtPts) === this.#version
  }

  get current() { return this.#version }
}
