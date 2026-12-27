'use strict';

const assert = require('node:assert/strict');
const { spawnSync } = require('node:child_process');
const path = require('node:path');

// The oracle works backwards over event prefixes. No submitted module is imported here.
function sameSite(a, b) {
  const coords = p => p.lat != null && p.lon != null;
  if (coords(a) !== coords(b)) return false;
  return coords(a) ? a.lat === b.lat && a.lon === b.lon
    : a.country === b.country && a.name === b.name;
}

function numeric(v) {
  return (typeof v === 'number' || (typeof v === 'string' && v.trim().length > 0))
    && Number.isFinite(+v);
}

function future(daily, today, show) {
  if (!daily?.time) return [];
  const rows = daily.time.map((date, i) =>
    [date, daily.temperature_2m_min?.[i], daily.temperature_2m_max?.[i]]);
  const usable = rows.filter(([d, l, h]) => d && d > today && numeric(l) && numeric(h) && +l <= +h);
  const dates = [...new Set(usable.map(row => row[0]))].sort();
  return dates.slice(0, 3).map(d => {
    const [, l, h] = usable.find(row => row[0] === d);
    return [d, show(+l), show(+h)];
  });
}

function expected(history) {
  const starts = history.flatMap((e, i) => e.type === 'refresh' ? [i] : []);
  const place = history[starts.at(-1)].place;
  const today = history.findLast(e => e.type === 'refresh' || e.type === 'day').today;
  const choice = history.findLast(e => e.type === 'unit')?.value ?? 'auto';
  const unit = choice === 'auto' ? (place.country === 'US' ? 'F' : 'C') : choice;
  const show = n => Math.round(unit === 'C' ? n : n * 9 / 5 + 32) || 0;
  const frame = { name: place.name, unit, via: null, current: null, days: [] };
  let pending;
  for (let j = starts.length - 1; j >= 0; j--) {
    const start = history[starts[j]];
    if (!sameSite(start.place, place)) break;
    const segment = history.slice(starts[j] + 1, starts[j + 1]);
    const answer = provider => segment.find(e =>
      e.type === 'reply' && e.id === start.id && e.via === provider);
    const w = answer('wttr'), m = answer('meteo');
    const latest = j === starts.length - 1;
    if (latest) pending = !w || !m;
    if (!w || !m) continue;
    const primary = w.body?.current_condition?.[0]?.temp_C;
    const backup = m.body?.current?.temperature_2m;
    if (!numeric(primary) && !numeric(backup)) continue;
    frame.via = numeric(primary) ? 'wttr' : 'meteo';
    frame.current = show(+(numeric(primary) ? primary : backup));
    frame.days = future(m.body?.daily, today, show);
    frame.phase = latest ? 'ready' : pending ? 'updating' : 'stale';
    return frame;
  }
  return { ...frame, phase: pending ? 'loading' : 'unavailable' };
}

const A = { name: 'Paris', country: 'FR', lat: 48.86, lon: 2.35 };
const B = { name: 'Paris', country: 'US', lat: 33.66, lon: -95.55 };
const refresh = (id, place = A, today = '2026-12-31') => ({ type: 'refresh', id, place, today });
const reply = (id, via, body) => ({ type: 'reply', id, via, body });
const w = (id, temp_C) => reply(id, 'wttr', { current_condition: [{ temp_C }] });
const m = (id, temperature_2m, daily) => reply(id, 'meteo', { current: { temperature_2m }, daily });
const unit = value => ({ type: 'unit', value });
const day = today => ({ type: 'day', today });
const scenarios = [];
const names = [];
function add(name, ...events) {
  names.push(name);
  scenarios.push(events.map(e => Array.isArray(e) ? e : [0, e]));
}

const week = {
  time: ['2026-12-31','2027-01-04','2027-01-02','2027-01-01','2027-01-03',
    '2027-01-02','2027-01-04','2027-01-05','2027-01-06','2027-01-07'],
  temperature_2m_min: [-8, 2, null, -3.1, 0, '1', 50, 8.1, -4, 2],
  temperature_2m_max: [0, 5, 11, 4, '0', 10, 55, 8.0, -1],
};
add('ordinary visit', refresh('0'), reply('0','meteo',null), w('0',18));
add('round trip', refresh('z'), w('z',9), refresh('a',B), refresh('9'),
  m('a',12), w('9',0), m('z',13), m('9',4,week), w('a',33), w('z',44), m('9',-21));
add('partial and failed retries', refresh('1'), m('1',12,week), w('1','0'),
  refresh('2'), w('2',8), day('2027-01-01'), unit('F'), refresh('3'),
  m('2',20), reply('3','wttr',null), w('3',8), m('3',null,week),
  day('2027-01-03'), unit('C'), refresh('4',A,'2027-01-03'),
  w('4',-1.4), reply('4','meteo',null), unit('F'), unit('C'));
add('same label at new coordinates', refresh('a',A), w('a',4), m('a',1,week),
  refresh('b',{...A, lat:0}), w('b',''), m('b',null,week), refresh('c',A));
add('same coordinates at zero', refresh('a',{...A,lon:0}), w('a',1.25), m('a',2,week),
  refresh('b',{...B,lon:0,lat:A.lat,name:'New label'}), unit('C'),
  reply('b','meteo',null), reply('b','wttr',null), unit('auto'));
const town = { name:'Victoria', country:'CA' };
add('typed locations', refresh('I',town), w('I','6'), m('I',7), refresh('II',{...town}),
  refresh('III',{...town,country:'US'}), m('III',0), w('III',false),
  refresh('IV',{...town,country:'US',lat:0,lon:0}), reply('IV','wttr',{}), m('IV',' '));
add('another town in the same country', refresh('x',town), w('x',-2), m('x',1,week),
  refresh('y',{...town,name:'Vancouver'}), m('y',10), w('y',12));
add('two bars', refresh('s'), [1,refresh('s',B)], w('s',0), [1,m('s',2,week)],
  m('s',9), [1,unit('C')], unit('F'), [1,w('s','3.5')], day('2027-01-01'), [1,unit('auto')]);

// Fixed seed. Vary callback order, numeric representation, pin identity and late arrivals.
let seed = 113;
const pick = list => list[(seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0) % list.length];
const readings = [0, '0', 13.66, '-8.4', -0.4, 33, '', '   ', '4 C', null, false];
for (let t = 0; t < 48; t++) {
  const events = [];
  let previous;
  for (let i = 0; i < 5; i++) {
    const id = ['z','10','2','b','a'][i] + '-' + (t + 7);
    const place = pick([A,B,town,{...town,name:'Vic'},A,{...A,lon:0}]);
    events.push(refresh(id,place), unit(pick(['C','F','auto'])));
    const pair = [w(id,pick(readings)), m(id,pick(readings),pick([week,{},undefined]))];
    if (pick([true,false])) pair.reverse();
    if (previous) events.push(previous);
    events.push(pair[0], reply(id,pair[0].via,null));
    if (pick([true,false,true])) events.push(pair[1]);
    previous = pair[1];
    events.push(day(pick(['2027-01-01','2027-01-03','2027-01-05'])));
  }
  add('schedule ' + t,...events);
}

const child = spawnSync(process.execPath, [path.join(__dirname,'drive.cjs')], {
  input: JSON.stringify(scenarios), encoding:'utf8', timeout:15000, maxBuffer:4*1024*1024,
});
if (child.error) throw child.error;
assert.equal(child.status, 0, child.stderr.slice(0, 1500));
const actual = JSON.parse(child.stdout);
assert.equal(actual.length, scenarios.length);
let count = 0;
for (let i = 0; i < scenarios.length; i++) {
  const histories = [[], []];
  assert.equal(actual[i].length, scenarios[i].length);
  for (const [step, [slot, event]] of scenarios[i].entries()) {
    histories[slot].push(event);
    const want = expected(histories[slot]);
    try {
      assert.deepStrictEqual(actual[i][step], want);
    } catch (err) {
      console.error(names[i], 'step', step + 1, JSON.stringify(event).slice(0, 170));
      throw err;
    }
    count++;
  }
}
console.log(scenarios.length, 'schedules,', count, 'snapshots matched');
