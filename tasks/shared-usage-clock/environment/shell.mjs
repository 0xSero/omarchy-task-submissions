// A deterministic stand-in for the QML shell, its Timer and its Process.
// Only lab.shell goes to the widget. The rest lets you drive the demo.
export class Lab {
  #now = 0
  #locked = false
  #near = false
  #listeners = new Set()
  #alarms = new Set()
  #cancelled = []
  #jobs = []
  starts = []

  constructor() {
    const lab = this
    this.shell = {
      get now() { return lab.#now },
      get locked() { return lab.#locked },
      get nearLimit() { return lab.#near },

      // Signals on lock/nearLimit changes only. Returns a disconnect function.
      onChange(fn) {
        lab.#listeners.add(fn)
        return () => lab.#listeners.delete(fn)
      },

      // One-shot alarm at an absolute second. Returns a cancellation function.
      at(when, fn) {
        if (!Number.isFinite(when) || when <= lab.#now) throw Error('alarm must be in the future')
        const item = { when, fn }
        lab.#alarms.add(item)
        return () => {
          if (lab.#alarms.delete(item)) lab.#cancelled.push(fn)
        }
      },

      // The child always finishes later with a complete, immutable snapshot.
      collect(argv, done) {
        lab.starts.push([lab.#now, ...argv])
        lab.#jobs.push(done)
      }
    }
  }

  get running() { return this.#jobs.length }
  get deadlines() { return Array.from(this.#alarms, item => item.when).sort((a, b) => a - b) }

  change({ locked = this.#locked, nearLimit = this.#near }) {
    if (this.#locked === locked && this.#near === nearLimit) return
    this.#locked = locked
    this.#near = nearLimit
    for (const fn of [...this.#listeners]) fn()
  }

  finish(revision) {
    if (!this.running) throw Error('no collector to finish')
    this.#jobs.shift()(Object.freeze({ revision }))
  }

  late() {
    // Deliver one callback that was posted before its alarm was cancelled.
    this.#cancelled.shift()?.()
  }

  advance(until) {
    if (until < this.#now) throw Error('clock went backwards')
    for (let count = 0; this.#alarms.size; count++) {
      if (count > 2000) throw Error('alarm loop')
      const next = [...this.#alarms].sort((a, b) => a.when - b.when)[0]
      if (next.when > until) break
      this.#now = next.when
      this.#alarms.delete(next)
      next.fn()
    }
    this.#now = until
  }
}
