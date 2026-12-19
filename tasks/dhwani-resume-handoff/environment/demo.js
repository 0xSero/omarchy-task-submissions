const { create } = require('./service')
const old = {id: 'a', url: 'one', position: 9}
const next = {id: 'b', url: 'two', position: 80}
let current = {episode: old, duration: 300, position: 55}
const service = create([old, next], {
  current: () => current,
  save: queue => console.log('Saved', queue),
  launch: item => console.log('Launch', item.url),
  toggle: () => console.log('Toggle'),
  seek: fraction => { console.log('Seek', current.episode.url, fraction); return true }
})
service.play({...next, position: 0})
service.tick()
current = {episode: next, duration: 160, position: 0}
service.tick()
