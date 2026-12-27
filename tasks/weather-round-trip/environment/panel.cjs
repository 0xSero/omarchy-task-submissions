'use strict';

const render = require('./view.cjs');

module.exports = function createPanel() {
  let place, today, unit = 'auto';
  let wttr, meteo;
  const cities = new Map();

  return event => {
    if (event.type === 'refresh') {
      place = event.place;
      today = event.today;
      cities.set(event.id, place.name);
      wttr = meteo = undefined;
    } else if (event.type === 'reply' && cities.get(event.id) === place.name) {
      if (event.via === 'wttr') wttr = event.body;
      if (event.via === 'meteo') meteo = event.body;
    } else if (event.type === 'unit') {
      unit = event.value;
    } else if (event.type === 'day') {
      today = event.today;
    }

    const reading = wttr?.current_condition?.[0]?.temp_C;
    const fallback = meteo?.current?.temperature_2m;
    const current = reading || fallback;
    const busy = wttr === undefined || meteo === undefined;
    const phase = busy ? 'loading' : current ? 'ready' : 'unavailable';
    const source = reading ? 'wttr' : fallback ? 'meteo' : null;
    return render(place, today, unit, phase, current, source, meteo?.daily);
  };
};
