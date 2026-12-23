// The page on a desk, with no box and no bike: the box's real protocol engine, built for this
// machine, talking to a pretend ECU, behind the same addresses the box serves.
//   node web/sim.js            from firmware/, then open http://localhost:8016
// Build the engine first: python run_tests.py --quick, from the repo's root.
const http = require('http');
const fs = require('fs');
const path = require('path');
const { spawn } = require('child_process');

const HERE = __dirname;
const EXE = [path.join(HERE, '../m16box-host.exe'), path.join(HERE, '../m16box-host')].find((f) => fs.existsSync(f));

/** Enough of a 1.6M to be read, tested and cleared. [set] may be changed while it runs. */
class PretendEcu {
  constructor() {
    this.diag = false; this.init = []; this.test = 0; this.out = []; this.wake = null; this.t0 = Date.now(); this.on = true; this.baud = 0;
    this.set = { rpm: 1100, tps: 14, inj: 3.3, adv: 22, water: 90, air: 66, baro: 222, batt: 211, running: true, stored: 0x20, mark: 0, move: true };
    this.sent = [];
  }
  value(c) {
    const s = this.set, t = (Date.now() - this.t0) / 1000, w = s.move && s.running ? Math.sin(t / 3) : 0;
    const rpm = s.rpm * (s.move ? 2.6 + 1.6 * w : 1), rev = s.running ? Math.round(15000000 / rpm) : 0xFFFF, inj = s.running ? Math.round((s.inj + 1.4 * w) * 500) : 0;
    const part = '61600431001';
    if (c === 1) return rev >> 8; if (c === 2) return rev & 255; if (c === 3) return inj >> 8; if (c === 4) return inj & 255;
    if (c === 5) return Math.round(s.adv + 15 * w + (s.move ? 15 : 0)); if (c === 6) return s.baro; if (c === 7) return s.air; if (c === 8) return s.water;
    if (c === 9) return Math.round(s.tps + (s.move && s.running ? 60 + 58 * w : 0)); if (c === 10) return s.batt; if (c === 0x0F) return 0x82;
    if (c === 0x13) return s.running ? 0x06 : 0x08; if (c === 0x14) return s.stored; if (c >= 0x17 && c <= 0x21) return part.charCodeAt(c - 0x17);
    if (s.mark) {                                       // a chip with the diagnostic extension, version 2
      const x = { 0x22: 0x74, 0x23: 0x0D, 0x24: 0x80, 0x25: 1, 0x26: 0x16, 0x27: 0x4D, 0x28: 2, 0x29: 0x80, 0x2A: 0, 0x31: 3, 0x32: 0x4F, 0x33: 7, 0x34: 0xD0, 0x35: 8, 0x36: 0x34, 0x37: 6, 0x38: 0x40, 0x39: 6, 0x3A: 0x72, 0x3B: 0xA4, 0x3C: 0xAC, 0x3D: 49, 0x3E: 1 };
      if (x[c] !== undefined) return x[c];
    }
    return c <= 0x30 ? 0 : -1;
  }
  reply(b, ms) { this.out.push([Date.now() + ms, b]); if (this.kick) this.kick(); }
  write(b) {
    this.sent.push(b);
    this.reply(b, 0);                                   // one wire: the box hears itself
    if (!this.on) return;
    if (this.baud === 0) { this.init = this.init.concat(b).slice(-3); if (this.init.join() === '15,170,204') this.diag = true; return; }
    if (!this.diag) return;
    if (this.test) {
      if (b === 0xFF) { clearTimeout(this.timer); this.reply(0xFF, 2); this.test = 0; return; }
      if (this.test === 1) { this.test = b; this.reply(b, 2); this.timer = setTimeout(() => { if (b === 0x84) this.set.stored = 0; this.reply(0xFF, 0); }, b === 0x80 ? 6000 : 900); }
      return;
    }
    if (b === 0xAA) { if (!this.set.running) { this.test = 1; this.reply(0xAA, 2); } return; }
    const v = this.value(b); if (v >= 0) this.reply(v & 255, 2);
  }
}

/** Runs the engine against [ecu]. [on] gets each frame; the returned send takes commands. */
function engine(ecu, on, args) {
  const p = spawn(EXE, args || ['--analog'], { stdio: ['pipe', 'pipe', 'inherit'] });
  let buf = Buffer.alloc(0), waiting = null, quit = false; const commands = [];
  const out = (b) => p.stdin.write(Buffer.from(b));
  const need = { B: 1, W: 1, R: 4, P: 0, Q: 0, A: 0 };
  function read() {                                      // the engine is waiting for a byte off the line
    clearTimeout(waiting.timer);
    const now = Date.now(), first = ecu.out[0];
    if (first && first[0] <= now) { ecu.out.shift(); waiting = null; out([1, first[1]]); return step(); }
    if (now >= waiting.end) { waiting = null; out([0, 0]); return step(); }
    waiting.timer = setTimeout(read, Math.max(1, Math.min(waiting.end, first ? first[0] : Infinity) - now));
  }
  ecu.kick = () => { if (waiting) read(); };
  function step() {
    while (!waiting && buf.length) {
      const k = String.fromCharCode(buf[0]); let n = need[k];
      if (n === undefined) { if (buf.length < 2) return; n = 1 + buf[1] * (k === 'M' ? 5 : 1); }
      if (buf.length < 1 + n) return;
      const a = buf.subarray(1, 1 + n); buf = buf.subarray(1 + n);
      if (k === 'B') ecu.baud = a[0]; else if (k === 'W') ecu.write(a[0]); else if (k === 'P') ecu.out = [];
      else if (k === 'N') on(Buffer.from(a.subarray(1)));
      else if (k === 'Q') { if (quit) out([0xFF]); else { const c = commands.shift(); out(c ? [c.length].concat(c) : [0]); } }
      else if (k === 'A') { const mv = Math.round(2300 + 300 * Math.sin(Date.now() / 1700)); out([1, mv & 255, mv >> 8, 0, 0]); }
      else if (k === 'R') { waiting = { end: Date.now() + Math.ceil(a.readUInt32LE(0) / 1000) }; read(); }
    }
  }
  p.stdout.on('data', (d) => { buf = Buffer.concat([buf, d]); step(); });
  p.stdin.on('error', () => {});
  return { send: (bytes) => commands.push(Array.from(bytes)), stop: () => { quit = true; setTimeout(() => p.kill(), 1500).unref(); }, process: p };
}

/** The box's web server, as far as the page can tell. */
function serve(port, ecu, args) {
  const watchers = new Set();
  const e = engine(ecu, (f) => { for (const w of watchers) w.write('data: ' + f.toString('hex').toUpperCase() + '\n\n'); }, args);
  const built = (n) => fs.readFileSync(path.join(HERE, 'built', n + '.gz'));
  const PAGES = { '/': ['index.html', 'text/html'], '/m16.js': ['m16.js', 'text/javascript'], '/app.js': ['app.js', 'text/javascript'], '/chip.js': ['chip.js', 'text/javascript'], '/viewer': ['viewer.html', 'text/html'], '/update': ['update.html', 'text/html'] };
  const server = http.createServer((q, r) => {
    const page = PAGES[q.url];
    if (page && q.method === 'GET') { r.writeHead(200, { 'Content-Type': page[1] + '; charset=utf-8', 'Content-Encoding': 'gzip', 'Cache-Control': 'no-cache' }); return r.end(built(page[0])); }
    if (q.url === '/link') { r.writeHead(200, { 'Content-Type': 'text/event-stream' }); r.write('retry: 2000\n\n'); watchers.add(r); q.on('close', () => watchers.delete(r)); return; }
    if (q.url === '/command' && q.method === 'POST') {
      let b = ''; q.on('data', (d) => { b += d; }); q.on('end', () => {
        if (q.headers['x-16m'] !== '1') { r.writeHead(403); return r.end(); }
        if (!/^([0-9a-f]{2}){1,20}$/i.test(b)) { r.writeHead(400); return r.end(); }
        e.send(Buffer.from(b, 'hex')); r.writeHead(204); r.end();
      });
      return;
    }
    r.writeHead(302, { Location: '/' }); r.end();
  });
  return new Promise((ok) => server.listen(port, '127.0.0.1', () => ok({ port: server.address().port, close: () => { e.stop(); server.closeAllConnections(); server.close(); } })));
}

module.exports = { PretendEcu, engine, serve, EXE };
if (require.main === module) {
  if (!EXE) { console.error('Build the engine first: python run_tests.py --quick, from the root of the repo'); process.exit(1); }
  serve(8016, new PretendEcu()).then((s) => console.log('http://localhost:' + s.port + ' (Ctrl-C to stop)'));
}
