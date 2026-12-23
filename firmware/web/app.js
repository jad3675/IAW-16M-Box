// The wifi page: drawing, buttons and storage. What the values mean is in m16.js.
(function () {
  'use strict';
  const $ = (id) => document.getElementById(id), M = window.M16;
  const el = (tag, text, cls) => { const e = document.createElement(tag); if (text !== undefined) e.textContent = text; if (cls) e.className = cls; return e; };
  const store = { get: (k, d) => { try { const v = localStorage.getItem('m16-' + k); return v === null ? d : JSON.parse(v); } catch (e) { return d; } }, set: (k, v) => { try { localStorage.setItem('m16-' + k, JSON.stringify(v)); } catch (e) { /* private browsing */ } } };
  const clock = () => new Date().toTimeString().slice(0, 8);

  let bike = store.get('bike', 'ducati'); if (!M.BIKES[bike]) bike = 'ducati';
  let gridName = store.get('grid', M.BIKES[bike].grids[0]), chip = null;
  const grid = () => (chip ? { rpm: chip.rpm, tps: chip.deg.map((d) => d * 409.6) } : M.GRIDS[gridName]);
  let live = null, smooth = null, last = 0, hz = 0, lastT = 0, held = false, part = '', faults = null, ready = false;

  // ------------------------------------------------------------ log
  const lines = [];
  function log(s) { lines.push(clock() + '  ' + s); if (lines.length > 1000) lines.shift(); if (tab === 'log') showLog(); }
  function showLog() { const p = $('logText'), end = p.scrollTop + p.clientHeight > p.scrollHeight - 30; p.textContent = lines.join('\n'); if (end) p.scrollTop = p.scrollHeight; }

  // ------------------------------------------------------------ tabs
  let tab = 'live';
  const TABS = { live: 'Live', record: 'Record', faults: 'Faults', tests: 'Tests', log: 'Log', settings: 'Settings' };
  for (const k in TABS) { const b = el('button', TABS[k]); b.id = 'tab-' + k; b.setAttribute('role', 'tab'); b.onclick = () => show(k); $('nav').appendChild(b); }
  function show(k) {
    tab = k;
    document.querySelectorAll('section[data-tab]').forEach((s) => s.classList.toggle('on', s.dataset.tab === k));
    for (const t in TABS) $('tab-' + t).setAttribute('aria-selected', String(t === k));
    if (k === 'log') showLog();
    window.scrollTo(0, 0); refresh();
  }

  // ------------------------------------------------------------ the link
  const link = new M.Link((hex) => fetch('/command', { method: 'POST', headers: { 'X-16M': '1' }, body: hex }).then((r) => { if (!r.ok) throw new Error('The box did not take the command (' + r.status + ').'); }), { on: event, log: log });
  let es = null, heard = 0;
  function open() {
    if (es) es.close();
    es = new EventSource('/link');
    heard = Date.now();
    es.onopen = () => link.hello().catch(() => {});
    es.onmessage = (e) => { heard = Date.now(); link.feed(e.data); };
    es.onerror = () => { live = null; say('no link to the box', false); };
  }
  function say(text, ok) { $('state').textContent = text; $('state').className = ok ? 'ok' : ''; }

  let lastState = -1;
  function event(name, x) {
    if (name === 'sample') sample(x);
    else if (name === 'status') {
      say(x.text, x.state === M.POLLING);
      if (x.state !== lastState) { lastState = x.state; log('Box: ' + x.text); }
    } else if (name === 'connected') connected();
    else if (name === 'lost') { live = null; ready = false; log('The ECU stopped answering'); }
    else if (name === 'restarted') log('The box restarted');
    else if (name === 'cal') drawWideband();
    else if (name === 'stats') { if (x.timeouts || x.dropped || x.mean > 4300) log('Timing: mean ' + x.mean + ' us (one ECU tick is 4096), longest ' + x.longest + ', ' + x.timeouts + ' timeouts, ' + x.dropped + ' frames dropped'); }
  }

  let turn = 0;
  async function connected() {
    const mine = ++turn;
    ready = false; faults = null; part = '';
    try {
      part = M.partNumber(await link.readVars(M.PART_CODES), bike);
      if (mine !== turn) return;
      log('ECU part number ' + (part || 'blank'));
      warn();
      await readFaults();
      const x = await link.detect();
      log(x ? 'Chip extension version ' + x.version : 'Stock diagnostic table: no screw or coil readout in this chip');
      ready = true;
    } catch (e) { log('Reading the ECU: ' + e.message); }
    refresh();
  }
  let wrong = false;          // the part number is another kind of ECU's, whose test codes differ: no tests
  function warn() { const m = part ? M.mismatch(part, bike) : ''; wrong = !!m; $('alert').textContent = m; $('alert').hidden = !m; }
  async function readFaults() {
    faults = M.faults(await link.readVars(M.FAULT_CODES), bike);
    log('Faults: ' + faults.current.length + ' present, ' + faults.stored.length + ' stored');
    drawFaults();
  }
  // What a modified chip reports, a little now and then.
  let extraN = 0;
  setInterval(() => { if (ready && link.polling && link.ext && !link.running && (tab === 'tests' || tab === 'live' || recording)) link.readExtras(extraN++ % 3 === 0).catch(() => {}); }, 1500);
  setInterval(() => {
    if (Date.now() - heard > 6000) { say('no link to the box', false); live = null; open(); }      // a sleeping phone can leave the stream half open
  }, 2000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden && Date.now() - heard > 3000) open(); });

  // ------------------------------------------------------------ samples
  const HISTORY = 9000;                    // five minutes at 30 a second
  let history = [];
  const cells = { time: new Float64Array(256), l1: new Float64Array(256), n1: new Uint32Array(256), l2: new Float64Array(256), n2: new Uint32Array(256) };
  let now = -1, sweeping = null, swept = null;
  function sample(d) {
    const dt = d.t - lastT;
    if (lastT && dt > 0 && dt < 5) hz = hz ? hz * 0.95 + 0.05 / dt : 1 / dt;
    live = d; last = Date.now();
    history.push(d); if (history.length > HISTORY + 500) history = history.slice(-HISTORY);
    if (d.fg & 2) {
      const c = M.cell(grid(), d.rpm, d.tps), i = now = c[1] * 16 + c[0];
      if (lastT && dt > 0 && dt <= 1) cells.time[i] += dt;
      if (d.lambda[0] !== null) { cells.l1[i] += d.lambda[0]; cells.n1[i]++; }
      if (d.lambda[1] !== null) { cells.l2[i] += d.lambda[1]; cells.n2[i]++; }
    } else now = -1;
    lastT = d.t;
    if (recording) record(d);
    if (sweeping) sweeping.push(d.tps);
    smooth = blend(smooth, d);
  }
  function blend(s, d) {
    const mix = (a, b) => (a === null || a === undefined || b === null || b === undefined || isNaN(a) ? b : a + 0.2 * (b - a));
    if (!s || d.t - s.t > 1) return Object.assign({}, d);
    const o = Object.assign({}, d);
    ['rpm', 'injMs', 'adv', 'battery', 'injVertMs'].forEach((k) => { o[k] = mix(s[k], d[k]); });
    o.tpsS = mix(s.tpsS === undefined ? s.tps : s.tpsS, d.tps);
    o.lambda = d.lambda.map((v, i) => mix(s.lambda[i], v)); o.wb = d.wb.map((v, i) => mix(s.wb[i], v));
    return o;
  }

  // ------------------------------------------------------------ live tiles
  const V = 5 / 255, sign = (n) => (n > 0 ? '+' : '') + n;
  const TILES = {
    rpm: ['Engine speed', 'rpm', (d) => d.rpm, (v) => String(Math.round(v / 10) * 10), (d) => (d.fg & 2 ? 'Engine turning' : 'Engine stopped'), 0, 11000],
    battery: ['Battery', 'V', (d) => d.battery, (v) => v.toFixed(1), () => '', 8, 16],
    throttle: ['Throttle', 'V', (d) => (d.tpsS === undefined ? d.tps : d.tpsS) * V, (v) => v.toFixed(2), (d) => M.Scale.deg(d.tps).toFixed(1) + '°' + (d.fg & 8 ? ', closed' : ''), 0, 5],
    water: ['Water', '°C', (d) => d.water, (v) => v.toFixed(0), (d) => M.Scale.f(d.water) + ' °F', 0, 120],
    air: ['Air', '°C', (d) => d.air, (v) => v.toFixed(0), (d) => M.Scale.f(d.air) + ' °F', -10, 60],
    inj: ['Injector', 'ms', (d) => d.injMs, (v) => v.toFixed(2), (d) => (d.injVertMs !== undefined ? 'horizontal; vertical ' + d.injVertMs.toFixed(2) : M.BIKES[bike].injectorOf), 0, 12],
    adv: ['Advance', '°', (d) => d.adv, (v) => v.toFixed(1), () => '', 0, 50],
    baro: ['Barometer', 'mmHg', (d) => d.baro, (v) => v.toFixed(0), (d) => Math.round(d.baro * 1.33322) + ' mbar', 600, 800],
    trim: ['Throttle offset', '', (d) => d.trim - 128, (v) => sign(v), (d) => 'raw ' + M.hex2(d.trim) + 'h, not the mixture screw', -128, 128],
    l1: ['Lambda 1', '', (d) => d.lambda[0], (v) => v.toFixed(2), (d) => wbText(d, 0), 0.7, 1.3],
    l2: ['Lambda 2', '', (d) => d.lambda[1], (v) => v.toFixed(2), (d) => wbText(d, 1), 0.7, 1.3],
  };
  function wbText(d, i) { return M.calName(link.cal[i]) === 'off' ? 'no controller chosen' : d.wb[i] === null ? 'no reading' : d.wb[i].toFixed(2) + ' V' + (d.lambda[i] === null ? ', sensor not ready' : ', AFR ' + (d.lambda[i] * 14.7).toFixed(1)); }
  const tiles = {};
  for (const k in TILES) {
    const b = el('button', undefined, 'g' + (k === 'rpm' ? ' wide' : '')), v = el('span', '-'), sub = el('i'), cv = el('canvas'), top = el('b', TILES[k][0]), unit = el('small', TILES[k][1]), box = el('div');
    box.append(v, unit); b.append(cv, top, box, sub); b.onclick = () => openGraph(k); $('tiles').appendChild(b);
    tiles[k] = { v: v, sub: sub, cv: cv, box: b };
  }
  $('hold').onclick = () => { held = !held; $('hold').textContent = held ? 'Resume' : 'Hold'; $('hold').classList.toggle('on', held); };

  function drawLive() {
    if (held) return;
    const d = live && Date.now() - last < 1500 ? smooth : null;
    for (const k in TILES) {
      const t = TILES[k], v = d ? t[2](d) : null;
      tiles[k].v.textContent = v === null || v === undefined || isNaN(v) ? '-' : t[3](v);
      tiles[k].sub.textContent = d ? t[4](d) : '';
      plot(tiles[k].cv, k, 60, false);
    }
  }
  function sized(cv) { const r = window.devicePixelRatio || 1, w = Math.round(cv.clientWidth * r), h = Math.round(cv.clientHeight * r); if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; } const g = cv.getContext('2d'); g.setTransform(r, 0, 0, r, 0, 0); g.clearRect(0, 0, w, h); return g; }
  /** One reading over the last [secs], as the average of each column. Returns what it saw. */
  function plot(cv, k, secs, large, behind) {
    const g = behind || sized(cv), w = cv.clientWidth, h = cv.clientHeight, t = TILES[k], n = Math.min(300, Math.max(30, w >> (large ? 0 : 1)));
    if (!history.length || !w) return null;
    const end = history[history.length - 1].t, sum = new Float64Array(n), cnt = new Uint32Array(n);
    let lo = Infinity, hi = -Infinity;
    for (let i = history.length - 1; i >= 0; i--) {
      const age = end - history[i].t; if (age > secs || age < 0) break;
      const v = t[2](history[i]); if (v === null || v === undefined || isNaN(v)) continue;
      const c = Math.min(n - 1, Math.floor((1 - age / secs) * n)); sum[c] += v; cnt[c]++; if (v < lo) lo = v; if (v > hi) hi = v;
    }
    if (hi < lo) return null;
    let a = t[5], b = t[6];
    if (large && !behind) { const least = (t[6] - t[5]) / 5, mid = (lo + hi) / 2, s = Math.max(hi - lo, least) * 0.56; a = mid - s; b = mid + s; }
    g.strokeStyle = behind ? 'rgba(154,160,166,.35)' : '#f0b429'; g.lineWidth = large ? 2 : 1.5; g.beginPath();
    let pen = false;
    for (let c = 0; c < n; c++) { if (!cnt[c]) { if (secs / n > 0.2) pen = false; continue; } const x = (c + 0.5) / n * w, y = h - 3 - (sum[c] / cnt[c] - a) / (b - a) * (h - 6); if (pen) g.lineTo(x, y); else g.moveTo(x, y); pen = true; }
    g.stroke();
    return { lo: lo, hi: hi, a: a, b: b };
  }
  let graph = null, span = 60;
  function openGraph(k) { graph = k; $('graphOver').hidden = false; drawGraph(); }
  function drawGraph() {
    if (!graph) return;
    const t = TILES[graph], cv = $('graph');
    $('graphName').textContent = t[0]; $('graphSpan').textContent = span === 60 ? 'Show 5 minutes' : 'Show 1 minute';
    const g = sized(cv);
    if (graph !== 'rpm') plot(cv, 'rpm', span, true, g);
    // the reading itself goes on top, so it is measured first and drawn second
    const c2 = document.createElement('canvas'); c2.style.cssText = 'position:absolute;visibility:hidden;width:' + cv.clientWidth + 'px;height:' + cv.clientHeight + 'px'; cv.parentNode.appendChild(c2);
    const r = plot(c2, graph, span, true); g.drawImage(c2, 0, 0, cv.clientWidth, cv.clientHeight); c2.remove();
    if (r) { g.fillStyle = '#9aa0a6'; g.font = '12px sans-serif'; g.fillText(r.b.toFixed(t[6] - t[5] > 50 ? 0 : 2), 4, 14); g.fillText(r.a.toFixed(t[6] - t[5] > 50 ? 0 : 2), 4, cv.clientHeight - 6); }
    $('graphText').textContent = r ? 'Lowest ' + t[3](r.lo) + ', highest ' + t[3](r.hi) + ' ' + t[1] + '.' + (graph === 'rpm' ? '' : ' Engine speed is behind it in grey.') : 'Nothing yet.';
  }
  $('graphClose').onclick = () => { graph = null; $('graphOver').hidden = true; };
  $('graphSpan').onclick = () => { span = span === 60 ? 300 : 60; drawGraph(); };

  // ------------------------------------------------------------ recording, kept in this browser's own database
  let db = null; const memory = new Map();
  const dbReady = new Promise((done) => {
    let q; try { q = indexedDB.open('m16box', 1); } catch (e) { return done(); }
    q.onupgradeneeded = () => { q.result.createObjectStore('logs', { keyPath: 'name' }); q.result.createObjectStore('rows'); };
    q.onsuccess = () => { db = q.result; done(); }; q.onerror = q.onblocked = () => done();
  });
  const ask = (names, mode, work) => new Promise((ok, no) => { const t = db.transaction(names, mode), r = work(t); t.oncomplete = () => ok(r && r.result); t.onerror = t.onabort = () => no(t.error); });
  const put = async (meta, text) => { if (!db) { const m = memory.get(meta.name) || { meta: meta, text: '' }; m.meta = meta; m.text += text; memory.set(meta.name, m); return; }
    await ask(['logs', 'rows'], 'readwrite', (t) => { t.objectStore('logs').put(meta); if (text) t.objectStore('rows').put(text, [meta.name, meta.parts]); }); };
  const all = () => (db ? ask(['logs'], 'readonly', (t) => t.objectStore('logs').getAll()) : Promise.resolve([...memory.values()].map((m) => m.meta)));
  const span_ = (name) => IDBKeyRange.bound([name, 0], [name, 1e9]);
  const text = async (name) => (db ? (await ask(['rows'], 'readonly', (t) => t.objectStore('rows').getAll(span_(name)))).join('') : memory.get(name).text);
  const remove = async (name) => { if (!db) { memory.delete(name); return; } await ask(['logs', 'rows'], 'readwrite', (t) => { t.objectStore('logs').delete(name); t.objectStore('rows').delete(span_(name)); }); };

  let recording = null;
  function record(d) {
    const r = recording;
    if (r.t0 === null) r.t0 = d.t;
    r.t = d.t - r.t0;
    r.buf.push(M.row(d, r.t0, grid())); r.rows++;
    if (r.buf.length >= 300) flush(r);                // ten seconds at a time, so a phone that dies loses no more than that
  }
  function flush(r) {
    const body = (r.parts ? '' : M.OUT.join(',') + '\n') + (r.buf.length ? r.buf.join('\n') + '\n' : '');
    r.buf = []; r.parts++; r.size += body.length;
    r.saving = (r.saving || Promise.resolve()).then(() => put({ name: r.name, rows: r.rows, secs: r.t, size: r.size, parts: r.parts }, body))
      .catch((e) => log('Could not keep the log in this browser: ' + (e && e.message)));
    return r.saving;
  }
  $('rec').onclick = async () => {
    if (recording) { const r = recording; recording = null; log('Recorded ' + r.rows + ' rows'); await flush(r); drawLogs(); }
    else { await dbReady; recording = { name: M.fileName(new Date()), t0: null, t: 0, rows: 0, parts: 0, size: 0, buf: [] }; log('Recording ' + recording.name); }
    refresh();
  };
  window.addEventListener('pagehide', () => { if (recording) flush(recording); });
  window.addEventListener('beforeunload', (e) => { if (recording) { e.preventDefault(); e.returnValue = ''; } });

  function save(name, body, type) { const a = el('a'); a.href = URL.createObjectURL(new Blob([body], { type: type })); a.download = name; document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 5000); }
  async function drawLogs() {
    await dbReady;
    const list = (await all().catch(() => [])).sort((a, b) => (a.name < b.name ? 1 : -1)), ul = $('logs');
    ul.textContent = '';
    if (!list.length) ul.appendChild(el('li', 'None yet', 'hint'));
    list.forEach((m) => {
      const li = el('li'), row = el('div', undefined, 'row');
      li.append(el('div', m.name), el('div', time(m.secs) + ', ' + m.rows + ' rows, ' + Math.ceil(m.size / 1024) + ' kB', 'hint'), row);
      const b = (t, f, cls) => { const x = el('button', t, 'small ' + (cls || 'quiet')); x.onclick = f; row.appendChild(x); };
      b('Save file', async () => { save(m.name, await text(m.name), 'text/csv'); });
      b('View', () => view(m.name));
      b('Delete', async () => { if (confirm('Delete ' + m.name + '? It cannot be brought back unless you saved the file.')) { await remove(m.name); drawLogs(); } });
      ul.appendChild(li);
    });
  }
  /** Opens the viewer and hands it the log, as if it had been picked there. */
  function view(name) {
    const w = window.open('/viewer', '_blank');
    if (!w) { alert('The browser stopped the viewer opening. Allow pop-ups for this address.'); return; }
    const body = text(name), hand = (input, file) => { const t = new w.DataTransfer(); t.items.add(file); input.files = t.files; input.dispatchEvent(new w.Event('change')); };
    w.addEventListener('load', async () => {
      hand(w.document.getElementById('fileInput'), new w.File([await body], name, { type: 'text/csv' }));
      if (chip) hand(w.document.getElementById('chipInput'), new w.File([chip.bytes], chip.name));
    });
  }
  const time = (s) => Math.floor(s / 60) + ':' + ('0' + Math.floor(s % 60)).slice(-2);

  // ------------------------------------------------------------ the heat map
  const MODES = { time: 'Time only', fuel: 'Fuel map', spark: 'Spark map', l1: 'Lambda 1', l2: 'Lambda 2' };
  let mode = 'time';
  for (const k in MODES) { const b = el('button', MODES[k], 'small quiet'); b.id = 'mode-' + k; b.onclick = () => { mode = k; drawHeat(); }; $('modes').appendChild(b); }
  $('heatReset').onclick = () => { for (const k in cells) cells[k].fill(0); drawHeat(); };
  function drawHeat() {
    for (const k in MODES) { const b = $('mode-' + k); b.classList.toggle('on', k === mode); b.disabled = (k === 'fuel' && !(chip && chip.fuel)) || (k === 'spark' && !(chip && chip.spark)) || (k === 'l1' && !cells.n1.some(Boolean)) || (k === 'l2' && !cells.n2.some(Boolean)); }
    if ($('mode-' + mode).disabled) { if (mode !== 'time') { mode = 'time'; return drawHeat(); } }
    const cv = $('heat'), g = sized(cv), w = cv.clientWidth, G = grid(), L = 30, B = 18, s = (w - L) / 16, h = (w - B) / 16, most = Math.max.apply(null, cells.time), total = cells.time.reduce((a, b) => a + b, 0);
    if (!w) return;
    g.textAlign = 'center'; g.textBaseline = 'middle'; g.font = Math.max(8, Math.floor(s * 0.42)) + 'px sans-serif';
    for (let t = 0; t < 16; t++) for (let r = 0; r < 16; r++) {
      const i = t * 16 + r, x = L + r * s, y = (15 - t) * h, f = most ? Math.sqrt(cells.time[i] / most) : 0;
      g.fillStyle = f ? 'rgb(' + Math.round(40 + 200 * f) + ',' + Math.round(46 + 110 * f) + ',' + Math.round(54 - 20 * f) + ')' : '#252930';
      g.fillRect(x + 0.5, y + 0.5, s - 1, h - 1);
      let txt = '';
      if (mode === 'fuel') txt = Math.round(chip.fuel[i]); else if (mode === 'spark') txt = Math.round(chip.spark[i]);
      else if (mode === 'l1' && cells.n1[i]) txt = (cells.l1[i] / cells.n1[i]).toFixed(2); else if (mode === 'l2' && cells.n2[i]) txt = (cells.l2[i] / cells.n2[i]).toFixed(2);
      if (txt !== '') { g.fillStyle = f > 0.6 ? '#111' : '#cfd2d6'; g.fillText(txt, x + s / 2, y + h / 2); }
      if (i === now && live) { g.strokeStyle = '#fff'; g.lineWidth = 2; g.strokeRect(x + 1, y + 1, s - 2, h - 2); }
    }
    g.fillStyle = '#9aa0a6'; g.font = '10px sans-serif';
    for (let k = 0; k < 16; k += 1) { if (k % 2 === 0) g.fillText((G.rpm[k] / 1000).toFixed(1), L + (k + 0.5) * s, w - B / 2); g.fillText((G.tps[k] / 409.6).toFixed(1), L / 2, (15 - k + 0.5) * h); }
    const top = [...cells.time].map((v, i) => [v, i]).filter((p) => p[0] > 0).sort((a, b) => b[0] - a[0]).slice(0, 3);
    $('heatText').textContent = 'Across: rpm x 1000. Up: throttle in degrees. White box: where it is now. ' + (total ? time(total) + ' of running. Most used: ' + top.map((p) => G.rpm[p[1] % 16] + ' rpm at ' + (G.tps[p[1] >> 4] / 409.6).toFixed(1) + '° (' + Math.round(100 * p[0] / total) + '%)').join(', ') + '.' : 'Fills in while the engine runs.');
    $('gridName').textContent = chip ? 'Grid from ' + chip.name : 'Grid: ' + gridName + ' breakpoints'; $('chipDrop').hidden = !chip;
  }
  function useChip(bytes, name, quiet) {
    const bad = window.M16Chip.problem(bytes), c = bad ? null : window.M16Chip.parse(bytes, name);
    $('chipError').textContent = c || quiet ? '' : bad || 'That does not look like a 1.6M chip image.';
    if (!c) return false;
    chip = c; for (const k in cells) cells[k].fill(0);
    log('Chip image ' + name + ' loaded. It stays in this browser.'); drawHeat(); return true;
  }
  $('chip').onchange = async (e) => {
    const f = e.target.files[0]; e.target.value = ''; if (!f) return;
    const b = new Uint8Array(await f.arrayBuffer());
    if (useChip(b, f.name)) { let s = ''; b.forEach((x) => { s += String.fromCharCode(x); }); store.set('chip', { name: f.name, data: btoa(s) }); }
  };
  $('chipDrop').onclick = () => { chip = null; store.set('chip', null); for (const k in cells) cells[k].fill(0); drawHeat(); };

  // ------------------------------------------------------------ faults and tests
  function drawFaults() {
    [['fNow', 'current', 'No faults present'], ['fOld', 'stored', 'No stored faults']].forEach((x) => {
      const ul = $(x[0]); ul.textContent = '';
      if (!faults) { ul.appendChild(el('li', 'Read when the ECU connects', 'hint')); return; }
      if (!faults[x[1]].length) ul.appendChild(el('li', x[2], 'ok'));
      faults[x[1]].forEach((f) => { const li = el('li', f.name); if (f.detail) li.appendChild(el('div', f.detail, 'hint')); ul.appendChild(li); });
    });
  }
  $('fRead').onclick = () => readFaults().catch((e) => log('Faults: ' + e.message));
  $('fClear').onclick = () => { if (confirm('Clear stored faults? This erases the fault memory in the ECU. The engine must be stopped.')) run(M.test('CLEAR_ERRORS', bike)); };

  const buttons = [];
  function drawTests() {
    const ul = $('tests'); ul.textContent = ''; buttons.length = 0;
    for (const id in M.TESTS) {
      if (id === 'CLEAR_ERRORS') continue;
      const t = M.test(id, bike), li = el('li', undefined, 'row'), words = el('div', undefined, 'grow'), b = el('button', 'Run', 'small');
      words.append(el('div', t.title), el('div', t.what + (t.allowed ? '' : ' Not through the box: it only passes the 1.6M\'s test codes.'), 'hint'));
      b.onclick = () => { if (confirm(t.title + '\n\n' + t.what + '\n\nThe engine must be stopped.')) run(t); };
      li.append(words, b); ul.appendChild(li); buttons.push({ b: b, allowed: t.allowed });
    }
  }
  async function run(t) {
    $('testOver').hidden = false; $('testName').textContent = t.title; $('testText').textContent = 'Entering test mode'; $('testText').className = '';
    const stop = $('testStop'); stop.textContent = 'Stop test'; stop.disabled = false;
    stop.onclick = () => { stop.disabled = true; link.cancelTest().catch(() => {}); };
    log('Test ' + M.hex2(t.code) + 'h, ' + t.title);
    const r = await link.runTest(t, () => { $('testText').textContent = 'Running'; });
    log(t.title + ': ' + r.text);
    $('testText').textContent = r.text; $('testText').className = r.ok ? 'ok' : 'warn';
    stop.textContent = 'OK'; stop.disabled = false; stop.onclick = () => { $('testOver').hidden = true; };
  }

  // ------------------------------------------------------------ widebands
  function drawWideband() {
    const box = $('wb'); if (box.contains(document.activeElement)) return; box.textContent = '';
    [0, 1].forEach((i) => {
      const cal = link.cal[i], name = M.calName(cal), row = el('div', undefined, 'row');
      box.append(el('p', 'Input ' + (i + 1) + ': ' + name), row);
      const b = (t, c) => { const x = el('button', t, 'small quiet' + (M.calName(c) === name ? ' on' : '')); x.onclick = () => link.setCal(i, c).catch((e) => log(e.message)); row.appendChild(x); };
      b('Off', [0, 0, 0, 0]); for (const k in M.WIDEBANDS) b(k.split(',')[0], M.WIDEBANDS[k]);
      const more = el('button', 'Other', 'small quiet'), form = el('div', undefined, 'row'); row.appendChild(more); form.hidden = true; box.appendChild(form);
      const nums = ['volts', 'lambda', 'volts', 'lambda'].map((p, k) => { const n = el('input'); n.type = 'number'; n.step = '0.001'; n.placeholder = p; n.setAttribute('aria-label', 'Point ' + (k < 2 ? 1 : 2) + ' ' + p); form.appendChild(n); return n; });
      const use = el('button', 'Use', 'small'); form.append(use, el('span', 'Two points from the controller\'s manual. Lambda, not AFR: divide a petrol AFR by 14.7.', 'hint'));
      more.onclick = () => { form.hidden = !form.hidden; };
      use.onclick = () => { const v = nums.map((n) => Math.round(parseFloat(n.value) * 1000)); if (v.some((x) => isNaN(x) || x < 0 || x > 65535) || v[0] === v[2] || !v[1] || !v[3]) { alert('Fill in all four, with two different voltages.'); return; } use.blur(); link.setCal(i, v).catch((e) => log(e.message)); };
    });
  }

  // ------------------------------------------------------------ throttle setup
  M.IDLE.forEach((t, i) => { const o = el('option', t[0]); o.value = i; $('thrModel').appendChild(o); });
  $('thrModel').value = store.get('idle', 0); $('thrModel').onchange = () => { store.set('idle', +$('thrModel').value); drawThrottle(); };
  $('thrOpen').onclick = () => { $('thrOver').hidden = false; drawThrottle(); }; $('thrClose').onclick = () => { $('thrOver').hidden = true; sweeping = null; };
  $('sweepBtn').onclick = () => { if (sweeping) { swept = M.sweep(sweeping); sweeping = null; } else { sweeping = []; swept = null; } drawThrottle(); };
  function mark(id, text, cls) { $(id).textContent = text; $(id).className = cls; }
  function drawThrottle() {
    if ($('thrOver').hidden) return;
    const d = live, duc = M.BIKES[bike].throttleSetup;
    $('thrSteps').hidden = !duc; $('thrOther').hidden = duc; $('sweepBtn').textContent = sweeping ? 'Stop' : swept ? 'Run again' : 'Start';
    if (!d) { $('thrMv').textContent = '-'; $('thrNow').textContent = 'No data from the ECU'; return; }
    const mv = M.Scale.mv(d.tps), t = M.IDLE[$('thrModel').value];
    $('thrMv').textContent = mv + ' mV   ' + M.Scale.deg(d.tps).toFixed(1) + '°';
    $('thrNow').textContent = 'Reading ' + d.tps + ' of 255' + (d.fg & 8 ? ', ECU counts the throttle as closed' : '') + ', ' + d.rpm + ' rpm';
    const f = M.fit(d.tps, M.BASELINE_MV);
    if (d.fg & 2) mark('thrBase', 'Stop the engine for this step', 'warn');
    else if (!f) mark('thrBase', 'On target: the ECU reads ' + mv + ' mV, a step next to 150', 'ok');
    else if (f < 0) mark('thrBase', 'Low: ' + mv + ' mV. Turn the sensor to raise it.', 'warn');
    else if (d.tps <= 12) mark('thrBase', 'High: ' + mv + ' mV. Turn the sensor to lower it.', 'warn');
    else mark('thrBase', mv + ' mV: the butterfly is not closed, or the sensor is a long way out', 'bad');
    const s = M.stepsAround(t[1]), g = M.fit(d.tps, t[1]);
    mark('thrIdle', 'Target for ' + t[0] + ': ' + t[1] + ' mV, ' + t[2] + '°. The nearest readings are ' + M.Scale.mv(s[0]) + ' and ' + M.Scale.mv(s[1]) + '. ' + (!g ? 'On target.' : g < 0 ? 'Low: wind the stop screw in.' : 'High: back the stop screw off.'), g ? 'warn' : 'ok');
    if (sweeping) mark('sweepText', 'Recording, ' + sweeping.length + ' readings', 'warn');
    else if (swept) {
      const r = swept, range = 'Lowest ' + M.Scale.mv(r.lo) + ', highest ' + M.Scale.mv(r.hi) + ' mV. ';
      if (!r.enough) mark('sweepText', range + 'Not enough movement to judge. Run it again and go all the way to the stop.', 'warn');
      else if (r.spikes) mark('sweepText', range + r.spikes + ' reading' + (r.spikes === 1 ? '' : 's') + ' jumped away and came back. That is what a worn track or a poor connection looks like. Repeat it; if the jumps come back, suspect the sensor or its plug.', 'bad');
      else if (!r.wideOpen) mark('sweepText', range + 'Smooth, but the top is low for a fully open throttle. Check the cable lets the butterflies open all the way.', 'warn');
      else mark('sweepText', range + 'Smooth all the way: no jumps in ' + r.samples + ' readings.', 'ok');
    } else mark('sweepText', '', '');
  }

  // ------------------------------------------------------------ settings
  function drawSettings() {
    const box = $('bikes'); box.textContent = '';
    for (const k in M.BIKES) {
      const l = el('label', undefined, 'pick'), r = el('input'); r.type = 'radio'; r.name = 'bike'; r.checked = k === bike; r.disabled = !!link.running;
      r.onchange = () => { bike = k; store.set('bike', k); if (M.BIKES[k].grids.indexOf(gridName) < 0) setGrid(M.BIKES[k].grids[0]); log('ECU set to ' + M.BIKES[k].label); drawSettings(); drawTests(); if (link.polling) connected(); warn(); };
      l.append(r, ' ' + M.BIKES[k].label, el('div', M.BIKES[k].detail, 'hint')); box.appendChild(l);
    }
    const s = $('grid'); s.textContent = '';
    M.BIKES[bike].grids.forEach((g) => { const o = el('option', g); o.selected = g === gridName; s.appendChild(o); });
  }
  function setGrid(g) { gridName = g; store.set('grid', g); for (const k in cells) cells[k].fill(0); }
  $('grid').onchange = () => { setGrid($('grid').value); };
  if (M.BIKES[bike].grids.indexOf(gridName) < 0) gridName = M.BIKES[bike].grids[0];

  // ------------------------------------------------------------ a few times a second
  $('logSave').onclick = () => save('16m_box_log.txt', lines.join('\n') + '\n', 'text/plain');
  function refresh() {
    const fresh = live && Date.now() - last < 1500, on = link.polling && !link.running, turning = !!(fresh && live.fg & 2);
    $('tab-record').textContent = recording ? 'Rec ●' : 'Record';
    const nf = faults ? faults.current.length + faults.stored.length : 0; $('tab-faults').textContent = nf ? 'Faults (' + nf + ')' : 'Faults';
    if (tab === 'live') drawLive();
    if (tab === 'record') {
      $('rec').textContent = recording ? 'Stop' : 'Record'; $('rec').classList.toggle('rec', !!recording); $('rec').disabled = !recording && !fresh;
      $('recTime').textContent = recording ? time(recording.t) : 'Not recording';
      $('recInfo').textContent = (recording ? recording.rows + ' rows, ' : '') + (fresh ? hz.toFixed(1) + ' samples a second' : 'no readings from the ECU');
      drawHeat();
    }
    if (tab === 'faults') { $('fRead').disabled = !on; $('fClear').disabled = !on || turning || wrong || !(faults && faults.stored.length); }
    if (tab === 'tests') {
      $('turning').textContent = turning ? 'Engine is turning. Stop it to enable the tests.' : ''; buttons.forEach((x) => { x.b.disabled = !x.allowed || !on || turning || wrong; });
      const x = link.extra; $('screwCard').hidden = !x.screw; $('coilCard').hidden = !x.coils;
      if (x.screw) { $('screwPos').textContent = sign(x.screw.position - 128); $('screwText').textContent = M.screwText(x.screw, live ? live.rpm : 0); }
      if (x.coils) $('coilText').textContent = [0, 1].map((i) => 'Coil ' + (i + 1) + ': ' + x.coils.dwellMs[i].toFixed(2) + ' ms dwell, ' + x.coils.chargeMs[i].toFixed(2) + ' ms to charge').join('\n') + '\nFixed dwell at this battery voltage: ' + x.coils.fixedMs.toFixed(2) + ' ms' + (x.coils.adaptive ? '' : ', and the program is not adjusting it');
    }
    if (tab === 'log' && link.status) {
      const s = link.status, t = link.stats, dl = $('info'); dl.textContent = '';
      [['ECU part number', part || '-'], ['Wake-up code', s.flags & 1 ? s.wake.map(M.hex2).join(' ') : 'not seen'], ['Line echo', s.flags & 4 ? 'yes' : 'no'], ['ECU found', s.found + ' time' + (s.found === 1 ? '' : 's')], ['Box firmware', s.version], ['Box running for', time(s.uptime)],
        ['Timing', t ? 'mean ' + t.mean + ' us, longest ' + t.longest + ', ' + t.timeouts + ' timeouts' : '-'], ['Samples missed here', String(link.missed)]].forEach((p) => { dl.append(el('dt', p[0]), el('dd', p[1])); });
    }
    drawGraph(); drawThrottle();
  }
  setInterval(refresh, 300);

  const kept = store.get('chip', null);
  if (kept) { try { useChip(Uint8Array.from(atob(kept.data), (c) => c.charCodeAt(0)), kept.name, true); } catch (e) { /* damaged: carry on without */ } }
  drawFaults(); drawTests(); drawWideband(); drawSettings(); drawLogs(); show('live'); open();
})();
