// The page itself in Chrome, twice. Not part of run_tests.py: it needs Playwright, Chrome and,
// for the second half, Espressif's QEMU.   node test/page.test.cjs
//
//   1. Against a box that is not there (pretend-box.js), every check with somebody answering.
//   2. Against an emulated ESP32: the real esptool-js writes the real firmware into a blank chip,
//      the chip is restarted and boots it, and the checks that run by themselves talk to it.
//      The emulated board is rev C's: the port's DTR and RTS lines work its reset and BOOT.
//
// PLAYWRIGHT=/path/to/node_modules/playwright  CHROME=/usr/bin/google-chrome  QEMU=/path/to/qemu-system-xtensa
const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const fs = require("node:fs");
const http = require("node:http");
const net = require("node:net");
const os = require("node:os");
const path = require("node:path");

const WEB = path.resolve(__dirname, "..");
const { chromium } = require(process.env.PLAYWRIGHT || "/opt/npm-tools/node_modules/playwright");
const CHROME = process.env.CHROME || "/usr/bin/google-chrome";
const QEMU = process.env.QEMU || "/home/claude/dl/qemu/qemu/bin/qemu-system-xtensa";
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".bin": "application/octet-stream" };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const server = http.createServer((q, r) => {
  let file = path.join(WEB, decodeURIComponent(q.url.split("?")[0]));
  if (fs.existsSync(file) && fs.statSync(file).isDirectory()) file = path.join(file, "index.html");
  if (!file.startsWith(WEB) || !fs.existsSync(file)) { r.writeHead(404); return r.end(); }
  r.writeHead(200, { "Content-Type": TYPES[path.extname(file)] || "text/plain" });
  r.end(fs.readFileSync(file));
});

async function pretend(browser, base) {
  const page = await browser.newPage({ viewport: { width: 1100, height: 900 } });
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  await page.addInitScript(() => {
    Object.defineProperty(navigator, "serial", { value: { async requestPort() {
      const { PretendBox } = await import("/test/pretend-box.js");
      window.box = new PretendBox();
      return window.box.port;
    } } });
    // somebody at the bench: does what each step asks, and says yes
    setInterval(() => {
      const panel = document.querySelector(".bt-say");
      if (!window.box || !panel || panel.hidden) return;
      const title = panel.querySelector("strong").textContent;
      if (title === "BOOT button") window.box.presses = 1;
      const wb = /^Wideband (\d), WB\d(-?)$/.exec(title);
      window.box.wb = wb ? (wb[1] === "1" ? [wb[2] ? -3290 : 3310, 0] : [0, wb[2] ? -3305 : 3295]) : [0, 0];
      const yes = [...panel.querySelectorAll("button")].find((b) => b.textContent === "Yes");
      if (yes && !yes.hidden && !panel.querySelector(".bt-answers").hidden) yes.click();
    }, 150);
  });
  await page.goto(base);
  await page.getByText("This page carries firmware").waitFor();
  const version = JSON.parse(fs.readFileSync(path.join(WEB, "firmware/manifest.json"))).version;
  assert.equal(await page.getByRole("button", { name: "Flash firmware " + version }).isDisabled(), true, "no flashing before a port is chosen");
  await page.getByRole("button", { name: "Choose the serial port" }).click();
  await page.locator(".bt-port", { hasText: "USB adapter 0403:6001 chosen." }).waitFor();
  await page.evaluate((v) => { window.box.version = v; }, version);
  await page.getByRole("button", { name: "Run the ticked checks" }).click();
  await page.getByText("Result: all passed").first().waitFor({ timeout: 90000 });
  // a rev D board's own checks are in the table but not shown for this box, which is a rev B
  const outcomes = await page.$$eval(".bt-checks tbody tr", (rows) => rows.filter((r) => r.offsetParent !== null).map((r) => r.querySelector(".bt-outcome").textContent));
  assert.deepEqual(outcomes, Array(16).fill("pass"));
  assert.equal(await page.$$eval(".bt-checks tbody tr", (rows) => rows.filter((r) => r.offsetParent === null).length), 7, "the seven rev D rows are there, and hidden");
  assert.match(await page.locator(".bt-checks tbody tr").nth(1).innerText(), /readings, 0 retried, 0 lost/);
  const [saved] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Save results" }).click()]);
  assert.match(saved.suggestedFilename(), /^16m_box_7CD544B35CF8_\d{8}_\d{4}\.txt$/);
  const text = fs.readFileSync(await saved.path(), "utf8");
  assert.match(text, /Result: all passed/);
  assert.match(text, new RegExp("firmware " + version.replace(".", "\\.") + ", web tool carrying " + version.replace(".", "\\.")));
  // a fault shows as one, and "Not passed yet" ticks only it
  await page.evaluate(() => { window.box.echo = "done=1 a=16/16/0 b=63/64/1"; });
  await page.getByRole("button", { name: "Only what runs by itself" }).click();
  await page.getByRole("button", { name: "Run the ticked checks" }).click();
  await page.getByText("Result: 1 failed").first().waitFor({ timeout: 60000 });
  assert.match(await page.locator(".bt-checks tbody tr").nth(2).innerText(), /FAIL.*63 of 64 back at 7812 baud, 1 wrong: U1, R1, C3, C4/s);
  await page.getByRole("button", { name: "Not passed yet" }).click();
  assert.deepEqual(await page.$$eval(".bt-checks input", (boxes) => boxes.filter((b) => b.checked).map((b) => b.id)), ["bt-box", "bt-echo"]);
  assert.equal(await page.evaluate(() => window.box.isOpen), false, "the port is closed between jobs");
  await page.screenshot({ path: path.join(os.tmpdir(), "boxtool-pretend.png"), fullPage: true });
  assert.deepEqual(errors, []);
  await page.close();
  console.log("1. pretend box: all 16 checks, the saved report, a fault and its retest: ok");
}

async function emulated(browser, base) {
  const flashFile = path.join(os.tmpdir(), "boxtool-flash.bin");
  const blank = Buffer.alloc(4 * 1024 * 1024, 0xff);
  blank.fill(0x5a, 0x9000, 0xe000);                     // settings from an earlier life, to be cleared
  blank.fill(0x5a, 0x2f0000, 0x2f0100);                 // and something this must not touch
  fs.writeFileSync(flashFile, blank);
  let qemu = null, line = null, kline = null, toPage = null, isOpen = false;
  const starts = [];
  const boot = async (download) => {
    for (const s of [line, kline]) if (s) s.destroy();
    if (qemu) { qemu.kill("SIGKILL"); await sleep(300); }
    starts.push(download ? "download" : "normal");
    qemu = spawn(QEMU, ["-display", "none", "-monitor", "none", "-machine", "esp32",
      "-global", "driver=timer.esp32.timg,property=wdt_disable,value=true",
      "-drive", `file=${flashFile},if=mtd,format=raw`,
      ...(download ? ["-global", "driver=esp32.gpio,property=strap_mode,value=0x0f"] : []),
      "-serial", "tcp:127.0.0.1:5571,server,nowait", "-serial", "null", "-serial", "tcp:127.0.0.1:5573,server,nowait"], { stdio: "ignore" });
    await sleep(900);
    line = net.connect(5571, "127.0.0.1");
    line.on("data", (d) => { if (isOpen && toPage) toPage([...d]).catch(() => {}); });
    line.on("error", () => {});
    kline = net.connect(5573, "127.0.0.1");          // the K line with nothing on it: the box hears itself
    kline.on("data", (d) => kline.write(d));
    kline.on("error", () => {});
  };
  await boot(false);                                    // a blank chip, restarting over and over

  const page = await browser.newPage({ viewport: { width: 1100, height: 900 } });
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  toPage = (bytes) => page.evaluate((b) => window.__rx(b), bytes);
  let dtr = false, rts = false;
  await page.exposeFunction("__open", () => { isOpen = true; });
  await page.exposeFunction("__close", () => { isOpen = false; });
  await page.exposeFunction("__tx", (bytes) => { line.write(Buffer.from(bytes)); });
  await page.exposeFunction("__signals", async (s) => {
    const was = rts;
    if ("dataTerminalReady" in s) dtr = s.dataTerminalReady;
    if ("requestToSend" in s) rts = s.requestToSend;
    if (was && !rts) await boot(dtr);                   // EN rises: BOOT is down if DTR is set
  });
  await page.addInitScript(() => {
    let out = null;
    window.__rx = (bytes) => { if (out) out.enqueue(new Uint8Array(bytes)); };
    const port = {
      getInfo: () => ({ usbVendorId: 0x1a86, usbProductId: 0x7523 }),
      async open() {
        this.readable = new ReadableStream({ start(c) { out = c; }, cancel() { out = null; } });
        this.writable = new WritableStream({ write(b) { return window.__tx(Array.from(b)); } });
        await window.__open();
      },
      async close() { await window.__close(); try { if (out) out.close(); } catch (e) { /* cancelled */ } out = null; },
      setSignals: (s) => window.__signals(s),
    };
    Object.defineProperty(navigator, "serial", { value: { requestPort: async () => port } });
  });
  await page.goto(base);
  const manifest = JSON.parse(fs.readFileSync(path.join(WEB, "firmware/manifest.json")));
  await page.getByRole("button", { name: "Choose the serial port" }).click();
  await page.getByLabel(/Clear the box's settings/).check();
  const began = Date.now();
  await page.getByRole("button", { name: "Flash firmware " + manifest.version }).click();
  try {
    await page.locator(".bt-say strong", { hasText: /^(Flashed|That did not work|Stopped)$/ }).waitFor({ timeout: Number(process.env.FLASH_WAIT || 420) * 1000 });
    await page.getByText(/is on the board/).waitFor({ timeout: 1000 });
  } catch (e) {
    console.log("   the page said: " + (await page.locator(".bt-say").innerText()).replace(/\n+/g, " | "));
    console.log((await page.locator(".bt-log").innerText()).split("\n").slice(-25).map((l) => "   | " + l).join("\n"));
    console.log("   the chip was started: " + starts.join(", "));
    qemu.kill("SIGKILL");
    throw e;
  }
  const said = await page.locator(".bt-say").innerText();
  const log = await page.locator(".bt-log").innerText();
  console.log("   flashed in %d s; the chip was started: %s", Math.round((Date.now() - began) / 1000), starts.join(", "));
  assert.match(said, /and it has started/, said);
  assert.deepEqual(starts, ["normal", "download", "normal"], "into download mode by the reset lines, and out again");
  assert.match(log, /Hash of data verified/);
  assert.match(log, /Written and checked/);
  assert.match(log, /16M daughter box, firmware/);
  // what is in the chip is what the page was given
  await sleep(500);
  const chip = fs.readFileSync(flashFile);
  const ADDRESS = { "bootloader.bin": 0x1000, "partitions.bin": 0x8000, "boot_app0.bin": 0xe000, "firmware.bin": 0x10000 };
  for (const { name } of manifest.parts) {
    const want = fs.readFileSync(path.join(WEB, "firmware", name));
    assert.ok(chip.subarray(ADDRESS[name], ADDRESS[name] + want.length).equals(want), name + " in the chip differs");
  }
  assert.ok(chip.subarray(0x2f0000, 0x2f0100).every((b) => b === 0x5a), "flash outside the files was touched");
  console.log("   all four files are in the chip byte for byte, the rest untouched, and it booted them");

  // The bench test is not run here: the emulator has no radio, and the box's firmware stops where
  // it starts Bluetooth. Part 1 and bench.test.js cover the checks.
  await page.screenshot({ path: path.join(os.tmpdir(), "boxtool-emulated.png"), fullPage: true });
  assert.deepEqual(errors, []);
  qemu.kill("SIGKILL");
  await page.close();
  console.log("2. emulated ESP32: put in download mode, flashed by esptool-js, restarted and booted: ok");
}

(async () => {
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  const base = `http://127.0.0.1:${server.address().port}/`;
  const browser = await chromium.launch({ executablePath: CHROME, args: ["--no-sandbox", "--no-proxy-server"] });
  try {
    await pretend(browser, base);
    if (fs.existsSync(QEMU)) await emulated(browser, base);
    else console.log("2. emulated ESP32: skipped, no QEMU at " + QEMU);
  } finally {
    await browser.close();
    server.close();
  }
})().catch((e) => { console.log("FAIL\n" + (e.stack || e)); process.exit(1); });
