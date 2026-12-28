// node test/bench.test.js : the checks and the serial link against a box that is not there.
import assert from "node:assert/strict";
import { Bench, CHECKS, FIRST, PASS, FAIL, SKIP, NOT_RUN, LinkError, fields, complete, verdict, report, fileName } from "../bench.js";
import { Link, heard } from "../serial.js";
import { PretendBox } from "./pretend-box.js";

let ran = 0;
const test = async (name, body) => {
  if (process.env.SAY) console.log("... " + name);
  try {
    await body();
    ran++;
  } catch (e) {
    console.log("FAIL " + name + "\n" + (e.stack || e));
    process.exitCode = 1;
  }
};
// a clock that jumps instead of waiting, so the five-second ADC check takes no time
const quick = () => {
  let t = 0;
  return { now: () => t, sleep: async (s) => { t += s; } };
};
// answers every question the same way, and can act on the box while a step waits
const person = (answer, during = () => {}) => ({
  asked: [],
  async watch(title, text, look, { yesNo = false } = {}) {
    this.asked.push(title);
    for (let n = 0; n < 40; n++) {
      const [done] = await look();
      await during(title, n);
      if (done) return true;
      if (yesNo && n >= 2) return answer;
      if (!yesNo && answer === null && n >= 2) return null;
    }
    throw new Error(title + " never finished");
  },
});
const run = async (box, { operator = person(true), expected = "0.9", only = null, guided = true } = {}) => {
  const log = [];
  const link = await new Link(box.port, { log: (l) => log.push(l) }).open();
  try {
    const bench = new Bench(link, operator, expected, quick());
    const results = await bench.run({ only, guided });
    return { results, by: Object.fromEntries(results.map((r) => [r.title, r])), log, bench };
  } finally {
    await link.close();
  }
};
const failed = (results) => results.filter((r) => r.outcome === FAIL).map((r) => r.title);

await test("fields", () => {
  assert.deepEqual(fields("version=0.9 flash=4194304 name=My 916 box"), { "": "version=0.9 flash=4194304 name=My 916 box", version: "0.9", flash: "4194304", name: "My 916 box" });
  assert.deepEqual(fields("on"), { "": "on" });
  assert.equal(fields("refused an ECU is answering")[""], "refused an ECU is answering");
});

await test("a good board passes everything that runs by itself", async () => {
  const box = new PretendBox();
  const { results, log } = await run(box, { guided: false });
  assert.deepEqual(results.map((r) => r.title), ["Box answers", "Wideband ADC", "K driver, echo", "K driver, levels", "Wifi and Bluetooth"]);
  assert.deepEqual(failed(results), []);
  assert.equal(box.heard[0], "@info");
  assert.equal(box.heard[1], "@bench on");
  assert.equal(box.heard.at(-1), "@bench off");
  assert.equal(box.benching, false);
  assert.equal(box.held, "high", "the lines are let go");
  assert.deepEqual(box.signals[0], { dataTerminalReady: false, requestToSend: false }, "the reset lines are left alone");
  assert.ok(log.some((l) => l.startsWith("< [   93s] waiting for the ECU")), "the box's own chatter is logged, and ignored");
});

await test("each fault is caught, and only that one", async () => {
  for (const [over, title] of [
    [{ adcFitted: false }, "Wideband ADC"],
    [{ echo: "done=1 a=12/12/0 b=191/192/1" }, "K driver, echo"],
    [{ echo: "done=1 a=0/0/0 b=0/0/0" }, "K driver, echo"],
    [{ echo: "done=0 a=0/0/0 b=0/0/0" }, "K driver, echo"],
    [{ hearsLow: 1 }, "K driver, levels"],
    [{ hearsHigh: 0 }, "K driver, levels"],
    [{ radio: "wifi=1 seen=0 best=-127 bluetooth=1" }, "Wifi and Bluetooth"],
    [{ radio: "wifi=1 seen=3 best=-60 bluetooth=0" }, "Wifi and Bluetooth"],
    [{ radio: "wifi=0 seen=-1 best=-127 bluetooth=1" }, "Wifi and Bluetooth"],
    [{ flash: 2097152 }, "Box answers"],
    [{ version: "0.5" }, "Box answers"],
  ]) {
    const { results } = await run(new PretendBox(over), { guided: false });
    assert.deepEqual(failed(results), [title], JSON.stringify(over));
  }
});

await test("a rev D board: its own checks run, each fault is caught, and a rev B is not asked", async () => {
  const titles = ["Rev D: spare inputs and supply", "Rev D: motion chip", "Rev D: GPS receiver", "Rev D: CAN", "Rev D: ride log in flash", "Rev D: card"];
  const d = { version: "0.11", board: "D", flash: 16777216 };
  const on = { guided: false, expected: "0.11" };
  let { results, by } = await run(new PretendBox(d), on);
  assert.deepEqual(results.filter((r) => r.title.startsWith("Rev D")).map((r) => r.title), titles);
  assert.deepEqual(results.filter((r) => r.outcome !== PASS).map((r) => [r.title, r.outcome]), [["Rev D: card", SKIP]], "no card in: nothing to test, nothing wrong");
  assert.match(by["Box answers"].detail, /16 MB flash, a rev D board/);
  assert.match(by["Rev D: ride log in flash"].detail, /120 rows written and read back/);
  ({ by } = await run(new PretendBox({ ...d, logCard: "where=1 rows=120 back=120" }), on));
  assert.equal(by["Rev D: card"].outcome, PASS);
  for (const [over, title] of [
    [{ spare: "found=0 ain1=0 ain2=0 therm=0 ohm=0 rail5=0 supply=13870 button=0" }, titles[0]],
    [{ spare: "found=1 ain1=12 ain2=-3 therm=3298 ohm=0 rail5=4300 supply=13870 button=0" }, titles[0]],
    [{ imu: "found=0 ax=0 ay=0 az=0 gx=0 gy=0 gz=0" }, titles[1]],
    [{ imu: "found=1 ax=12 ay=-40 az=1900 gx=0 gy=1 gz=-2" }, titles[1]],
    [{ gps: "heard=0 good=0 bad=0 fixes=0 valid=0 age=-1 lat=0 lon=0 kmh100=0 sats=0 hdop10=0 alt=0 utc=0" }, titles[2]],
    [{ gps: "heard=1 good=42 bad=30 fixes=7 valid=0 age=300 lat=0 lon=0 kmh100=0 sats=0 hdop10=0 alt=0 utc=0" }, titles[2]],
    [{ can: "on=0 kbps=500 frames=0 last=0" }, titles[3]],
    [{ logFlash: "where=2 rows=120 back=119" }, titles[4]],
    [{ logFlash: "where=0 rows=120 back=-1" }, titles[4]],
    [{ logCard: "where=1 rows=120 back=64" }, titles[5]],
    [{ flashMb: 4 }, "Box answers"],
  ]) {
    ({ results } = await run(new PretendBox({ ...d, ...over }), on));
    assert.deepEqual(failed(results), [title], JSON.stringify(over));
  }
  // on USB alone there is no 5 V rail to judge, and that is said, not failed
  ({ by } = await run(new PretendBox({ ...d, spare: "found=1 ain1=0 ain2=0 therm=3298 ohm=0 rail5=20 supply=0 button=0" }), { only: ["spare"], expected: "0.11" }));
  assert.equal(by[titles[0]].outcome, PASS);
  assert.match(by[titles[0]].detail, /need 12 V/);
  // a rev D whose second ADC is dead takes itself for a rev B: said plainly
  ({ by } = await run(new PretendBox({ ...d, board: "B", flashMb: 16 }), on));
  assert.equal(by["Box answers"].outcome, FAIL);
  assert.match(by["Box answers"].detail, /second ADC/);

  // a rev B, on old firmware and new: none of it asked, none of it in the results or the report
  for (const over of [{}, { version: "0.11", board: "B" }]) {
    const box = new PretendBox(over);
    ({ results } = await run(box, { guided: false, expected: box.version }));
    assert.deepEqual(failed(results), []);
    assert.ok(!results.some((r) => r.title.startsWith("Rev D")) && !box.heard.some((c) => /^@(spare|imu|gps|can|log)/.test(c)), JSON.stringify(over));
    assert.ok(!complete(results).some((r) => r.title.startsWith("Rev D")), "not listed as not run either");
  }
  // the button on the accessory plug, with a person
  const pressed = new PretendBox(d);
  ({ by } = await run(pressed, { only: ["plugbutton"], expected: "0.11", operator: person(true, () => { pressed.plugPresses++; }) }));
  assert.equal(by["Rev D: button input"].outcome, PASS);
});

await test("rev C's 16 MB module is not a fault", async () => {
  const { by } = await run(new PretendBox({ flash: 16777216 }), { guided: false });
  assert.equal(by["Box answers"].outcome, PASS);
  assert.match(by["Box answers"].detail, /16 MB/);
});

await test("the ADC check: counts, old firmware, and the empty looks of 0.6 to 0.8", async () => {
  let { by } = await run(new PretendBox(), { only: ["adc"] });
  assert.match(by["Wideband ADC"].detail, /^\d+ readings, 0 retried, 0 lost; since it started \d+, 1, 0$/);
  ({ by } = await run(new PretendBox({ version: "0.5" }), { only: ["adc"], expected: "0.5" }));
  assert.equal(by["Wideband ADC"].outcome, PASS);
  assert.match(by["Wideband ADC"].detail, /^there on \d+ looks of \d+$/);
  ({ by } = await run(new PretendBox({ version: "0.6", adcDrops: 10 }), { only: ["adc"], expected: "0.6" }));
  assert.equal(by["Wideband ADC"].outcome, FAIL);
  assert.match(by["Wideband ADC"].detail, /0 lost.*came up empty, which is a fault in firmware 0\.6, not the chip/);
  ({ by } = await run(new PretendBox({ adcDrops: 10 }), { only: ["adc"] }));
  assert.equal(by["Wideband ADC"].outcome, FAIL, "on 0.9 an empty look is the board's fault");
  assert.doesNotMatch(by["Wideband ADC"].detail, /firmware/);
});

await test("nothing is run on a box that does not answer, or has an ECU on it", async () => {
  const silent = new PretendBox();
  silent.command = () => {};
  let { results } = await run(silent);
  assert.deepEqual(results.map((r) => [r.title, r.outcome]), [["Box answers", FAIL]]);
  assert.match(results[0].detail, /did not answer @info/);
  ({ results } = await run(new PretendBox({ ecu: true })));
  assert.deepEqual(results.map((r) => r.title), ["Box answers", "Bench mode"]);
  assert.match(results[1].detail, /Take the bike off/);
});

await test("bench mode that ended by itself is put back on, and the check done again", async () => {
  const box = new PretendBox({ benchEndsAfter: 4 });
  const { results, log } = await run(box, { guided: false });
  assert.deepEqual(failed(results), []);
  assert.equal(box.heard.filter((c) => c === "@bench on").length, 2);
  assert.ok(log.includes("Bench mode had ended. On again, and the check again."));
});

await test("with a person: yes passes, no fails with where to look, skip skips", async () => {
  const meter = ["Supplies", "K and L resting high", "K and L pulled low", "LED", "AiM output", "Wifi seen by a phone"];
  const acts = (box) => (title) => {
    if (title === "BOOT button") box.presses = 1;
    const wb = /^Wideband (\d), WB\d(-?)$/.exec(title);
    box.wb = wb ? (wb[1] === "1" ? [wb[2] ? -3290 : 3310, 0] : [0, wb[2] ? -3305 : 3295]) : [0, 0];
  };
  let box = new PretendBox();
  let { results, by } = await run(box, { operator: person(true, acts(box)) });
  assert.deepEqual(results.map((r) => r.title), CHECKS.filter((c) => !c.revD).map((c) => c.title));
  assert.deepEqual(failed(results), []);
  assert.equal(verdict(complete(results)), "all passed");
  assert.equal(by["Wideband 1 return"].detail, "read -3.29 V");
  assert.equal(by["BOOT button"].detail, "press seen");
  assert.ok(box.led.includes("on") || box.led.includes("off"));
  assert.ok(box.heard.includes("@low") && box.held === "high", "the lines are let go after being held low");

  box = new PretendBox();
  ({ results, by } = await run(box, { operator: person(false, acts(box)) }));
  assert.deepEqual(failed(results), meter);
  assert.match(by["K and L pulled low"].detail, /U1 for K \(TP1\), U5 for L \(TP2\)/);

  box = new PretendBox();
  ({ results, by } = await run(box, { operator: person(null) }));
  assert.deepEqual(results.filter((r) => r.outcome === SKIP).map((r) => r.title), CHECKS.filter((c) => c.person && !c.revD).map((c) => c.title));
  assert.equal(by["Wideband 2 signal"].detail, "last read 0.00 V");
  assert.equal(verdict(complete(results)), "nothing failed, 11 not done");
});

await test("only the chosen checks, and the first always", async () => {
  const { results } = await run(new PretendBox(), { only: ["echo", "led"] });
  assert.deepEqual(results.map((r) => r.title), ["Box answers", "K driver, echo", "LED"]);
  const { results: none } = await run(new PretendBox(), { only: [] });
  assert.deepEqual(none.map((r) => r.title), ["Box answers"]);
});

await test("the link: an answer split across reads, a box that says no, an adapter pulled out", async () => {
  const box = new PretendBox({ chunk: 1 });
  let link = await new Link(box.port).open();
  assert.equal((await link.ask("@info")).mac, "7CD544B35CF8");
  await assert.rejects(link.ask("@echo"), (e) => e instanceof LinkError && e.message === "The box said: bench is off");
  await assert.rejects(link.ask("@nonsense", { seconds: 0.2, tries: 1 }), /The box said: bench is off|did not answer/);
  box.out.error(new Error("The device has been lost."));
  await assert.rejects(link.ask("@info", { seconds: 0.5 }), (e) => e instanceof LinkError && /adapter/.test(e.message));
  await link.close();
  // and the port can be opened again afterwards
  box.isOpen = false;
  link = await new Link(box.port).open();
  assert.equal((await link.ask("@info")).version, "0.9");
  await link.close();
  assert.equal(box.isOpen, false);
});

await test("what the chip says as it starts", () => {
  assert.equal(heard("rst:0x1 (POWERON_RESET),boot:0x3 (DOWNLOAD_BOOT(UART0/UART1/SDIO_REI_REO_V2))"), "download");
  assert.equal(heard("waiting for download"), "download");
  assert.equal(heard("rst:0x1 (POWERON_RESET),boot:0x13 (SPI_FAST_FLASH_BOOT)"), "restarted");
  assert.equal(heard("rst:0x10 (RTCWDT_RTC_RESET),boot:0x13 (SPI_FAST_FLASH_BOOT)"), "", "a blank chip restarting itself is not the button");
  assert.equal(heard("16M daughter box, firmware 0.9, link protocol 1"), "running");
  assert.equal(heard("[   93s] waiting for the ECU, ECU found 0 time(s)"), "");
});

await test("the report", () => {
  const results = [{ title: "Box answers", outcome: PASS, detail: "version 0.9", at: "2026-12-24 19:00" },
    { title: "LED", outcome: FAIL, detail: "D3 or R2", at: "2026-12-24 19:01" }];
  assert.equal(verdict(complete(results)), "1 failed, 14 not done");
  const text = report(results, { mac: "7CD544B35CF8", version: "0.9" }, "0.9");
  assert.match(text, /^16M Box bench test\n/);
  assert.match(text, /MAC 7CD544B35CF8, firmware 0\.9, web tool carrying 0\.9/);
  assert.match(text, /\nLED +FAIL +2026-12-24 19:01 +D3 or R2\n/);
  assert.match(text, /\nWideband ADC +not run\n/);
  assert.match(text, /Result: 1 failed, 14 not done\n$/);
  assert.equal(fileName({ mac: "7CD544B35CF8" }, new Date(2026, 11, 24, 19, 5)), "16m_box_7CD544B35CF8_20261224_1905.txt");
  assert.equal(complete(results).filter((r) => r.outcome === NOT_RUN).length, 14);
});

console.log(process.exitCode ? "Something failed." : `${ran} tests passed.`);
