import assert from 'node:assert/strict'
import test from 'node:test'
import { Drag } from '/app/gesture.mjs'

const ids = [...'abcdefghij']
const layout = { left: 0, top: 0, width: 60, height: 32, cols: 3, cw: 20, ch: 16, padX: 2, padY: 2 }
const down = (x, y, selected = [], ctrl = false, pointer = 0) =>
  ({ type: 'down', x, y, pointer, ctrl, selected: Object.freeze(selected) })
const move = (x, y, pointer = 0) => ({ type: 'move', x, y, pointer })
const up = (x, y, pointer = 0) => ({ type: 'up', x, y, pointer })
const frame = { type: 'frame' }
const cancel = { type: 'cancel' }

function pane() {
  const drag = new Drag()
  const prior = new WeakSet()
  return (event, want, changes = {}, files = ids, cells = files.length) => {
    let reads = 0
    const view = Object.freeze({
      ...layout, count: files.length,
      has: id => files.includes(id),
      ...changes,
      idAt(i) {
        assert.ok(Number.isInteger(i) && i >= 0 && i < files.length, 'invalid cell ' + i)
        assert.ok(++reads <= 8 + cells, 'read too many file IDs')
        return files.at(i)
      }
    })
    const got = drag.send(Object.freeze(event), view)
    if (want === null) return assert.equal(got, null)
    assert.ok(Array.isArray(got) && !prior.has(got), 'expected a fresh array')
    assert.equal(got.length, want.length, JSON.stringify(event))
    assert.deepEqual(new Set(got), new Set(want))
    prior.add(Object.freeze(got))
  }
}

test('keep the first row off screen, reverse, then release at a new point', () => {
  const send = pane()
  send(down(0, 0, ['c']), 'c')
  send(move(16, 30), 'ad')
  send(frame, 'adg', { top: 16 })
  send(frame, 'adgj', { top: 32 })
  send(move(36, 10), 'abde', { top: 16 })
  send(up(56, 8), 'abc')
  send(frame, null)
  send(cancel, null)
})

test('Ctrl redraws, recycled cells, temporary removal and Escape', () => {
  const send = pane()
  send(down(0, 0, ['d', 'j'], true), 'dj')
  send(move(16, 30), 'aj')
  send(frame, 'aj')
  send(move(16, 30), 'aj')
  send(frame, 'agj', { top: 16 })
  const changed = ['new', null, 'd', 'a', 'x', 'y', 'z']
  send(frame, ['new', 'a', 'z', 'd'], { top: 16 }, changed)
  send(frame, '', {}, [])
  send(frame, 'aj')
  send(up(36, 5), 'abdj')
  send(down(0, 0, ['d', 'j'], true), 'dj')
  send(move(16, 30), 'aj')
  send(cancel, 'j', {}, ['j', 'a'])
  send(up(60, 32), null)
})

test('activation uses raw motion, including an up without any moves', () => {
  const send = pane()
  send(down(3, 3, ['j']), 'j')
  send(frame, 'j', { top: 32 })
  send(move(6, 6), 'j', { top: 32 })
  send(move(6, 7), 'adg', { top: 32 })
  send(move(4, 4), 'a')
  send(move(3, 28), '')
  send(up(51, 3), '')
  send(down(3, 3, ['c']), 'c')
  send(up(6, 6), 'c')
  send(down(3, 3, ['c']), 'c')
  send(up(-4, -4), 'a')
  send(down(3, 3, ['c']), 'c')
  send(move(7, 3), 'c')
  send(move(7.75, 4), 'c')
  send(frame, 'c', { left: 35 })
  send(cancel, 'c')
  send(down(3, 3, ['c']), 'c')
  send(up(6, 7), 'a')
})

test('split panes, stray input, pointer ownership and reuse', () => {
  const left = pane()
  const right = pane()
  for (const e of [move(2, 3), up(5, 6), frame, cancel]) left(e, null)
  left(down(1, 1, ['f', 'gone']), 'f')
  right(down(39, 31, ['d'], true, 7), 'd')
  left(move(16, 14), 'a')
  left(down(2, 30, ['g'], true), null)
  left(down(1, 1, [], false, 7), null)
  left(move(59, 31, 7), null)
  left(up(59, 31, 7), null)
  right(move(0, 0, 7), 'abe')
  left(frame, 'ad', { top: 16 })
  right(cancel, 'd')
  left(up(39, 15), 'ab')
  left(down(4, 4, ['g'], false, 7), 'g')
  left(up(4, 4, 7), 'g')
})

test('partial row, placeholders, reflow and literal IDs', () => {
  const files = ['__proto__', null, '01', 'a b', '1', 'é', 'e\u0301', 'toString']
  const send = pane()
  send(down(0, 0), [], {}, files)
  send(move(100, 120), ['__proto__', '01', 'a b', '1', 'é'], {}, files)
  send(frame, ['__proto__', '01', '1'], { cols: 2, width: 22, height: 48 }, files)
  send(frame, files.filter(Boolean), { cols: 3, height: 60 }, files)
  send(frame, ['__proto__', 'a b'], { cw: 30, ch: 13, padX: 3, padY: 4, width: 33, height: 30 }, files)
  send(up(6, 6), ['__proto__'], {}, files)
})

test('up and left across both scroll axes, resize with raw point outside', () => {
  const send = pane()
  const start = { left: 20, top: 16, width: 34, height: 28 }
  send(down(32, 26), '', start)
  send(move(-40, -30), 'efhi', start)
  send(frame, 'abcdefghi')
  send(move(90, 110), 'i', { width: 60, height: 45 })
  send(frame, 'efhi', { width: 24, height: 20 })
  send(up(-1, -2), 'defghi', { top: 16 })
  const offset = { left: 20.25, top: 16.25, width: 40, height: 32 }
  send(down(-6, -4), '', offset)
  send(up(2, 2), 'e', offset)
  send(down(17, 2), '', { padY: 4 })
  send(up(30, 6), 'ab', { padY: 4 })
})

test('small fractional grids against a full scan of painted tiles', () => {
  const send = pane()
  for (const pad of [0, 1.25]) {
    const view = { cols: 4, cw: 17.5, ch: 13.75, padX: pad, padY: pad,
      width: 70, height: 41.25 }
    const xs = new Set([0, pad, pad + 0.25, 17.5 - pad, 17.5, 35 + pad, 69, 70])
    const ys = new Set([0, pad, pad + 0.25, 13.75 - pad, 13.75, 27.5 + pad, 41, 41.25])
    // Independent oracle. Clip each tile to the box and measure both spans.
    const intersects = (p, q, origin, size) =>
      Math.min(Math.max(p, q), origin + size - pad) > Math.max(Math.min(p, q), origin + pad)
    for (const x of xs) for (const y of ys) {
      for (const u of xs) for (const v of ys) {
        if ((u - x) ** 2 + (v - y) ** 2 < 25) continue
        const expected = ids.filter((_, i) =>
          intersects(x, u, (i % 4) * view.cw, view.cw) &&
          intersects(y, v, Math.floor(i / 4) * view.ch, view.ch))
        send(down(x, y), '', view)
        send(up(u, v), expected, view)
      }
    }
  }
})

test('one narrow strip in a million-cell folder', () => {
  const send = pane()
  const files = {
    length: 1_000_000,
    at: i => 'file-' + i,
    includes: id => /^file-\d+$/.test(id) && Number(id.slice(5)) < 1_000_000
  }
  const view = { cols: 80, cw: 48, ch: 40, width: 480, height: 200,
    left: 34 * 48, top: 2345 * 40 }
  const strip = n => Array.from({ length: n }, (_, r) => 'file-' + ((2345 + r) * 80 + 34))
  send(down(0, 0, ['file-1']), ['file-1'], view, files, 0)
  send(move(18, 199), strip(5), view, files, 5)
  send(frame, strip(22), { ...view, top: view.top + 17 * 40 }, files, 22)
  send(move(0, 199), [], view, files, 0)
  send(move(18, 199), strip(5), view, files, 5)
  send(up(10, 1), [], { ...view, top: view.top + 1 }, files, 1)
})
