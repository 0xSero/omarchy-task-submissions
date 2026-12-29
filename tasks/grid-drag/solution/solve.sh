#!/bin/sh
set -eu
cat > /app/geometry.mjs <<'JS'
function clamp(x, limit) {
  return Math.min(limit, Math.max(0, x))
}

export function content(view, p) {
  return {
    x: view.left + clamp(p.x, view.width),
    y: view.top + clamp(p.y, view.height)
  }
}

export function hits(view, a, b) {
  const { cols, count, cw, ch, padX, padY } = view
  const x1 = Math.min(a.x, b.x)
  const x2 = Math.max(a.x, b.x)
  const y1 = Math.min(a.y, b.y)
  const y2 = Math.max(a.y, b.y)
  if (x1 === x2 || y1 === y2) return []

  // Bound the walk by the cells first. Only load tiles that really overlap.
  const endRow = Math.min(Math.ceil(count / cols), Math.ceil(y2 / ch))
  const endCol = Math.min(cols, Math.ceil(x2 / cw))
  const files = []
  for (let r = Math.floor(y1 / ch); r < endRow; r++) {
    if (r * ch + padY >= y2 || (r + 1) * ch - padY <= y1) continue
    for (let c = Math.floor(x1 / cw); c < endCol; c++) {
      const i = r * cols + c
      if (i >= count) break
      if (c * cw + padX >= x2 || (c + 1) * cw - padX <= x1) continue
      const id = view.idAt(i)
      if (id !== null) files.push(id)
    }
  }
  return files
}
JS

cat > /app/gesture.mjs <<'JS'
import { content, hits } from './geometry.mjs'

export class Drag {
  send(event, view) {
    const { type, pointer, x, y } = event
    if (type === 'down') {
      if (this.press) return null
      this.press = { pointer, x, y, ctrl: event.ctrl, selected: [...event.selected] }
      this.origin = content(view, event)
      this.point = { x, y }
      this.active = false
    }
    const press = this.press
    if (!press) return null
    if (type === 'move' || type === 'up') {
      if (pointer !== press.pointer) return null
      this.point = { x, y }
      if (Math.hypot(x - press.x, y - press.y) >= 5) this.active = true
    }
    if (type === 'cancel' || type === 'up') this.press = null

    const selected = new Set(press.selected.filter(id => view.has(id)))
    if (type === 'cancel' || !this.active) return [...selected]

    const files = hits(view, this.origin, content(view, this.point))
    if (!press.ctrl) return files
    for (const id of files) {
      if (selected.has(id)) selected.delete(id)
      else selected.add(id)
    }
    return [...selected]
  }
}
JS
