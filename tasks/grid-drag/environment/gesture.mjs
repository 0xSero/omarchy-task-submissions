import { hits } from './geometry.mjs'

export class Drag {
  send(event, view) {
    if (event.type === 'down') {
      this.start = this.last = event
      this.preview = new Set(event.selected)
      return [...this.preview]
    }
    if (!this.start) return null
    if (event.type === 'move') this.last = event
    if (event.type === 'move' || event.type === 'frame') {
      const files = hits(view, this.start, this.last)
      if (!this.start.ctrl) this.preview.clear()
      for (const id of files) {
        if (this.preview.has(id)) this.preview.delete(id)
        else this.preview.add(id)
      }
    } else {
      this.start = null
    }
    return [...this.preview]
  }
}
