// The bench test, step by step: the same checks as the Windows tool's checks.py, in the same
// order with the same words. What a step needs a person for goes through an operator, which the
// page provides. Nothing here touches the page or the serial port, so it runs under Node too.

export const PASS = "pass", FAIL = "FAIL", SKIP = "skipped", NOT_RUN = "not run";
const ADC_SECONDS = 5;
const PART_SECONDS = 3;     // how long a rev D part is given to answer: the motion chip is looked for every two seconds
const GPS_SECONDS = 10;     // the receiver says a handful of sentences a second once it has started
const KEEP_ALIVE = 20;      // seconds; the box leaves bench mode after two minutes without a command

export class LinkError extends Error {}
export class Cancelled extends Error {}

// revD: for a part only a rev D board has. Left out of the run, the table and the report on a rev B.
const check = (key, title, work, args = [], person = true, revD = false) => ({ key, title, work, args, person, revD });
export const FIRST = check("box", "Box answers", "alive", [], false);   // always run: the rest are pointless without it
export const CHECKS = [
  FIRST,
  check("adc", "Wideband ADC", "adc", [], false),
  check("echo", "K driver, echo", "echo", [], false),
  check("levels", "K driver, levels", "follows", [], false),
  check("radio", "Wifi and Bluetooth", "radio", [], false),
  check("spare", "Rev D: spare inputs and supply", "spare", [], false, true),
  check("motion", "Rev D: motion chip", "motion", [], false, true),
  check("gps", "Rev D: GPS receiver", "gps", [], false, true),
  check("can", "Rev D: CAN", "can", [], false, true),
  check("ridelog", "Rev D: ride log in flash", "rideLog", ["flash"], false, true),
  check("card", "Rev D: card", "rideLog", ["card"], false, true),
  check("supplies", "Supplies", "supplies"),
  check("high", "K and L resting high", "linesHigh"),
  check("low", "K and L pulled low", "linesLow"),
  check("led", "LED", "led"),
  check("button", "BOOT button", "button"),
  check("wb1", "Wideband 1 signal", "wideband", [1, "WB1", 1]),
  check("wb1-", "Wideband 1 return", "wideband", [1, "WB1-", -1]),
  check("wb2", "Wideband 2 signal", "wideband", [2, "WB2", 1]),
  check("wb2-", "Wideband 2 return", "wideband", [2, "WB2-", -1]),
  check("aim", "AiM output", "aim"),
  check("plugbutton", "Rev D: button input", "plugButton", [], true, true),
  check("phone", "Wifi seen by a phone", "radioSeen"),
];

/** "a=1 b=2 name=My 916" as an object. name comes last and may hold spaces; "" keeps the whole text. */
export function fields(text) {
  const out = { "": text.trim() };
  const m = /(?:^| )name=(.*)$/.exec(text);
  if (m) {
    out.name = m[1].trim();
    text = text.slice(0, m.index);
  }
  for (const pair of text.split(/\s+/)) {
    const eq = pair.indexOf("=");
    if (eq > 0) out[pair.slice(0, eq)] = pair.slice(eq + 1);
  }
  return out;
}

const volts = (mv) => (mv / 1000).toFixed(2) + " V";
const stamp = (d = new Date()) => {
  const p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
};
const result = (title, outcome, detail = "", at = stamp()) => ({ title, outcome, detail, at });

/**
 * link:      { ask(command, {seconds, tries}) -> Promise<fields>, log(line) }
 * operator:  { watch(title, text, look, {yesNo, every}) -> Promise<true | false | null> }
 *            Shows text and keeps calling look(), which resolves to [done, words to show], until it is
 *            done or the person answers. True, or with yesNo their yes or no. Null if skipped.
 * clock:     { now() seconds, sleep(seconds) }, so tests need not wait
 */
export class Bench {
  constructor(link, operator, expected = null, clock = null) {
    this.link = link;
    this.operator = operator;
    this.expected = expected;
    this.info = {};
    this.clock = clock || { now: () => performance.now() / 1000, sleep: (s) => new Promise((r) => setTimeout(r, s * 1000)) };
  }

  // ---- by itself

  async alive() {
    const i = this.info = await this.link.ask("@info", { tries: 4 });
    // From 0.11 the box says which board it is and what the chip itself gives as its size. Before, only
    // the size in the image's header, which is 4 MB on every board.
    const board = i.board || "B";
    const mb = "flashmb" in i ? Number(i.flashmb) : Math.floor(Number(i.flash) / 1048576);
    let said = `version ${i.version}, MAC ${i.mac}, ${mb} MB flash`;
    if ("board" in i) said += `, a rev ${board} board`;
    if ("board" in i && board !== "D" && mb === 16) {
      return [FAIL, said + ". 16 MB is a rev D's module, but the second ADC (U13) did not answer, so the box takes itself for a rev B"];
    }
    const fine = board === "D" ? [16] : "board" in i ? [4] : [4, 16];
    if (!fine.includes(mb)) return [FAIL, `${said} (should be ${board === "D" ? 16 : 4})`];
    if (this.expected && i.version !== this.expected) return [FAIL, `${said}, but this page carries ${this.expected}. Flash it first.`];
    return [PASS, said];
  }

  /** Many looks, not one: a chip that drops out now and then is as much a fault as one that is not there. */
  async adc() {
    let looks = 0, missing = 0, first = null, last = null;
    const end = this.clock.now() + ADC_SECONDS;
    while (this.clock.now() < end || looks < 5) {
      last = await this.link.ask("@adc");
      first = first || last;
      looks++;
      if (last.found !== "1") missing++;
      await this.clock.sleep(0.05);
    }
    if (missing === looks) return [FAIL, "no answer: U3, R15, R16"];
    if (!("good" in last)) return [missing ? FAIL : PASS, `there on ${looks - missing} looks of ${looks}`];   // firmware before 0.6 does not count
    const [good, retried, lost] = ["good", "retried", "lost"].map((k) => Number(last[k]) - Number(first[k]));
    let said = `${good} readings, ${retried} retried, ${lost} lost; since it started ${last.good}, ${last.retried}, ${last.lost}`;
    // Firmware 0.6 to 0.8 called about one look in ten empty on a chip that had lost nothing.
    if (missing && !lost && ["0.6", "0.7", "0.8"].includes(this.info.version)) {
      said += `. ${missing} looks of ${looks} came up empty, which is a fault in firmware ${this.info.version}, not the chip: flash 0.9 or later`;
    }
    // Dropping out is a failure. A retry that worked is not, unless there are a lot of them.
    return [missing || lost || good < 20 || retried > Math.floor(good / 20) ? FAIL : PASS, said];
  }

  async echo() {
    const e = await this.link.ask("@echo", { seconds: 9, tries: 1 });
    if (e.done !== "1") return [FAIL, "the box did not finish"];
    const words = [];
    let good = true;
    for (const [key, speed] of [["a", 1200], ["b", 7812]]) {
      const [back, sent, wrong] = e[key].split("/").map(Number);
      good = good && sent > 0 && back === sent && wrong === 0;
      words.push(`${back} of ${sent} back at ${speed} baud` + (wrong ? `, ${wrong} wrong` : ""));
    }
    return [good ? PASS : FAIL, words.join(", ") + (good ? "" : ": U1, R1, C3, C4")];
  }

  async follows() {
    let low, high;
    try {
      low = (await this.link.ask("@low")).hears;
      high = (await this.link.ask("@high")).hears;
    } finally {
      await this.link.ask("@high");
    }
    return low === "0" && high === "1" ? [PASS, "low and high both heard"] : [FAIL, `sent low, heard ${low}; sent high, heard ${high}`];
  }

  async radio() {
    const r = await this.link.ask("@radio", { seconds: 12, tries: 1 });
    if (r.wifi !== "1") return [FAIL, "the box's wifi is off. A short press of BOOT turns it on."];
    const seen = Number(r.seen);
    const said = `network "${r.name}" up, ` + (seen > 0 ? `${seen} others heard, best ${r.best} dBm` : "no other network heard");
    if (r.bluetooth !== "1") return [FAIL, said + "; Bluetooth is not advertising"];
    // Hearing nobody may only mean there is nobody: it is for the person to judge.
    return [seen > 0 ? PASS : FAIL, said + ", Bluetooth advertising"];
  }

  // ---- with a person

  async yes(title, text, bad) {
    // Not just asked: the box has to be spoken to meanwhile, or it leaves bench mode while the meter is being found.
    let due = this.clock.now() + KEEP_ALIVE;
    const nudge = async () => {
      if (this.clock.now() >= due) {
        await this.link.ask("@button");
        due = this.clock.now() + KEEP_ALIVE;
      }
      return [false, ""];
    };
    const answer = await this.operator.watch(title, text, nudge, { yesNo: true });
    return answer === null ? [SKIP, ""] : answer ? [PASS, ""] : [FAIL, bad];
  }

  supplies() {
    return this.yes("Supplies", "Meter on DC volts, black on the GND pad (TP7).\n\n" +
      "The 3V3 pad (TP5) should read 3.2 to 3.4 V.\nThe 12V pad (TP6) should read a few tenths less than your supply.\n\nBoth right?",
      "supply wrong: U2, D1, D2");
  }

  async linesHigh() {
    await this.link.ask("@high");
    return this.yes("K and L, resting", "Nothing on the K and L terminals. Black on GND (TP7).\n\n" +
      "The K pad (TP1) and the L pad (TP2) should both read close to the 12V pad, about 12 V.\n\nBoth right?",
      "a line is not pulled up: R1 and JP3 for K, R3 and JP4 for L");
  }

  async linesLow() {
    const hold = async () => {
      await this.link.ask("@low");
      return [false, "holding K and L low"];
    };
    // Asked again every couple of seconds, because the box lets go by itself after twenty.
    const answer = await this.operator.watch("K and L, pulled down", "The box is holding both lines low now. Black on GND (TP7).\n\n" +
      "The K pad (TP1) and the L pad (TP2) should both read under 1.5 V.\n\n" +
      "This is the only check of the L driver, U5: the box cannot hear L.", hold, { yesNo: true, every: 2 });
    await this.link.ask("@high");
    return answer === null ? [SKIP, ""] : answer ? [PASS, ""] : [FAIL, "a driver is not pulling down: U1 for K (TP1), U5 for L (TP2)"];
  }

  async led() {
    const blink = async () => {
      await this.link.ask("@led " + (Math.floor(this.clock.now() * 2) % 2 ? "on" : "off"));
      return [false, "blinking"];
    };
    const answer = await this.operator.watch("LED", "Is the LED (D3) blinking, about once a second?", blink, { yesNo: true, every: 0.1 });
    return answer === null ? [SKIP, ""] : answer ? [PASS, ""] : [FAIL, "D3 or R2"];
  }

  // ---- by itself, on a rev D

  async spare() {
    let s = await this.link.ask("@spare");
    for (const end = this.clock.now() + PART_SECONDS; s.found !== "1" && this.clock.now() < end;) {
      await this.clock.sleep(0.2);
      s = await this.link.ask("@spare");
    }
    if (s.found !== "1") return [FAIL, "the second ADC does not answer: U13"];
    const rail = Number(s.rail5), supply = Number(s.supply);
    const said = `inputs ${volts(Number(s.ain1))} and ${volts(Number(s.ain2))}, thermistor input ${s.ohm === "0" ? "open" : s.ohm + " ohm"}, ` +
      `sensor supply ${volts(rail)}, box supply ${volts(supply)}`;
    if (supply < 8000) return [PASS, said + ". On USB alone: the 5 V rail and the supply reading need 12 V on the board to be checked"];
    if (rail < 4750 || rail > 5250) return [FAIL, said + ". The sensor supply should be 5 V: U12, F3"];
    return [PASS, said];
  }

  async motion() {
    let m = await this.link.ask("@imu");
    for (const end = this.clock.now() + PART_SECONDS; m.found !== "1" && this.clock.now() < end;) {
      await this.clock.sleep(0.3);
      m = await this.link.ask("@imu");
    }
    if (m.found !== "1") return [FAIL, "no answer from the motion chip: U10"];
    const g = ["ax", "ay", "az"].map((k) => Number(m[k]) / 1000);
    const size = Math.hypot(...g);
    const said = `${g.map((v) => v.toFixed(2)).join(", ")} g, ${size.toFixed(2)} in all`;
    return size >= 0.85 && size <= 1.15 ? [PASS, said] : [FAIL, said + ". A board lying still should read 1 g"];
  }

  /** Sentences, not a fix: indoors there may never be one. */
  async gps() {
    let g = await this.link.ask("@gps");
    const end = this.clock.now() + GPS_SECONDS;
    while ((g.heard !== "1" || Number(g.good) < 3) && this.clock.now() < end) {
      await this.clock.sleep(0.5);
      g = await this.link.ask("@gps");
    }
    const good = Number(g.good), bad = Number(g.bad);
    if (good < 3) return [FAIL, `nothing heard from the receiver in ${GPS_SECONDS} seconds (${good} sentences, ${bad} damaged): U9, and its output to pin 39`];
    // hz10: from 0.12. Reported, not judged: it takes the box ten seconds or so to raise it
    const rate = Number(g.hz10 || 0) ? `; ${(Number(g.hz10) / 10).toFixed(1)} reports a second` : "";
    const said = `${good} sentences, ${bad} damaged; ${g.valid === "1" ? `a fix, ${g.sats} satellites` : "no fix, which is usual indoors"}${rate}`;
    return bad * 10 > good ? [FAIL, said + ". Too many damaged"] : [PASS, said];
  }

  async can() {
    const c = await this.link.ask("@can");
    if (c.on !== "1") return [FAIL, "the CAN controller did not start"];
    return [PASS, `listening at ${c.kbps} kbit/s, ${c.frames} frames heard. The box does not transmit`];
  }

  /** A made-up ride of 120 rows written and read back, in the box's flash or on a card. */
  async rideLog(where) {
    const t = await this.link.ask("@log test " + where, { seconds: 25, tries: 1 });
    if (t.where === "0") return where === "card" ? [SKIP, "no card in the slot"] : [FAIL, "no room in the flash for rides: is the module the 16 MB one?"];
    if (t.back !== t.rows) return [FAIL, `wrote ${t.rows} rows, read ${t.back} back`];
    return [PASS, `${t.rows} rows written and read back`];
  }

  async plugButton() {
    const start = Number((await this.link.ask("@spare")).presses);
    const look = async () => {
      const b = await this.link.ask("@spare");
      return [Number(b.presses) !== start, b.button === "1" ? "down" : "up"];
    };
    const answer = await this.operator.watch("Button input", "Join pin 14 of the accessory plug (the button) to pin 5 (ground) for a moment.", look);
    return answer === null ? [SKIP, ""] : [PASS, "press seen"];
  }

  async button() {
    const start = Number((await this.link.ask("@button")).presses);
    const look = async () => {
      const b = await this.link.ask("@button");
      return [Number(b.presses) !== start, b.down === "1" ? "down" : "up"];
    };
    const answer = await this.operator.watch("BOOT button", "Press BOOT once.", look);
    return answer === null ? [SKIP, ""] : [PASS, "press seen"];
  }

  async wideband(channel, terminal, sign) {
    const want = 3300 * sign;
    const seen = [];
    const look = async () => {
      const mv = Number((await this.link.ask("@adc"))["mv" + channel]);
      seen.push(mv);
      return [Math.abs(mv - want) < 200, "reads " + volts(mv)];
    };
    const answer = await this.operator.watch(`Wideband ${channel}, ${terminal}`,
      `Jumper from 3.3 V (the 3V3 pad, or pin 6 of the programming header on rev B) to the ${terminal} terminal, and nothing else ` +
      `on the wideband terminals.\n\nWaiting for about ${sign > 0 ? "+" : "-"}3.3 V. The step finishes by itself.`, look);
    const last = seen.length ? volts(seen[seen.length - 1]) : "";
    return answer === null ? [SKIP, last && "last read " + last] : [PASS, "read " + last];
  }

  aim() {
    return this.yes("AiM output", "Take the jumper off first.\n\nBlack on GND (TP7). Red on the AiM terminal. " +
      "It is next to the 12 V one, so check it is not that.\n\n" +
      "It should rest at a negative voltage, about -5 to -6 V.\n\nRight?", "no RS-232 level: U4 and C14 to C18");
  }

  radioSeen() {
    return this.yes("Seen by a phone", "Look at the wifi list on your phone, standing a few feet away.\n\n" +
      `Is "${this.info.name || "16M Box"}" there?`, "not seen by the phone");
  }

  /** Null, or why not. */
  async benchOn() {
    let mode;
    try {
      mode = (await this.link.ask("@bench on", { seconds: 11, tries: 1 }))[""];
    } catch (e) {
      if (!(e instanceof LinkError)) throw e;
      mode = e.message;
    }
    if (mode === "on") return null;
    return mode.includes("ECU") ? "an ECU is answering. Take the bike off the K and L terminals." : mode;
  }

  /**
   * The checks whose keys are in only, or all of them, in order. A failure does not stop the rest,
   * unless the box is not answering at all.
   */
  async run({ only = null, guided = true, started = () => {}, finished = () => {} } = {}) {
    const results = [];
    const done = (r) => {
      results.push(r);
      this.link.log(`${r.title}: ${r.outcome} ${r.detail}`);
      finished(r);
    };
    const step = async (c) => {
      started(c.title);
      this.link.log("Check: " + c.title);
      let outcome, detail;
      try {
        try {
          [outcome, detail] = await this[c.work](...c.args);
        } catch (e) {
          // it has left bench mode, or restarted: once more
          if (!(e instanceof LinkError) || !e.message.includes("bench is off") || (await this.benchOn()) !== null) throw e;
          this.link.log("Bench mode had ended. On again, and the check again.");
          [outcome, detail] = await this[c.work](...c.args);
        }
      } catch (e) {
        if (!(e instanceof LinkError)) throw e;
        [outcome, detail] = [FAIL, e.message];
      }
      done(result(c.title, outcome, detail));
    };

    await step(FIRST);
    const revD = this.info.board === "D";
    const chosen = CHECKS.filter((c) => c !== FIRST && (only === null || only.includes(c.key)) && (guided || !c.person) && (revD || !c.revD));
    if (!this.info.version || !chosen.length) return results;
    const why = await this.benchOn();
    if (why) {
      done(result("Bench mode", FAIL, why));
      return results;
    }
    try {
      for (const c of chosen) await step(c);
    } finally {
      try {
        await this.link.ask("@bench off", { seconds: 8 });
      } catch (e) {
        if (e instanceof Cancelled) throw e;        // it ends by itself in two minutes
      }
    }
    return results;
  }
}

// ---- one board's results as a text file worth keeping

/**
 * The results in the usual order, with what was not run put in as that. A rev D board's own
 * checks are only there if they were run: on a rev B they are not missing, there is nothing to check.
 */
export function complete(results) {
  const byTitle = new Map(results.map((r) => [r.title, r]));
  const usual = CHECKS.map((c) => {
    const r = byTitle.get(c.title);
    byTitle.delete(c.title);
    return r || (c.revD ? null : result(c.title, NOT_RUN, "", ""));
  }).filter(Boolean);
  return usual.concat([...byTitle.values()]);
}

export function verdict(results) {
  const failed = results.filter((r) => r.outcome === FAIL).length;
  const skipped = results.filter((r) => r.outcome === SKIP || r.outcome === NOT_RUN).length;
  if (failed) return `${failed} failed` + (skipped ? `, ${skipped} not done` : "");
  return skipped ? `nothing failed, ${skipped} not done` : "all passed";
}

export function report(results, info, carries) {
  results = complete(results);
  const width = Math.max(...results.map((r) => r.title.length));
  const rows = results.map((r) => `${r.title.padEnd(width)}  ${r.outcome.padEnd(7)}  ${r.at.padEnd(16)}  ${r.detail}`.trimEnd());
  return ["16M Box bench test", stamp(), `MAC ${info.mac || "?"}, firmware ${info.version || "?"}, web tool carrying ${carries || "?"}`, "",
    ...rows, "", "Result: " + verdict(results), ""].join("\n");
}

export function fileName(info, d = new Date()) {
  return `16m_box_${info.mac || "unknown"}_${stamp(d).replace(/[-:]/g, "").replace(" ", "_")}.txt`;
}
