import { Drag } from './gesture.mjs'

const names = ['Bay', 'Dune', 'Lake', 'Pine', 'Reef', 'Sun', 'Vale', 'Wave']
const view = {
  width: 200, height: 140, left: 0, top: 0,
  cols: 2, cw: 100, ch: 70, padX: 8, padY: 6,
  count: names.length, idAt: i => names[i], has: id => names.includes(id)
}

for (const ctrl of [false, true]) {
  const drag = new Drag()
  const pointer = 1
  function show(label, event, top = 0) {
    const ids = drag.send(event, { ...view, top })
    const marked = names.map(id => ids.includes(id) ? id : '.')
    const rows = []
    for (let i = 0; i < marked.length; i += 2) {
      const y = (i / view.cols) * view.ch
      const visible = y >= top && y < top + view.height
      rows.push((visible ? '>' : ' ') + marked.slice(i, i + 2).join(' '))
    }
    console.log(label.padEnd(14), rows.map(s => s.padEnd(12)).join(''))
  }
  console.log(ctrl ? '\nCtrl drag' : '\nPlain drag', '  (> visible row, . unselected)')
  show('Press', { type: 'down', pointer, x: 0, y: 0, ctrl, selected: ['Lake', 'Wave'] })
  show('Drag left col', { type: 'move', pointer, x: 80, y: 132 })
  show('Scroll 1 row', { type: 'frame' }, 70)
  show('Redraw', { type: 'frame' }, 70)
  show('Escape', { type: 'cancel' }, 70)
}
