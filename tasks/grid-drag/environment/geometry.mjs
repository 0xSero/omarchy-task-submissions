// Delegate pool for the visible rows.
export function hits(view, a, b) {
  const { cols, cw, ch, padX, padY, width, height, left, top, count } = view
  const x1 = Math.min(a.x, b.x)
  const x2 = Math.max(a.x, b.x)
  const y1 = Math.min(a.y, b.y)
  const y2 = Math.max(a.y, b.y)
  const files = []
  const first = Math.floor(top / ch) * cols
  const end = Math.min(count, Math.ceil((top + height) / ch) * cols)
  for (let i = first; i < end; i++) {
    const x = (i % cols) * cw - left
    const y = Math.floor(i / cols) * ch - top
    if (x >= width || x + cw <= 0) continue
    if (x + padX <= x2 && x + cw - padX >= x1 &&
        y + padY <= y2 && y + ch - padY >= y1) {
      const id = view.idAt(i)
      if (id !== null) files.push(id)
    }
  }
  return files
}
