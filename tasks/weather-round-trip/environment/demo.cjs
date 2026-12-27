'use strict';

const send = require('./panel.cjs')();
const refresh = (id, country, lat, lon) => ({
  type: 'refresh', id, place: { name: 'Paris', country, lat, lon }, today: '2027-01-01'
});
const reading = (id, temp_C) => ({
  type: 'reply', via: 'wttr', id, body: { current_condition: [{ temp_C }] }
});
const events = [
  refresh('first', 'FR', 48.86, 2.35),
  refresh('away', 'US', 33.66, -95.55),
  refresh('back', 'FR', 48.86, 2.35),
  reading('back', 0),
  { type: 'reply', via: 'meteo', id: 'back', body: {
    current: { temperature_2m: 2 },
    daily: { time: ['2027-01-01', '2027-01-02'],
      temperature_2m_min: [-1, -3], temperature_2m_max: [1, 4] }
  } },
  reading('away', 24),
  refresh('retry', 'FR', 48.86, 2.35),
  { type: 'reply', id: 'retry', via: 'meteo', body: null },
  { type: 'reply', id: 'retry', via: 'wttr', body: null },
  { type: 'unit', value: 'F' },
];
for (const event of events) {
  console.log(event.id ?? event.value, JSON.stringify(send(event)));
}
