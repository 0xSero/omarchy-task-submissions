const assert = require('node:assert/strict')
const { create } = require(process.cwd() + '/service.js')

function run(useIds) {
  const episode = (name, position) => Object.freeze({
    id: useIds ? name : '', url: 'media/' + name, title: name, position
  })
  const a = episode('A', 10)
  const b = episode('B', 80)
  const c = episode('C', 0)
  const fresh = Object.freeze({ ...b, title: 'New', url: useIds ? 'renewed' : b.url, position: 0 })
  let current = {episode: a, position: 33, duration: 120}
  let ready = false
  const events = []
  const player = {
    current: () => current,
    save: q => events.push(['save', structuredClone(q)]),
    launch: row => events.push(['launch', row.url]),
    toggle: () => events.push(['toggle']),
    seek: fraction => { events.push(['seek', fraction]); return ready }
  }
  const service = create(Object.freeze([a, b, c]), player)
  const next = [{...fresh, position: 80}, {...a, position: 33}, c]
  service.play(fresh)
  assert.deepEqual(service.queue(), next)
  assert.deepEqual(events, [['save', next], ['launch', fresh.url]])
  service.play(null)
  service.play({...a, kind: 'show'})
  service.play({id: 'malformed'})
  service.tick()
  current = null
  service.tick()
  current = {episode: b, position: 0, duration: 0}
  service.tick()
  assert.equal(events.length, 2)
  current.duration = 200
  service.tick()
  ready = true
  service.tick()
  service.tick()
  assert.deepEqual(events.slice(2), [['seek', 0.4], ['seek', 0.4]])

  current.position = 94
  events.length = 0
  service.play({...c, position: 42})
  current = {episode: c, position: 0, duration: 90}
  service.tick()
  assert.equal(events.length, 2)
  assert.equal(service.queue()[0].position, 0)
  assert.equal(service.queue()[1].position, 94)

  const playhead = (episode, duration) => ({episode, position: 0, duration})
  service.play(b)
  current = playhead(b, 200)
  service.play(a)
  assert.equal(service.queue()[1].position, 94)
  events.length = 0
  service.tick()
  current = playhead(a, 66)
  service.tick()
  assert.deepEqual(events, [['seek', 0.5]])

  service.play(b)
  events.length = 0
  service.play(a)
  current = playhead(b, 200)
  service.tick()
  assert.deepEqual(events.map(e => e[0]), ['save', 'toggle'])

  for (const [position, expected] of [[5, []], [6, [0.6]], [22, [1]]]) {
    const row = episode('extra' + position, position)
    current = null
    service.play(row)
    events.length = 0
    current = playhead(row, 10)
    service.tick()
    service.tick()
    assert.deepEqual(events.map(e => e[1]), expected)
  }
}

run(true)
run(false)
