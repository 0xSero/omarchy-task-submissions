#!/bin/bash
set -eu
cat > /app/panel.cjs <<'PANEL'
'use strict';

const { temperature, render } = require('./view.cjs');

function key(place) {
  const { lat, lon, name, country } = place;
  return JSON.stringify(Number.isFinite(lat) && Number.isFinite(lon)
    ? ['coordinates', lat, lon] : ['label', country, name]);
}

module.exports = function createPanel() {
  let request, last, today;
  let setting = 'auto';

  return event => {
    if (event.type === 'refresh') {
      const identity = key(event.place);
      if (request?.key !== identity) last = null;
      request = { id: event.id, key: identity, place: { ...event.place }, answers: new Map() };
      today = event.today;
    } else if (event.type === 'unit') {
      setting = event.value;
    } else if (event.type === 'day') {
      today = event.today;
    } else if (event.id === request.id && !request.answers.has(event.via)) {
      const answers = request.answers;
      answers.set(event.via, event.body);
      if (answers.size === 2) {
        const meteo = answers.get('meteo');
        const preferred = temperature(answers.get('wttr')?.current_condition?.[0]?.temp_C);
        const value = preferred ?? temperature(meteo?.current?.temperature_2m);
        if (value !== null) {
          last = { id: request.id, value, via: preferred === null ? 'meteo' : 'wttr',
            daily: meteo?.daily };
        }
      }
    }

    let phase;
    if (request.answers.size < 2) phase = last ? 'updating' : 'loading';
    else if (!last) phase = 'unavailable';
    else phase = last.id === request.id ? 'ready' : 'stale';
    return render(request.place, today, setting, phase, last);
  };
};
PANEL
cat > /app/view.cjs <<'VIEW'
'use strict';

function temperature(raw) {
  if (typeof raw === 'string' && raw.trim()) raw = Number(raw);
  return Number.isFinite(raw) ? raw : null;
}

function render(place, today, setting, phase, last) {
  const useF = setting === 'F' || (setting === 'auto' && place.country === 'US');
  const show = c => Math.round(useF ? c * 9 / 5 + 32 : c);
  const rows = new Map();
  const daily = last?.daily;
  for (const [i, date] of (daily?.time ?? []).entries()) {
    if (!date || date <= today || rows.has(date)) continue;
    const low = temperature(daily.temperature_2m_min?.[i]);
    const high = temperature(daily.temperature_2m_max?.[i]);
    if (low !== null && high !== null && low <= high) {
      rows.set(date, [date, show(low), show(high)]);
    }
  }
  return {
    name: place.name, phase, unit: useF ? 'F' : 'C',
    current: last ? show(last.value) : null, via: last?.via ?? null,
    days: [...rows.keys()].sort().slice(0, 3).map(date => rows.get(date)),
  };
}

module.exports = { temperature, render };
VIEW
