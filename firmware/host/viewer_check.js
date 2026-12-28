// Holds the box's C++ to the log viewer's own JavaScript (the app's docs/gear.js and docs/log.js):
//   node viewer_check.js <extra-test> <the app's docs folder>
// 1. The gear histogram: the same made-up ratios go into both, and the gears found and the gear
//    called for 120 ratios across the range must be the same.
// 2. A ride as the box writes it to a card must load in the viewer's log reader, with the columns
//    the viewer uses holding what the box put there, and the viewer must find its gears in it.
'use strict';
const { execFileSync } = require('child_process');
const path = require('path');
const [exe, docs] = process.argv.slice(2);
const Gear = require(path.resolve(docs, 'gear.js'));
const Log = require(path.resolve(docs, 'log.js'));
let failures = 0;
const check = (ok, what) => { if (!ok) { failures++; console.log('FAIL ' + what); } };

// ---- 1. the histogram. dumpRatios() in extra_test.cpp, again.
const WIDE = [37 / 15, 30 / 17, 27 / 20, 24 / 22, 23 / 24, 24 / 28];
const ratios = (primary, front, rear) => WIDE.map((g) => primary * g * rear / front * (1000 / 60) / 1.95);
const real = ratios(62 / 31, 15, 36), seeds = ratios(59 / 32, 15, 38);
function dumpRatios(skew) {
  const out = [];
  let seed = 11n;
  const rnd = () => { seed = (seed * 1103515245n + 12345n) & 0x7fffffffn; return Number(seed) / 2147483647; };
  const howMany = [9, 22, 31, 40, 55, 160];
  for (let g = 0; g < 6; g++) for (let i = 0; i < howMany[g]; i++) out.push(real[g] * skew * (1 + (rnd() - 0.5) * 0.03));
  for (let i = 0; i < 25; i++) out.push(12 + rnd() * 300);
  return out;
}
const lines = execFileSync(exe, ['--gear-dump'], { encoding: 'utf8' }).trim().split('\n');
[['seeded', seeds], ['bare', null]].forEach(([name, s], pass) => {
  const model = new Gear.Model(s);
  for (const r of dumpRatios(1.031)) model.add(r);
  model.solve();
  const head = lines[2 * pass].split(' '), called = lines[2 * pass + 1].split(' ').slice(1).map(Number);
  check(head[0] === name && Number(head[1]) === model.ratios.length, `${name}: the box found ${head[1]} gears, the viewer ${model.ratios.length}`);
  model.ratios.forEach((r, i) => check(Math.abs(Number(head[2 + i]) / r - 1) < 1e-8, `${name}: gear ${i + 1} is ${head[2 + i]} on the box, ${r} in the viewer`));
  let differ = 0;
  for (let k = 0; k < 120; k++) if (model.classify(20 * Math.exp(k * 0.02)) !== called[k]) differ++;
  check(differ === 0, `${name}: ${differ} of 120 ratios called differently`);
  check(called.some((g) => g > 0) && called.some((g) => g === 0), `${name}: the 120 ratios do not cover both a gear and none`);
});

// ---- 2. a card's CSV in the viewer's reader
const csv = execFileSync(exe, ['--csv'], { encoding: 'utf8' });
const log = Log.parse(csv);
check(log && log.n === 90, 'the viewer reads ' + (log ? log.n : 0) + ' rows of 90');
if (log) {
  const c = log.cols, i = 60;
  const near = (a, b, eps) => Math.abs(a - b) <= eps;
  check(near(log.t[i], 1.98, 1e-9) && c.rpm[i] === 4601 && c.tps_raw[i] === 100 && near(c.inj_ms[i], 2.3, 1e-9), 'time, engine speed, throttle, injector');
  check(c.water_c[i] === 80 && c.air_c[i] === 23 && near(c.battery_v[i], 13.87, 1e-9) && c.fgstat_hex[i] === 6, 'temperatures, battery, status');
  check(near(c.gps_kmh[i], 65, 1e-9) && near(c.gps_lat[i], 39.123476, 1e-9) && near(c.gps_lon[i], -84.345678, 1e-9), 'GPS speed and position');
  check(near(c.lambda_1[i], 1, 1e-9) && isNaN(c.lambda_2[i]) && near(c.wb1_v[i], 2.5, 1e-9) && c.gear[i] === 3, 'lambda, wideband volts, gear');
  check(near(c.accel_z[i], 9.8, 1e-9) && isNaN(c.gps_kmh[10]) && isNaN(c.gear[10]), 'acceleration; nothing where the box had nothing');
  const fx = Gear.fixes(log);
  check(fx.length === 2 && fx[0] === 30 && fx[1] === 60, 'the viewer finds the fixes where the speed changed: rows ' + fx.join(', '));
  const names = ['time_s', 'rpm', 'tps_raw', 'tps_deg', 'inj_ms', 'advance_deg', 'water_c', 'air_c', 'baro_mmhg', 'battery_v', 'fgstat_hex',
    'gps_kmh', 'rpm_per_kmh', 'gps_lat', 'gps_lon', 'accel_x', 'accel_y', 'accel_z', 'lambda_1', 'lambda_2', 'wb1_v', 'wb2_v', 'gear'];
  check(names.every((n, k) => log.names[k] === n), 'the columns the app and the box share come first, under the app\'s names and in its order');
}
if (failures) { console.log(`viewer check: ${failures} FAILED`); process.exit(1); }
console.log('viewer check: the box and the log viewer find the same gears, and the viewer reads a ride as the box writes it. All passed.');
