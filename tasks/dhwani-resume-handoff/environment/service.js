// Extracted service contract. The shell calls tick as player metadata changes.
function create(queue, player) {
  let pending = null
  function play(item) {
    if (!item?.url || item.kind === 'show') return
    queue = [item, ...queue.filter(row => row.url !== item.url)]
    player.save(queue)
    pending = item.position
    player.launch(item)
  }

  function tick() {
    const current = player.current()
    if (pending && current?.duration) {
      player.seek(pending / current.duration)
      pending = null
    }
  }

  return { play, tick, queue: () => queue }
}

module.exports = { create }
