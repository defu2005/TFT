export class ShopVersionGate {
  #version = 0
  #changes = []
  #active = null
  #covered = false
  #visibleFromPts = -Infinity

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
    if (this.#covered || suggestion.shopVersion !== this.#version) {
      throw new Error("cannot activate a suggestion for a covered or stale shop")
    }
    this.#active = suggestion
  }

  clearActive() { this.#active = null }

  get active() { return this.#active }

  cover() {
    this.#covered = true
    const invalidated = this.#active
    this.clearActive()
    return invalidated
  }

  reveal(pts) {
    if (!this.#covered || !Number.isFinite(pts)) throw new Error("invalid shop reveal")
    this.#covered = false
    this.#visibleFromPts = pts
  }

  versionAt(pts) {
    let version = 0
    for (const change of this.#changes) {
      if (pts < change.pts) break
      version = change.shopVersion
    }
    return version
  }

  accepts(capturedAtPts) {
    return this.rejectionReason(capturedAtPts) === null
  }

  rejectionReason(capturedAtPts) {
    if (this.#covered) return "shop_covered"
    if (capturedAtPts < this.#visibleFromPts) return "before_shop_reopened"
    if (this.versionAt(capturedAtPts) !== this.#version) return "shop_version_changed"
    return null
  }

  get current() { return this.#version }
}
