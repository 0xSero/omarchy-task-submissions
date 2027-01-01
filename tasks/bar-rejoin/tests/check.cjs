'use strict';
const assert = require('node:assert/strict');
const make = require('/app/bar.cjs');
const A = 'DP-1', B = 'DP-2', C = 'HDMI-A-1';
const both = Object.freeze({0:A,1:B});
const rows = (m,...ids) => ids.map(id => Object.freeze({id,monitor:m}));
function fixture() {
  let callbacks = [];
  const bar = make(() => new Promise((resolve,reject) => callbacks.push({resolve,reject})));
  bar.layout(both);
  function start() {
    const result = bar.refresh();
    assert.equal(callbacks.length,1);
    const call = callbacks.pop();
    return async (data,fail=false) => {
      if(fail) call.reject(new Error('compositor waking'));
      else call.resolve(data);
      await result;
    };
  }
  function see(expected, name=A) {
    const out = bar.visitors(name);
    assert.deepEqual(out,expected);
    out.push(777);
    assert.deepEqual(bar.visitors(name),expected);
  }
  return {bar,start,see};
}
async function main() {
  const {bar,start,see}=fixture();
  bar.layout({0:A});
  bar.cached(rows(A,1,11,12));
  see([11,12]);
  const delayed=start();
  bar.layout(both);
  see([]);
  const stale=rows(A,1,11,12);
  bar.cached(stale);
  see([11,12]);
  await start()([...rows(A,1), ...rows(B,11,12,13)]);
  await delayed(stale);
  bar.cached([...stale,...rows(B,13)]);
  see([]);
  see([],B);

  const away = start();
  bar.layout({0:A});
  bar.layout(both);
  bar.cached(rows(A,22));
  await away(rows(A,45));
  see([22]);
  const edited={...both};
  bar.layout(edited);
  edited[1]=C;
  const live=start();
  bar.layout({1:B,0:A});
  await live([...rows(A,11,12,10,101,11,30),...rows(B,12,20,1,10),
              ...rows(C,30), null, {}, {id:11}, ...rows(A,'5',-4,0,23.1,2**54)]);
  see([11,101]); see([1,10],B); see([],C);
  bar.layout(both);
  see([11,101]);
  await start()(null,true);
  await start()({rows:[]});
  see([11,101]);
  await start()([]);
  bar.cached(stale);
  see([]);

  const fresh=fixture();
  const row={id:43,monitor:A};
  const input=[row];
  fresh.bar.cached(input);
  row.monitor=B;
  input.length=0;
  fresh.see([43]);
  const mutable=[{id:24,monitor:A}];
  await fresh.start()(mutable);
  mutable[0].monitor=B;
  fresh.see([24]);
  see([]);

  // All 6 completion orders, each of 8 success/failure assignments.
  for(const order of ['012','021','102','120','201','210']) {
    for(let mask=0;mask<8;mask++) {
      const f=fixture();
      f.bar.cached(rows(A,91));
      const jobs=[f.start(),f.start(),f.start()];
      let winner=-1;
      for(const which of order) {
        const n=Number(which), ok=Boolean(mask & (1<<n));
        await jobs[n](rows(A,31+n),!ok);
        if(ok) winner=Math.max(n,winner);
        f.see([winner<0 ? 91 : 31+winner]);
      }
    }
  }
}
const watchdog=setTimeout(()=>process.exit(1),5000);
main().then(()=>clearTimeout(watchdog),err=>{console.error(err);process.exitCode=1;clearTimeout(watchdog)});
