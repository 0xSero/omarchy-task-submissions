// Standalone model of a workspace bar. Compositor reads are injected promises.
module.exports = function bar(read) {
  let layout = {}, cache = [], snapshot = [];
  return {
    layout(map) { layout = map; },
    cached(rows) { cache = rows; },
    async refresh() {
      snapshot = await read();
    },
    visitors(output) {
      const rows = cache.length ? cache : snapshot;
      return rows.filter(r => r.monitor === output && layout[Math.floor(r.id / 10)] !== output)
                 .map(r => r.id);
    }
  };
};
