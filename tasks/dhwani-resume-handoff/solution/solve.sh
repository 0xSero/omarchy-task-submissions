#!/bin/bash
set -eu
cat > "${1:-/app}/service.js" <<'END'
// Extracted service contract. The shell calls tick as player metadata changes.
function create(queue, player) {
  let pending = null
  const key = row => row.id || row.url

  function play(item) {
    if (!item?.url || item.kind === 'show') return
    const current = player.current()
    const active = current && key(current.episode)
    if (current && current.position >= 0 && pending?.key !== active) {
      queue = queue.map(row => key(row) === active
        ? { ...row, position: current.position } : row)
    }
    const target = key(item)
    const saved = queue.find(row => key(row) === target)
    const episode = { ...item, position: saved?.position ?? item.position ?? 0 }
    queue = [episode, ...queue.filter(row => key(row) !== target)]
    pending = null
    player.save(queue)
    if (active === target) {
      player.toggle()
      return
    }
    if (episode.position > 5) pending = { key: target, position: episode.position }
    player.launch(episode)
  }

  function tick() {
    const current = player.current()
    if (!pending || !current || key(current.episode) !== pending.key ||
        !(current.duration > 0)) return
    if (player.seek(Math.min(1, pending.position / current.duration))) pending = null
  }

  return { play, tick, queue: () => queue }
}

module.exports = { create }
END
