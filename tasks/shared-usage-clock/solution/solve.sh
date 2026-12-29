#!/bin/bash
set -eu
cd /app
cat >panels.mjs <<'PANEL'
import { command, merge } from './requests.mjs'

const sessions = new WeakMap()

function create(shell) {
  const panels = new Map()
  let lastFull = -Infinity
  let lastAll = -Infinity
  let cache = null
  let pending = null
  let busy = false
  let alarm = null
  let notifying = 0

  function schedule() {
    alarm?.()
    alarm = null
    if (busy || notifying || shell.locked || !panels.size) return

    const full = lastFull + 900
    const limits = shell.nearLimit ? lastAll + 180 : Infinity
    if (shell.now >= full) pending = merge(pending, { kind: 'normal' })
    else if (shell.now >= limits) pending = merge(pending, { kind: 'limits', ids: [] })
    if (!pending) {
      // Ignore an already-posted callback after cancelling or rearming.
      const cancel = shell.at(Math.min(full, limits), () => {
        if (alarm !== cancel) return
        alarm = null
        schedule()
      })
      alarm = cancel
      return
    }

    const job = pending
    pending = null
    busy = true
    shell.collect(command(job), snapshot => {
      if (job.kind !== 'limits') lastFull = lastAll = shell.now
      else if (!job.ids.length) lastAll = shell.now
      cache = snapshot
      // A render can retire a panel or mount a replacement. The latter
      // receives cache at mount time and should not enter this iteration.
      for (const [name, panel] of [...panels]) {
        if (panels.get(name) === panel) panel.render(snapshot)
      }
      busy = false
      schedule()
    })
  }

  shell.onChange(schedule)
  return (output, render) => {
    const panel = { render }
    panels.delete(output)
    panels.set(output, panel)
    if (cache) {
      notifying++
      try { render(cache) } finally { notifying-- }
    }
    schedule()
    return {
      request(kind, ids = []) {
        if (panels.get(output) !== panel || shell.locked) return
        pending = merge(pending, { kind, ids: [...ids] })
        schedule()
      },
      close() {
        if (panels.get(output) !== panel) return
        panels.delete(output)
        schedule()
      }
    }
  }
}

export function mount(shell, output, render) {
  if (!sessions.has(shell)) sessions.set(shell, create(shell))
  return sessions.get(shell)(output, render)
}
PANEL
cat >requests.mjs <<'QUEUE'
const power = { limits: 0, normal: 1, force: 2 }

export function merge(a, b) {
  if (!a || !b) return a || b
  if (a.kind !== b.kind) return power[a.kind] > power[b.kind] ? a : b
  if (a.kind !== 'limits') return a
  // An empty list denotes a wider request, not an empty set of providers.
  if (!a.ids.length || !b.ids.length) return { kind: 'limits', ids: [] }
  return { kind: 'limits', ids: a.ids.concat(b.ids) }
}

export function command({ kind, ids }) {
  const args = ['omarchy-agent-usage-update']
  if (kind === 'force') args.push('--force')
  if (kind === 'limits') args.push('--limits-only', ...new Set(ids.slice().sort()))
  return args
}
QUEUE
