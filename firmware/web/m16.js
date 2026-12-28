// The wifi page's half of the link (docs/link.md), and what the values mean. The page speaks the same
// frames as the Android app; only the way they travel differs. No page access in here, so Node can test
// it, and web/page.test.js checks the tables below against the app's own source, which stays the authority.
(function (root) {
  'use strict';
  const N = 16;
  const hex2 = (n) => (n < 16 ? '0' : '') + n.toString(16).toUpperCase();
  const bytesOf = (hex) => { const b = []; for (let i = 0; i + 1 < hex.length; i += 2) b.push(parseInt(hex.substr(i, 2), 16)); return b; };
  const hexOf = (bytes) => bytes.map(hex2).join('');

  // ---------------------------------------------------------------- scaling
  const VOLTS = 5 / 255;
  const Scale = {
    rpm: (w) => (w === 0 || w >= 0xFFFF ? 0 : Math.floor(15000000 / w)),
    injMs: (w) => w * 2 / 1000,
    adv: (r) => r / 2,
    baro: (r) => Math.round(r * 760 / 234),
    temp: (r) => r - 55,
    battery: (r) => r * 0.0625,
    mv: (raw) => Math.round(raw * VOLTS * 1000),
    f: (c) => Math.round(c * 9 / 5 + 32),
    /** The ECU's own throttle table, in degrees. */
    deg: (raw) => (raw <= 8 ? 0 : raw <= 171 ? Math.round((raw - 8) * 75.36) : 12575 + (raw - 172) * 288) / 409.6,
  };

  // ---------------------------------------------------------------- bikes, grids, tests, faults
  const GRIDS = {
    '916': { rpm: [1000, 1500, 2000, 2500, 3000, 3500, 4000, 4500, 5000, 5500, 6000, 7000, 8000, 9000, 10000, 10500], tps: [450, 818, 1063, 1309, 1841, 2659, 3886, 5113, 7158, 8794, 10839, 12066, 13497, 17383, 23518, 32311] },
    '748': { rpm: [1000, 1500, 2000, 2500, 3000, 3500, 4000, 4500, 5000, 6000, 7000, 8000, 9000, 10000, 11000, 11500], tps: [491, 818, 1063, 1309, 1841, 2659, 3886, 5113, 7158, 8794, 10634, 12066, 13497, 17383, 23518, 32311] },
    '996': { rpm: [1000, 1500, 2000, 2750, 3500, 4500, 5000, 5500, 5750, 6250, 6750, 7500, 7800, 8250, 8600, 10300], tps: [654, 941, 1350, 1881, 2536, 3763, 4908, 6340, 8180, 10225, 12270, 15133, 18405, 22495, 27812, 33538] },
    'F4 750': { rpm: [900, 1150, 1800, 2700, 3000, 3500, 5000, 6000, 7000, 8000, 9250, 10500, 11700, 12700, 13200, 13800], tps: [454, 601, 1023, 1227, 1636, 2250, 2863, 3681, 4908, 6544, 8589, 11452, 15133, 19632, 24540, 31698] },
    'Brutale 910': { rpm: [900, 1200, 1800, 2500, 3000, 3500, 4000, 4500, 5000, 6000, 7000, 8000, 9500, 11000, 11750, 12500], tps: [736, 941, 1023, 1309, 1718, 2250, 2863, 3681, 4908, 6544, 8589, 11452, 15133, 19632, 24540, 31698] },
    'M900 i.e.': { rpm: [1000, 1200, 1500, 2000, 2500, 3000, 3500, 3800, 4100, 4600, 5000, 5700, 6200, 6800, 7400, 8400], tps: [1055, 1309, 1636, 2045, 2454, 2945, 3886, 4908, 6340, 7976, 10225, 13088, 16360, 19632, 24540, 32720] },
  };
  const BIKES = {
    ducati: { label: 'Ducati 1.6M', detail: '748, 916, 996, ST4 and the other Ducatis with the 1.6M', injectorOf: 'horizontal cylinder', throttleSetup: true, grids: ['916', '748', '996'], partLength: 11 },
    mv750: { label: 'MV Agusta', detail: 'the fours with the 1.6M: F4 750, Brutale 750 and 910, and the first F4 1000s. Read from two chips, not yet tried on a bike', injectorOf: 'injector output 1', throttleSetup: false, grids: ['F4 750', 'Brutale 910'], partLength: 11 },
    ducati15m: { label: 'Ducati 1.5M', detail: '750 and 900 SS i.e. and Monster 900 i.e. Checked against one stock Monster chip, not yet tried on a bike', injectorOf: 'horizontal cylinder', throttleSetup: false, grids: ['M900 i.e.'], partLength: 10 },
  };
  const SQUIRT = ' It will squirt whatever pressure is left in the rail.';
  const SPARKS = ' Keep hands and fuel vapour away from the plugs and leads.';
  const TESTS = {
    FUEL_PUMP: { code: 0x80, title: 'Fuel pump', what: 'Runs the fuel pump for about 30 seconds.', timeout: 40000 },
    INJECTOR_HORIZ: { code: 0x81, title: 'Horizontal injector', what: 'Pulses the horizontal cylinder injector.' + SQUIRT, timeout: 20000 },
    INJECTOR_VERT: { code: 0x87, title: 'Vertical injector', what: 'Pulses the vertical cylinder injector.' + SQUIRT, timeout: 20000 },
    COIL_1: { code: 0x82, title: 'Horizontal coil', what: "Fires the horizontal cylinder's coil a few times." + SPARKS, timeout: 20000 },
    COIL_2: { code: 0x83, title: 'Vertical coil', what: "Fires the vertical cylinder's coil a few times." + SPARKS, timeout: 20000 },
    TACH: { code: 0x86, title: 'Tachometer', what: 'Drives the tach output at 125 Hz for about 2 seconds. The fuel pump relay runs with it.', timeout: 10000 },
    CLEAR_ERRORS: { code: 0x84, title: 'Clear stored faults', what: "Erases the faults stored in the ECU's EEPROM.", timeout: 10000 },
  };
  // The 1.5M runs different tests for the same bytes. Its tachometer, 85h, is not on the box's list.
  const CODES_15M = { FUEL_PUMP: 0x80, COIL_1: 0x81, COIL_2: 0x82, CLEAR_ERRORS: 0x83, TACH: 0x85, INJECTOR_HORIZ: 0x86, INJECTOR_VERT: 0x87 };
  const BOX_RUNS = [0x80, 0x81, 0x82, 0x83, 0x84, 0x86, 0x87];
  const FOUR = ' On a four each output feeds more than one cylinder; which ones is not confirmed.';
  const MV_TEXT = {
    INJECTOR_HORIZ: ['Injectors, output 1', "Pulses the ECU's first injector output." + FOUR + ' They will squirt whatever pressure is left in the rail.'],
    INJECTOR_VERT: ['Injectors, output 2', "Pulses the ECU's second injector output." + FOUR + ' They will squirt whatever pressure is left in the rail.'],
    COIL_1: ['Ignition coil 1', 'Fires coil output 1 a few times. On a four each output fires a pair of cylinders.' + SPARKS],
    COIL_2: ['Ignition coil 2', 'Fires coil output 2 a few times. On a four each output fires a pair of cylinders.' + SPARKS],
  };
  /** A test as it is on this bike: code, title, what it does, and whether the box will run it. */
  function test(id, bike) {
    const t = Object.assign({ id: id }, TESTS[id]);
    if (bike === 'ducati15m') { t.code = CODES_15M[id]; if (id === 'TACH') t.what = 'Drives the tach output for a moment.'; }
    if (bike === 'mv750' && MV_TEXT[id]) { t.title = MV_TEXT[id][0]; t.what = MV_TEXT[id][1]; }
    t.allowed = BOX_RUNS.indexOf(t.code) >= 0;
    return t;
  }

  const LOW = 'signal low (shorted to ground)', BATT = 'outside 6.1 to 15.5 V (usually a dip while cranking)';
  const OPEN = 'signal high (open circuit or shorted to supply)', SUP = 'shorted to supply', GND = 'shorted to ground';
  const FAULTS = {
    sensor: { 0: ['Throttle position sensor', LOW, 'signal high (shorted to supply)'], 1: ['Barometric pressure sensor', 'signal high (shorted to supply)', LOW],
      2: ['Lambda sensor (not fitted on Ducati)', '', ''], 3: ['Water temperature sensor', LOW, OPEN], 4: ['Air temperature sensor', LOW, OPEN], 5: ['Battery voltage', BATT, BATT] },
    output: { 0: ['Injector', 'short circuit', 'open circuit'], 1: ['Ignition coil 1', SUP, GND], 2: ['Ignition coil 2', SUP, GND], 3: ['Output 3 (idle stepper on cars)', '', ''],
      4: ['Output 4 (canister valve on cars)', '', ''], 5: ['Output 5 (A/C relay on cars)', SUP, GND], 6: ['Fuel pump relay', SUP, GND], 7: ['Output 7 (generic relay on cars)', SUP, GND] },
    function: { 1: ['ECU RAM', '', ''], 2: ['ECU ROM (EPROM checksum)', '', ''], 3: ['ECU EEPROM', '', ''], 4: ['ECU processor', '', ''], 5: ['Engine speed / timing pickup', '', ''] },
  };
  const MV_FAULTS = { 1: 'Air pressure sensor', 2: 'Lambda sensor (not fitted)' };
  const FAULT_CODES = [0x10, 0x11, 0x12, 0x2B, 0x2C, 0x2D, 0x14, 0x15, 0x16, 0x2E, 0x2F, 0x30];
  function faults(v, bike) {
    const decode = (group, errors, sign) => {
      const out = [];
      for (let bit = 0; bit < 8; bit++) {
        if (!((errors >> bit) & 1)) continue;
        const d = FAULTS[group][bit];
        if (!d) { out.push({ name: 'Unknown ' + group + ' fault, bit ' + bit, detail: '' }); continue; }
        out.push({
          name: (bike === 'mv750' && group === 'sensor' && MV_FAULTS[bit]) || d[0],
          detail: group === 'function' ? (sign ? 'flags ' + hex2(sign) + 'h' : '') : (sign >> bit) & 1 ? d[1] : d[2],
        });
      }
      return out;
    };
    const g = (c) => v[c] || 0;
    return {
      current: decode('sensor', g(0x10), g(0x2B)).concat(decode('output', g(0x11), g(0x2C)), decode('function', g(0x12), g(0x2D))),
      stored: decode('sensor', g(0x14), g(0x2E)).concat(decode('output', g(0x15), g(0x2F)), decode('function', g(0x16), g(0x30))),
    };
  }

  const PART_CODES = []; for (let c = 0x17; c <= 0x21; c++) PART_CODES.push(c);
  function partNumber(v, bike) {
    return PART_CODES.slice(0, BIKES[bike].partLength).map((c) => (v[c] >= 32 && v[c] < 127 ? String.fromCharCode(v[c]) : ' ')).join('').trim();
  }
  /** What to say when the part number belongs to the other kind of ECU than the one chosen, or ''. */
  function mismatch(part, bike) {
    const is15 = part.indexOf('61600511') === 0, is16 = part.indexOf('616002720') === 0 || part.indexOf('61600431') === 0;
    const tail = ' Do not run tests: choose the right ECU in Settings first, because the test codes differ.';
    if (is15 && bike !== 'ducati15m') return 'This ECU reports a 1.5M part number, but the page is set up for ' + BIKES[bike].label + '.' + tail;
    if (is16 && bike === 'ducati15m') return 'This ECU reports a 1.6M part number, but the page is set up for Ducati 1.5M.' + tail;
    return '';
  }

  // ---------------------------------------------------------------- throttle setup
  const BASELINE_MV = 150;
  const IDLE = [['916', 318, 1.6], ['748', 287, 1.3], ['748 USA', 344, 1.85], ['748 Swiss', 308, 1.5], ['748R', 381, 2.2], ['996', 423, 2.6], ['ST4 Euro', 344, 1.85], ['ST4 USA / Swiss', 402, 2.4]];
  const stepsAround = (mv) => { const x = mv / (VOLTS * 1000); return [Math.floor(x), Math.ceil(x)]; };
  const fit = (raw, mv) => { const s = stepsAround(mv); return raw < s[0] ? -1 : raw > s[1] ? 1 : 0; };
  /** What a slow sweep of the throttle showed: a worn sensor leaps away from its neighbours and comes back. */
  function sweep(raw) {
    const r = { samples: raw.length, lo: raw.length ? Math.min.apply(null, raw) : 0, hi: raw.length ? Math.max.apply(null, raw) : 0, spikes: 0, biggest: 0 };
    const steps = [];
    for (let i = 1; i < raw.length; i++) { const s = Math.abs(raw[i] - raw[i - 1]); r.biggest = Math.max(r.biggest, s); if (s) steps.push(s); }
    steps.sort((a, b) => a - b);
    const limit = Math.max(6, 3 * (steps.length ? steps[steps.length >> 1] : 0));
    for (let i = 1; i < raw.length - 1; i++) {
      const a = raw[i] - raw[i - 1], b = raw[i] - raw[i + 1];
      if (Math.abs(a) >= limit && Math.abs(b) >= limit && a > 0 === b > 0) r.spikes++;
    }
    r.enough = r.hi - r.lo >= 60 && r.samples >= 30;
    r.wideOpen = r.hi >= 200;
    return r;
  }

  // ---------------------------------------------------------------- widebands
  /** Two points: millivolts, lambda x 1000, twice. What the box stores and uses. */
  const WIDEBANDS = { 'AEM X-Series': [500, 580, 4500, 1228], 'Innovate, factory setting': [0, 500, 5000, 1523] };
  const calName = (c) => { for (const k in WIDEBANDS) if (WIDEBANDS[k].join() === c.join()) return k; return c[0] === c[2] ? 'off' : (c[0] / 1000).toFixed(2) + ' V = ' + (c[1] / 1000).toFixed(3) + ', ' + (c[2] / 1000).toFixed(2) + ' V = ' + (c[3] / 1000).toFixed(3); };
  function lambda(cal, mv) {
    if (!cal || cal[0] === cal[2] || mv < Math.min(cal[0], cal[2]) - 25 || mv > Math.max(cal[0], cal[2]) + 25) return null;
    const l = (cal[1] + (mv - cal[0]) * (cal[3] - cal[1]) / (cal[2] - cal[0])) / 1000;
    return l > 0 ? l : null;
  }

  // ---------------------------------------------------------------- the map grid
  const nearest = (axis, v) => { let b = 0; for (let i = 1; i < N; i++) if (Math.abs(axis[i] - v) < Math.abs(axis[b] - v)) b = i; return b; };
  const cell = (grid, rpm, raw) => [nearest(grid.rpm, rpm), nearest(grid.tps, Scale.deg(raw) * 409.6)];

  // ---------------------------------------------------------------- the log, in the app's columns
  const OUT = ['time_s', 'rpm', 'tps_raw', 'tps_deg', 'inj_ms', 'advance_deg', 'water_c', 'air_c', 'baro_mmhg', 'battery_v', 'fgstat_hex', 'rpm_cell', 'tps_cell',
    'gps_kmh', 'rpm_per_kmh', 'gps_lat', 'gps_lon', 'gps_acc_m', 'accel_x', 'accel_y', 'accel_z', 'phone_baro_mmhg', 'mix_screw', 'baro_raw',
    'lambda_1', 'lambda_2', 'wb1_v', 'wb2_v', 'coil1_dwell_ms', 'coil2_dwell_ms', 'coil1_charge_ms', 'coil2_charge_ms', 'inj_vert_ms', 'gear'];
  const fx = (v, d) => (v === null || v === undefined || isNaN(v) ? '' : v.toFixed(d));
  function row(d, t0, grid) {
    const c = cell(grid, d.rpm, d.tps), k = d.coils;
    return [fx(d.t - t0, 3), d.rpm, d.tps, fx(Scale.deg(d.tps), 1), fx(d.injMs, 3), fx(d.adv, 1), d.water, d.air, d.baro, fx(d.battery, 2), hex2(d.fg), c[0], c[1],
      '', '', '', '', '', '', '', '', '', d.screw ? d.screw.position : '', d.baroRaw,
      fx(d.lambda[0], 3), fx(d.lambda[1], 3), fx(d.wb[0], 3), fx(d.wb[1], 3),
      k ? fx(k.dwellMs[0], 3) : '', k ? fx(k.dwellMs[1], 3) : '', k ? fx(k.chargeMs[0], 3) : '', k ? fx(k.chargeMs[1], 3) : '', fx(d.injVertMs, 3),
      ''].join(',');      // gear: the page has no road speed to work it out from. The viewer works it out, where a log has GPS.
  }
  function fileName(d) {
    const p = (n) => (n < 10 ? '0' : '') + n;
    return '16m_box_' + d.getFullYear() + p(d.getMonth() + 1) + p(d.getDate()) + '_' + p(d.getHours()) + p(d.getMinutes()) + p(d.getSeconds()) + '.csv';
  }

  // ---------------------------------------------------------------- the link
  const STATES = ['starting', 'waiting for the ECU', 'handshake', 'connected', 'running a test', 'ECU lost, looking for it', 'LINE FAULT: no 12 V at the box, or the line is held'];
  const POLLING = 3, IN_TEST = 4;
  const PHASES = {
    3: 'Failed: the ECU says the test did not pass.', 4: 'Stopped.', 5: 'The ECU did not accept test mode. It refuses while the engine is turning.',
    6: 'The ECU did not acknowledge the test.', 7: 'No result from the ECU before the timeout.', 8: 'The engine is turning, and the ECU ignores test mode while it is. Stop the engine and try again.',
  };
  const NAKS = { 1: 'The box does not run that.', 2: 'The box is busy with a test.', 3: 'The box has no contact with the ECU.', 4: 'The box did not understand.', 5: 'The box has not been set up.' };

  /**
   * One conversation with the box. [send] takes a command as hex and returns a promise. Events, by
   * [on]: sample, status, stats, cal, connected (the ECU was found, or found again), lost.
   */
  class Link {
    constructor(send, options) {
      const o = options || {};
      this.sendHex = send;
      this.on = o.on || (() => {});
      this.log = o.log || (() => {});
      this.setTimer = o.setTimeout || ((f, ms) => setTimeout(f, ms));
      this.tag = 128 + Math.floor(Math.random() * 100);       // the app counts up from 1; both hear every answer
      this.d = {}; this.cal = [[0, 0, 0, 0], [0, 0, 0, 0]];
      this.status = null; this.stats = null; this.waiting = []; this.queue = Promise.resolve();
      this.running = null; this.analog = null; this.high = 0; this.lastUs = 0; this.missed = 0; this.seq = -1;
      this.ext = null; this.extra = {};
    }
    send(bytes) { return this.sendHex(hexOf(bytes)); }
    hello() { return this.send([0x10]); }
    get polling() { return !!this.status && this.status.state === POLLING; }

    /** Frames as hex, separated by commas. */
    feed(text) { text.split(',').forEach((h) => { if (/^([0-9a-f]{2}){1,20}$/i.test(h)) this.frame(bytesOf(h)); }); }

    frame(b) {
      const u16 = (i) => b[i] | (b[i + 1] << 8), s16 = (i) => (u16(i) << 16) >> 16;
      if (b[0] === 0x01 && b.length >= 15) {
        const seq = u16(1), us = (u16(3) + u16(5) * 65536);
        if (this.seq >= 0) this.missed += (seq - this.seq - 1) & 0xFFFF;
        this.seq = seq;
        if (us < this.lastUs) this.high += 4294967296;         // the box's clock wraps every 71.6 minutes
        this.lastUs = us;
        this.value(b[12], b[13]);
        const d = this.d;
        d.t = (this.high + us) / 1e6;
        d.rpm = Scale.rpm(u16(7)); d.injMs = Scale.injMs(u16(9)); d.tps = b[11];
        const a = this.analog && this.analog.seq === seq ? this.analog : null;
        d.wb = [0, 1].map((i) => (a && (a.valid >> i) & 1 ? a.mv[i] / 1000 : null));
        d.lambda = d.wb.map((v, i) => (v === null ? null : lambda(this.cal[i], v * 1000)));
        if (['adv', 'water', 'air', 'baro', 'battery', 'fg', 'trim'].every((k) => d[k] !== undefined)) this.on('sample', Object.assign({}, d, this.extra));
      } else if (b[0] === 0x02 && b.length >= 15) {
        const was = this.status, up = u16(13);
        const s = this.status = { state: b[1], text: STATES[b[1]] || '?', flags: b[2], link: b[3], version: b[4] + '.' + b[5], wake: b.slice(6, 12), found: b[12], uptime: up };
        if (was && up < was.uptime) { this.high = 0; this.lastUs = 0; this.seq = -1; this.on('restarted'); }
        this.on('status', s);
        const now = s.state === POLLING;
        if (now && (!was || was.state !== POLLING || was.found !== s.found || up < was.uptime)) this.on('connected');
        if (!now && was && was.state === POLLING && s.state !== IN_TEST) { this.d = {}; this.ext = null; this.extra = {}; this.on('lost'); }
      } else if (b[0] === 0x03 && b.length >= 3) {
        const pairs = [];
        for (let i = 0; i < (b[2] & 0x7F); i++) pairs.push([b[3 + 2 * i], b[4 + 2 * i]]);
        if (b[1] === 0) pairs.forEach((p) => this.value(p[0], p[1]));
        this.waiting.filter((w) => w.tag === b[1]).forEach((w) => { pairs.forEach((p) => { w.got[p[0]] = p[1]; }); if (!(b[2] & 0x80)) w.done(null); });
      } else if (b[0] === 0x04 && b.length >= 5) {
        const r = this.running;
        if (r && r.code === b[1]) { if (b[2] === 1) r.progress('running'); else r.done(b[2]); }
      } else if (b[0] === 0x05 && b.length >= 12) {
        this.on('stats', this.stats = { requests: u16(1), mean: u16(3), longest: u16(5), timeouts: b[7], rereads: b[8], dropped: b[9], samples: u16(10) });
      } else if (b[0] === 0x06 && b.length >= 4) {
        const why = NAKS[b[3]] || 'Refused.';
        if (b[1] === 0x11) this.waiting.filter((w) => w.tag === b[2]).forEach((w) => w.done(new Error(why)));
        else if (b[1] === 0x12 && this.running && this.running.code === b[2]) this.running.done(0, why);
        else this.log('The box refused command ' + hex2(b[1]) + 'h: ' + why);
      } else if (b[0] === 0x07 && b.length >= 8) this.analog = { seq: u16(1), mv: [s16(3), s16(5)], valid: b[7] };
      else if (b[0] === 0x08 && b.length >= 17) { this.cal = [0, 1].map((c) => [0, 2, 4, 6].map((k) => u16(1 + 8 * c + k))); this.on('cal', this.cal); }
    }
    value(code, v) {
      const d = this.d;
      if (code === 0x05) d.adv = Scale.adv(v);
      else if (code === 0x08) d.water = Scale.temp(v);
      else if (code === 0x07) d.air = Scale.temp(v);
      else if (code === 0x06) { d.baro = Scale.baro(v); d.baroRaw = v; }
      else if (code === 0x0A) d.battery = Scale.battery(v);
      else if (code === 0x0F) d.trim = v;
      else if (code === 0x13) d.fg = v;
    }

    /** Reads request codes, one lot at a time. Resolves to {code: value}. */
    readVars(codes) {
      const one = (part) => new Promise((resolve, reject) => {
        this.tag = this.tag >= 255 ? 128 : this.tag + 1;
        const w = { tag: this.tag, got: {}, done: (e) => { this.waiting = this.waiting.filter((x) => x !== w); if (e) reject(e); else resolve(w.got); } };
        this.waiting.push(w);
        this.setTimer(() => w.done(new Error('No answer from the box.')), 4000);
        this.send([0x11, w.tag].concat(part)).catch(w.done);
      });
      const run = async () => { const out = {}; for (let i = 0; i < codes.length; i += 16) Object.assign(out, await one(codes.slice(i, i + 16))); return out; };
      const p = this.queue.then(run);
      this.queue = p.catch(() => {});
      return p;
    }

    /** Runs a test. Resolves to {ok, text}. */
    runTest(t, progress) {
      if (!t.allowed) return Promise.resolve({ ok: false, text: 'The box does not run test ' + hex2(t.code) + 'h.' });
      if (this.running) return Promise.resolve({ ok: false, text: 'Another test is running.' });
      return new Promise((resolve) => {
        const r = this.running = { code: t.code, progress: progress, done: (phase, why) => {
          if (this.running !== r) return;
          this.running = null;
          resolve({ ok: phase === 2, text: phase === 2 ? 'Completed. The ECU reports the test passed.' : why || PHASES[phase] || 'Ended.' });
        } };
        this.setTimer(() => r.done(0, 'No result from the box before the timeout.'), t.timeout + 8000);
        this.send([0x12, t.code]).catch((e) => r.done(0, e.message));
      });
    }
    cancelTest() { return this.send([0x13]); }
    setCal(input, c) { const le = (v) => [v & 0xFF, v >> 8]; return this.send([0x14, input].concat(le(c[0]), le(c[1]), le(c[2]), le(c[3]))); }

    /** What the chip reports beyond a stock one: the mixture screw, the coils, the vertical injector. */
    async detect() {
      this.ext = null; this.extra = {};
      const m = await this.readVars([0x26, 0x27]);
      if (m[0x26] !== 0x16 || m[0x27] !== 0x4D) return null;
      const v = await this.readVars([0x28, 0x24, 0x29, 0x2A, 0x23]);
      let features = 1, top = 0x30;
      if (v[0x28] >= 2) { const x = await this.readVars([0x31, 0x32]); features = x[0x31]; top = Math.min(0x4F, Math.max(0x30, x[0x32])); }
      return this.ext = { version: v[0x28], screw: !!(features & 1), coils: !!(features & 2) && top >= 0x3E, vert: v[0x28] >= 4 && !!(features & 8) && top >= 0x40,
        atKeyOn: v[0x24], gain: v[0x29], allowed: v[0x2A] === 0, kneeHi: v[0x23] };
    }
    async readExtras(slow) {
      const e = this.ext;
      if (!e) return;
      if (e.screw) { const v = await this.readVars([0x22, 0x25]); this.extra.screw = { position: v[0x22], inUse: v[0x25] !== 0, atKeyOn: e.atKeyOn, gain: e.gain, allowed: e.allowed, kneeHi: e.kneeHi }; }
      if (e.vert) { const v = await this.readVars([0x3F, 0x40]); this.extra.injVertMs = Scale.injMs((v[0x3F] << 8) | v[0x40]); }
      if (e.coils && slow) {
        const v = await this.readVars([0x33, 0x34, 0x35, 0x36, 0x37, 0x38, 0x39, 0x3A, 0x3B, 0x3C, 0x3D, 0x3E]);
        const w = (h) => ((v[h] << 8) | v[h + 1]) * 2 / 1000;
        this.extra.coils = { dwellMs: [w(0x33), w(0x35)], chargeMs: [w(0x37), w(0x39)], mult: [v[0x3B], v[0x3C]], fixedMs: v[0x3D] * 0.08, adaptive: !!(v[0x3E] & 1) };
      }
    }
  }

  /** What the mixture screw does, in words. The sums are the ECU's own. */
  function screwText(s, rpm) {
    if (!s.allowed) return 'This chip has the screw switched off. Turning it does nothing.';
    const knee = s.kneeHi ? Math.floor(15000000 / (s.kneeHi << 8)) : 0, off = 0x80 - s.position;
    let ms = Math.min(0xFF, ((Math.abs(off) * s.gain) >> 8) * 2) * 4 / 1000;
    if (knee > 0 && rpm > knee) ms *= knee / rpm;
    const does = !ms ? 'is at the middle and changes nothing' : (off > 0 ? 'adds ' : 'removes ') + ms.toFixed(3) + ' ms of injector time (' + (off > 0 ? 'richer' : 'leaner') + ')';
    return s.inUse ? 'In use. At this position it ' + does + '.' + (knee ? ' Full effect up to ' + knee + ' rpm, fading above.' : '')
      : 'Ignored by the ECU. It takes the screw into use once it has been turned more than 16 from where it sat at key-on; it is ' + Math.abs(s.position - s.atKeyOn) + ' away now.';
  }

  const api = { N, Scale, GRIDS, BIKES, TESTS, BOX_RUNS, test, FAULTS, FAULT_CODES, faults, PART_CODES, partNumber, mismatch, BASELINE_MV, IDLE, stepsAround, fit, sweep,
    WIDEBANDS, calName, lambda, cell, OUT, row, fileName, STATES, POLLING, IN_TEST, Link, screwText, hex2, bytesOf, hexOf };
  root.M16 = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(typeof window !== 'undefined' ? window : globalThis);
