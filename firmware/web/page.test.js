// Run with: node firmware/web/page.test.js, or run_tests.py for everything
// The wifi pages: that the page's tables are the app's, that its logs read in the log viewer, and the page's
// half of the link against the box's real engine.
const assert = require('assert');
const fs = require('fs');
const path = require('path');

const M = require('./m16.js');
const SIM = require('./sim.js');
// The app, for its log format and viewer: the submodule, or M16_APP.
const APP = path.resolve(process.env.M16_APP || path.join(__dirname, '../../app'));
if (!fs.existsSync(path.join(APP, 'docs/log.js'))) { console.error('The app is not at ' + APP + '. Run: git submodule update --init'); process.exit(1); }
const L = require(path.join(APP, 'docs/log.js'));

const kotlin = (f) => fs.readFileSync(path.join(APP, 'core/src/main/kotlin/m16/core', f), 'utf8');
const model = kotlin('Model.kt'), bikeKt = kotlin('Bike.kt'), gridKt = kotlin('MapGrid.kt'), thrKt = kotlin('Throttle.kt');
const numbers = (s) => s.match(/-?\d+(\.\d+)?/g).map(Number);

// ---- the page's tables against the app's source, which stays the authority
{
  const kt = kotlin('Logging.kt'), m = /const val HEADER = "([^"]+)" \+\s*"([^"]+)" \+\s*"([^"]+)"/.exec(kt);
  assert(m, 'could not find the app\'s log header');
  assert.strictEqual(M.OUT.join(','), m[1] + m[2] + m[3]);

  const grids = [...gridKt.matchAll(/label = "([^"]+)",\s*rpmAxis = intArrayOf\(([^)]+)\),\s*tpsAxisWords = intArrayOf\(([^)]+)\)/g)];
  assert.strictEqual(grids.length, Object.keys(M.GRIDS).length, 'the app has other map grids');
  for (const g of grids) assert.deepStrictEqual(M.GRIDS[g[1]], { rpm: numbers(g[2]), tps: numbers(g[3]) }, g[1]);

  const tests = [...model.matchAll(/^ {4}([A-Z_0-9]+)\((0x8\d), "([^"]+)", "([^"]+)", (\d+_\d+)\)/gm)];
  assert.strictEqual(tests.length, 7);
  for (const t of tests) assert.deepStrictEqual(M.TESTS[t[1]], { code: Number(t[2]), title: t[3], what: t[4], timeout: Number(t[5].replace('_', '')) }, t[1]);
  const block = /fun testCode[\s\S]*?\n {4}}/.exec(bikeKt)[0], codes = [...block.matchAll(/ActuatorTest\.([A-Z_0-9]+) -> (0x8\d)/g)];
  assert.strictEqual(codes.length, 7);
  for (const c of codes) assert.strictEqual(M.test(c[1], 'ducati15m').code, Number(c[2]), c[1]);
  const listed = [...fs.readFileSync(path.join(__dirname, '../lib/m16box/m16_proto.h'), 'utf8').matchAll(/\{(0x8\d), \d+\}/g)].map((x) => Number(x[1]));
  assert.deepStrictEqual(M.BOX_RUNS, listed);
  for (const b of Object.keys(M.BIKES)) for (const t of Object.keys(M.TESTS)) { const x = M.test(t, b); assert(x.code !== 0x8E && x.code !== 0x8F && x.title && x.what); if (b !== 'ducati15m' || t !== 'TACH') assert(x.allowed); else assert(!x.allowed); }
  for (const b of bikeKt.matchAll(/^ {8}"([a-z0-9]+)", "([^"]+)", "([^"]+)",\s*injectorOf = "([^"]+)", throttleSetup = (\w+)/gm)) {
    const x = M.BIKES[b[1]]; assert(x, b[1]);
    assert.deepStrictEqual([x.label, x.detail, x.injectorOf, String(x.throttleSetup)], b.slice(2), b[1]);
  }

  const section = (name) => new RegExp('val ' + name + ' = listOf\\(([\\s\\S]*?)\\n    \\)').exec(model)[1];
  for (const [kt2, js] of [['sensors', 'sensor'], ['outputs', 'output'], ['functions', 'function']]) {
    const defs = [...section(kt2).matchAll(/Def\((\d), "([^"]*)", "([^"]*)", "([^"]*)"\)/g)];
    assert.strictEqual(defs.length, Object.keys(M.FAULTS[js]).length, kt2);
    for (const d of defs) assert.deepStrictEqual(M.FAULTS[js][d[1]], [d[2], d[3], d[4]], kt2 + ' ' + d[1]);
  }
  const idle = [...thrKt.matchAll(/IdleTarget\("([^"]+)", (\d+), ([\d.]+)\)/g)].map((t) => [t[1], Number(t[2]), Number(t[3])]);
  assert.deepStrictEqual(M.IDLE, idle);
  assert(/BASELINE_MV = 150\b/.test(thrKt) && M.BASELINE_MV === 150);
  const near = (a, b) => assert(Math.abs(a - b) < 0.0015, a + ' ' + b);
  assert(model.includes('lambda = 0.1621 V + 0.4990') && model.includes('0.0, 7.35 / AFR_STOICH, 5.0, 22.39 / AFR_STOICH'));
  near(M.lambda(M.WIDEBANDS['AEM X-Series'], 2500), 0.1621 * 2.5 + 0.499);
  near(M.lambda(M.WIDEBANDS['Innovate, factory setting'], 5000), 22.39 / 14.7);
  assert.strictEqual(M.lambda(M.WIDEBANDS['AEM X-Series'], 4700), null, 'parked output is not a reading');
  assert.strictEqual(M.lambda([0, 0, 0, 0], 2000), null);
  console.log('page tables: the same as the app\'s');
}

// ---- sums
{
  assert.strictEqual(M.Scale.rpm(0xFFFF), 0); assert.strictEqual(M.Scale.rpm(15000), 1000);
  assert.strictEqual(M.Scale.deg(100).toFixed(1), '16.9'); assert.strictEqual(M.Scale.baro(234), 760);
  const f = M.faults({ 0x10: 0x09, 0x2B: 0x01, 0x14: 0x20, 0x12: 0x02, 0x2D: 0x40 }, 'ducati');
  assert.deepStrictEqual(f.current.map((x) => x.name + ': ' + x.detail), ['Throttle position sensor: signal low (shorted to ground)', 'Water temperature sensor: signal high (open circuit or shorted to supply)', 'ECU RAM: flags 40h']);
  assert.strictEqual(f.stored[0].name, 'Battery voltage');
  assert(M.mismatch('61600511001', 'ducati').includes('1.5M') && M.mismatch('61600431001', 'ducati15m').includes('1.6M') && !M.mismatch('61600431001', 'ducati') && !M.mismatch('', 'ducati15m'));
  const up = []; for (let v = 8; v < 230; v += 3) up.push(v);
  const good = up.concat(up.slice().reverse()); assert.deepStrictEqual([M.sweep(good).spikes, M.sweep(good).enough, M.sweep(good).wideOpen], [0, true, true]);
  const worn = good.slice(); worn[30] = 5; assert.strictEqual(M.sweep(worn).spikes, 1);
  assert.strictEqual(M.fit(7, 150), 0); assert.strictEqual(M.fit(6, 150), -1); assert.strictEqual(M.fit(9, 150), 1);

  // the box's clock wraps, and a sample with nothing known of the slow values yet is held back
  const got = []; const l = new M.Link(() => Promise.resolve(), { on: (n, x) => { if (n === 'sample') got.push(x); } });
  const sample = (seq, us) => { const b = Buffer.alloc(15); b[0] = 1; b.writeUInt16LE(seq, 1); b.writeUInt32LE(us, 3); b.writeUInt16LE(15000, 7); b.writeUInt16LE(1150, 9); b[11] = 100; b[12] = 5; b[13] = 32; return b.toString('hex'); };
  l.feed(sample(1, 4294967000)); assert.strictEqual(got.length, 0);
  l.feed('03000708870A841306074E06EA0F800532');          // a sweep: water, battery, status, air, barometer, trim, advance
  l.feed(sample(2, 4294967200) + ',' + sample(4, 32000)); l.feed('nonsense'); l.feed('');
  assert.strictEqual(got.length, 2); assert.strictEqual(l.missed, 1);
  assert((got[1].t - got[0].t).toFixed(3) === '0.032', 'time over the wrap');
  const text = M.OUT.join(',') + '\n' + got.map((d) => M.row(d, got[0].t, M.GRIDS['916'])).join('\n') + '\n';
  const log = L.parse(text);
  assert(log && log.n === 2 && log.cols.rpm[1] === 1000 && log.cols.inj_ms[0] === 2.3 && log.cols.fgstat_hex[0] === 6 && isNaN(log.cols.gps_kmh[0]) && isNaN(log.cols.lambda_1[0]));
  assert.strictEqual(text.split('\n')[1], '0.000,1000,100,16.9,2.300,16.0,80,23,760,8.25,06,0,8,,,,,,,,,,,234,,,,,,,,,,');
}

// ---- the page's code, held to what the page has
{
  const html = fs.readFileSync(path.join(__dirname, 'index.html'), 'utf8'), js = fs.readFileSync(path.join(__dirname, 'app.js'), 'utf8');
  const made = ['tab-', 'mode-'];
  for (const m of js.matchAll(/\$\('([^']+)'\)/g)) assert(html.includes('id="' + m[1] + '"') || made.some((p) => m[1].startsWith(p)), 'the page has no ' + m[1]);
  assert(!/https?:\/\//.test(html + js), 'the page must not need the internet');
}

// ---- the page's half of the link against the box's real engine and a pretend ECU
async function together() {
  if (!SIM.EXE) { console.log('page and engine: SKIPPED, the engine is not built (run_tests.py builds it)'); return; }
  const ecu = new SIM.PretendEcu(); Object.assign(ecu.set, { move: false, mark: 1 });
  const seen = {}, waits = [];
  let box;
  const l = new M.Link((h) => { box.send(Buffer.from(h, 'hex')); return Promise.resolve(); }, { on: (n, x) => { seen[n] = (seen[n] || 0) + 1; seen['last_' + n] = x; waits.slice().forEach((w) => w()); } });
  box = SIM.engine(ecu, (f) => l.feed(f.toString('hex')));
  const until = (what, test, ms = 15000) => new Promise((ok, no) => { const t = setTimeout(() => no(new Error('waited for ' + what)), ms), w = () => { if (test()) { clearTimeout(t); waits.splice(waits.indexOf(w), 1); ok(); } }; waits.push(w); w(); });
  await until('the ECU', () => seen.connected && seen.sample);
  const d = seen.last_sample;
  assert.deepStrictEqual([d.rpm, d.tps, d.water, d.battery, d.fg], [1100, 14, 35, 211 / 16, 6]);
  assert(d.wb[0] > 1.9 && d.wb[1] === null && d.lambda[0] === null);
  assert.strictEqual(M.partNumber(await l.readVars(M.PART_CODES), 'ducati'), '61600431001');
  assert.strictEqual(M.faults(await l.readVars(M.FAULT_CODES), 'ducati').stored[0].name, 'Battery voltage');
  const two = await Promise.all([l.readVars([0x0A]), l.readVars([0x08])]); assert(two[0][0x0A] === 211 && two[1][0x08] === 90, 'two readers at once');
  const x = await l.detect(); assert(x.screw && x.coils && !x.vert && x.version === 2);
  await l.readExtras(true); assert.strictEqual(l.extra.coils.dwellMs[0], 4); assert(/In use.*adds/.test(M.screwText(l.extra.screw, 1000)));

  await l.setCal(0, M.WIDEBANDS['AEM X-Series']);
  await until('the calibration', () => seen.last_cal && M.calName(seen.last_cal[0]) === 'AEM X-Series');
  await until('lambda', () => seen.last_sample.lambda[0] > 0.7);

  const clear = M.test('CLEAR_ERRORS', 'ducati');
  let r = await l.runTest(clear, () => {}); assert(!r.ok && /engine is turning/.test(r.text), r.text);
  assert(!ecu.sent.includes(0x84), 'nothing should be sent with the engine turning');
  ecu.set.running = false;
  await until('the engine to stop', () => !(seen.last_sample.fg & 2));
  let ran = false; r = await l.runTest(clear, () => { ran = true; }); assert(r.ok && ran, r.text);
  await until('the ECU after its reset', () => l.polling);
  assert.strictEqual(M.faults(await l.readVars(M.FAULT_CODES), 'ducati').stored.length, 0);
  const pump = l.runTest(M.test('FUEL_PUMP', 'ducati'), () => l.cancelTest()); r = await pump; assert(!r.ok && r.text === 'Stopped.', r.text);
  await until('the ECU again', () => l.polling);
  r = await l.runTest(M.test('TACH', 'ducati15m'), () => {}); assert(!r.ok && /does not run/.test(r.text));
  r = await l.runTest({ code: 0x8E, allowed: true, timeout: 1000 }, () => {}); assert(!r.ok && /does not run/.test(r.text), 'the box itself must refuse 8E: ' + r.text);
  assert(!ecu.sent.includes(0x8E) && !ecu.sent.includes(0x8F));
  ecu.on = false; await until('the loss', () => seen.lost); ecu.on = true; const n = seen.connected; await until('the ECU back', () => seen.connected > n, 20000);
  box.stop();
  console.log('page and engine: ok');
}

// ---- the setup page: the same answers as the box's own rules, case by case
{
  const page = fs.readFileSync(path.join(__dirname, 'setup.html'), 'utf8');
  const js = page.slice(page.indexOf('<script>') + 8, page.lastIndexOf('</script>'));
  const m2 = { exports: {} };
  new Function('module', js)(m2);
  const Setup = m2.exports;
  const { execFileSync } = require('child_process');
  for (const good of ['482915', '135790', '000001', '907214']) assert.strictEqual(Setup.codeProblem(good, good), '', good);
  for (const bad of ['', '12345', '1234567', '12a456', '111111', '123456', '654321', '012345', '987654']) assert(Setup.codeProblem(bad, bad), bad);
  assert(Setup.codeProblem('482915', '482916'), 'a mistyped repeat should be caught');
  for (const good of ['', 'My 916', 'red_one-2']) assert.strictEqual(Setup.nameProblem(good), '', good);
  for (const bad of ['<b>', ' x', 'x ', 'waytoolongforanetworkname', 'café']) assert(Setup.nameProblem(bad), bad);
  assert.strictEqual(Setup.query('482915', 'My 916'), 'code=482915&name=My%20916');
  assert.strictEqual(Setup.query('482915', ''), 'code=482915');
  assert(page.includes('16m-'), 'the page should say what the wifi password will be');
  assert(Buffer.byteLength(page) < 6000);
  console.log('setup page: ok (' + Buffer.byteLength(page) + ' bytes)');
}

// ---- the update page
{
  const page = fs.readFileSync(path.join(__dirname, 'update.html'), 'utf8');
  const js = page.slice(page.indexOf('<script>') + 8, page.lastIndexOf('</script>'));
  const m3 = { exports: {} };
  new Function('module', js)(m3);
  const Update = m3.exports;
  const image = (mark, first = 0xE9) => { const b = Buffer.alloc(150000, 0x31); b[0] = first; b.write(mark, 5000, 'latin1'); return new Uint8Array(b); };
  assert.strictEqual(Update.version(image('16M-BOX-FIRMWARE:0.4;')), '0.4');
  for (const bad of ['', '16M-BOX-FIRMWARE:', '16M-BOX-FIRMWARE:0.4x', '16M-BOX-FIRMWARE:0.4.1;']) assert.strictEqual(Update.version(image(bad)), '', bad);
  assert.strictEqual(Update.version(image('16M-BOX-FIRMWARE:0.4;', 0x3C)), '');
  const old = Update.status('0.4|app0|settled|'), trial = Update.status('0.5|app1|trial|'), fresh = Update.status('0.5|app1|settled|');
  assert.strictEqual(old.refusal, '');
  assert.strictEqual(Update.status('<html>'), null);
  assert.strictEqual(Update.outcome(null, 'app1'), '');
  assert.strictEqual(Update.outcome(trial, 'app1'), '', 'not done until it has settled');
  assert(/running 0\.5/.test(Update.outcome(fresh, 'app1')));
  assert(/went back to 0\.4/.test(Update.outcome(old, 'app1')));
  // The page, the firmware and the checker must agree on the marker.
  const mark = /MARKER = "([^"]+)"/.exec(fs.readFileSync(path.join(__dirname, '../lib/m16box/m16_update.h'), 'utf8'))[1];
  assert(js.includes("'" + mark + "'") && fs.readFileSync(path.join(__dirname, '../src/main.cpp'), 'utf8').includes('"' + mark + '" TEXT(FW_MAJOR_)'));
  const built = path.join(__dirname, '../.pio/build/box/firmware.bin');
  if (fs.existsSync(built)) { const v = Update.version(new Uint8Array(fs.readFileSync(built))); assert(v, 'the build does not carry its marker'); console.log('update page: the built firmware reads as ' + v); }
  console.log('update page: ok (' + Buffer.byteLength(page) + ' bytes)');
}

together().then(() => process.exit(0), (e) => { console.error(e); process.exit(1); });
