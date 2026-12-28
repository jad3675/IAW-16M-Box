// The page: choose a port, flash, test. Builds itself inside <div id="boxtool">.
import { Bench, CHECKS, FIRST, PASS, FAIL, SKIP, NOT_RUN, LinkError, Cancelled, complete, verdict, report, fileName } from "./bench.js";
import { Link, explain } from "./serial.js";
import { flash, loadFirmware } from "./flash.js";

const root = document.getElementById("boxtool");
const el = (tag, props = {}, ...kids) => {
  const e = Object.assign(document.createElement(tag), props);
  e.append(...kids);
  return e;
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

if (!("serial" in navigator)) {
  root.append(el("p", { className: "bt-stop" },
    "This page needs Chrome or Edge on a computer. They can talk to a serial port; Firefox, Safari and phones cannot. " +
    "On Windows there is also a program that does the same job: see the box's Releases page."));
} else {
  start();
}

function start() {
  let port = null, firmware = null, busy = false, stop = false, info = {};
  const results = new Map();        // title -> result, the latest of each
  const logLines = [];

  // ---- the parts of the page
  const portName = el("span", { className: "bt-port" }, "No port chosen.");
  const choose = el("button", { className: "btn", type: "button" }, "Choose the serial port");
  const carried = el("span", {}, "Fetching the firmware…");
  const erase = el("input", { type: "checkbox", id: "bt-erase" });
  const flashBtn = el("button", { className: "btn main", type: "button", disabled: true }, "Flash");
  const bar = el("progress", { max: 1, value: 0, hidden: true });
  const sayTitle = el("strong", {}), sayText = el("p", {}), sayNow = el("p", { className: "bt-now" });
  const yes = el("button", { className: "btn", type: "button" }, "Yes"), no = el("button", { className: "btn", type: "button" }, "No");
  const skip = el("button", { className: "btn", type: "button" }, "Skip"), stopBtn = el("button", { className: "btn", type: "button" }, "Stop");
  const answers = el("div", { className: "bt-answers", hidden: true }, yes, no, skip);
  const panel = el("div", { className: "bt-say", hidden: true, role: "status" }, sayTitle, sayText, sayNow, answers, stopBtn);
  const runBtn = el("button", { className: "btn main", type: "button", disabled: true }, "Run the ticked checks");
  const all = el("button", { className: "btn", type: "button" }, "Tick all"), left = el("button", { className: "btn", type: "button" }, "Not passed yet");
  const alone = el("button", { className: "btn", type: "button" }, "Only what runs by itself");
  const save = el("button", { className: "btn", type: "button", disabled: true }, "Save results"), saveLog = el("button", { className: "btn", type: "button" }, "Save the log");
  const summary = el("p", { className: "bt-verdict" });
  const logBox = el("pre", { className: "bt-log", tabIndex: 0 });
  const rows = new Map();
  const body = el("tbody");
  for (const c of CHECKS) {
    const tick = el("input", { type: "checkbox", checked: !c.revD, disabled: c === FIRST, id: "bt-" + c.key });
    const outcome = el("td", { className: "bt-outcome" }, ""), detail = el("td", {}, "");
    const tr = el("tr", { hidden: c.revD }, el("td", {}, tick), el("th", { scope: "row" }, el("label", { htmlFor: tick.id }, c.title)),
      el("td", { className: "bt-how" }, c.person ? "with you" : "by itself"), outcome, detail);
    rows.set(c.title, { tick, outcome, detail, check: c, tr });
    body.append(tr);
  }
  // A rev D board's own checks are shown once such a board has answered, and not before.
  const showRevD = (yes) => rows.forEach((row) => {
    if (!row.check.revD || row.tr.hidden === !yes) return;
    row.tr.hidden = !yes;
    row.tick.checked = yes;                 // newly shown: ticked like the rest. Hidden: nothing to run.
  });
  root.append(
    el("h2", {}, "1. Connect"),
    el("p", {}, "Rev D: a USB-C cable to the board. Rev B: a 3.3 V USB-serial adapter on the programming header, GND to pin 1, " +
      "adapter RX to pin 2, adapter TX to pin 3, its VCC left off, and 12 V on the board's power terminals."),
    el("div", { className: "bt-row" }, choose, portName),
    el("h2", {}, "2. Flash"),
    el("p", {}, carried),
    el("p", {}, erase, " ", el("label", { htmlFor: "bt-erase" }, "Clear the box's settings as well: its name, code, paired phones and calibration")),
    el("div", { className: "bt-row" }, flashBtn, bar),
    panel,
    el("h2", {}, "3. Test"),
    el("p", {}, "No bike connected. A meter helps for the checks marked “with you”; skip any you cannot do."),
    el("div", { className: "bt-row" }, runBtn, all, left, alone),
    el("div", { className: "scroll" }, el("table", { className: "bt-checks" },
      el("thead", {}, el("tr", {}, el("th", {}, ""), el("th", {}, "Check"), el("th", {}, "Runs"), el("th", {}, "Result"), el("th", {}, "What it found"))), body)),
    summary,
    el("div", { className: "bt-row" }, save, saveLog),
    el("h2", {}, "Log"),
    logBox);

  // ---- small things
  const log = (line) => {
    const t = new Date();
    const at = [t.getHours(), t.getMinutes(), t.getSeconds()].map((n) => String(n).padStart(2, "0")).join(":");
    logLines.push(at + "  " + line);
    logBox.textContent = logLines.slice(-400).join("\n");
    logBox.scrollTop = logBox.scrollHeight;
  };
  const say = (text, title = "") => {
    panel.hidden = false;
    sayTitle.textContent = title;
    sayText.textContent = text;
    sayNow.textContent = "";
    if (title) log("-- " + title);
  };
  const download = (name, text) => {
    const a = el("a", { href: URL.createObjectURL(new Blob([text], { type: "text/plain" })), download: name });
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  };
  const refresh = () => {
    choose.disabled = busy;
    flashBtn.disabled = busy || !port || !firmware;
    runBtn.disabled = busy || !port;
    for (const b of [all, left, alone]) b.disabled = busy;
    stopBtn.hidden = !busy;
    for (const r of rows.values()) r.tick.disabled = busy || r.check === FIRST;
    save.disabled = !results.size;
  };
  const show = (r) => {
    const row = rows.get(r.title);
    if (!row) return;
    row.outcome.textContent = r.outcome;
    row.outcome.dataset.outcome = r.outcome;
    row.detail.textContent = r.detail;
  };
  const sum = () => {
    summary.textContent = results.size ? "Result: " + verdict(complete([...results.values()])) : "";
  };

  // ---- what a check may ask of whoever is at the bench
  const operator = {
    async watch(title, text, look, { yesNo = false, every = 0.3 } = {}) {
      say(text, title);
      let answer;                 // undefined until they press something
      yes.hidden = no.hidden = !yesNo;
      answers.hidden = false;
      yes.onclick = () => { answer = true; };
      no.onclick = () => { answer = false; };
      skip.onclick = () => { answer = null; };
      try {
        for (;;) {
          const [done, words] = await look();
          sayNow.textContent = words;
          if (answer !== undefined) return answer;
          if (done) return true;
          if (stop) throw new Cancelled("stopped");
          const until = performance.now() + every * 1000;
          while (performance.now() < until && answer === undefined && !stop) await sleep(30);
          if (answer !== undefined) return answer;
        }
      } finally {
        answers.hidden = true;
      }
    },
  };

  const work = async (what) => {
    busy = true;
    stop = false;
    refresh();
    try {
      await what();
    } catch (e) {
      const text = e instanceof Cancelled ? "Stopped." : e instanceof LinkError ? e.message : explain(e);
      log("!! " + text);
      say(text, e instanceof Cancelled ? "Stopped" : "That did not work");
    } finally {
      busy = false;
      bar.hidden = true;
      refresh();
    }
  };

  // ---- the buttons
  choose.onclick = async () => {
    try {
      port = await navigator.serial.requestPort();
    } catch (e) {
      return;                     // they closed the chooser
    }
    const i = port.getInfo ? port.getInfo() : {};
    const hex = (n) => n.toString(16).toUpperCase().padStart(4, "0");
    portName.textContent = i.usbVendorId !== undefined ? `USB adapter ${hex(i.usbVendorId)}:${hex(i.usbProductId)} chosen.` : "Port chosen.";
    log(portName.textContent);
    refresh();
  };
  stopBtn.onclick = () => { stop = true; };
  // a row that is not shown (a rev D check, with no rev D board here) is never ticked by these
  const tickWhere = (want) => rows.forEach((r) => { r.tick.checked = !r.tr.hidden && want(r); });
  all.onclick = () => tickWhere(() => true);
  alone.onclick = () => tickWhere((r) => !r.check.person);
  left.onclick = () => tickWhere((r) => r.check === FIRST || (results.get(r.check.title) || {}).outcome !== PASS);

  flashBtn.onclick = () => work(async () => {
    bar.hidden = false;
    bar.value = 0;
    const esptool = await import("./vendor/esptool-js/bundle.js");
    const done = await flash({ port, firmware, esptool, erase: erase.checked, say, log, cancelled: () => stop, progress: (f) => { bar.value = f; } });
    log(`Flashed ${done.chip}, MAC ${done.mac}`);
    say(done.started ? `Firmware ${firmware.version} is on the board and it has started. Run the test next.`
      : `Firmware ${firmware.version} is on the board, but it was not heard to start. Tap RESET, then run the test.`, "Flashed");
  });

  runBtn.onclick = () => work(async () => {
    const only = [...rows.values()].filter((r) => r.tick.checked).map((r) => r.check.key);
    const link = await new Link(port, { log, cancelled: () => stop }).open();
    try {
      const bench = new Bench(link, operator, firmware && firmware.version);
      await bench.run({
        only,
        started: (title) => { say("", title); const r = rows.get(title); if (r) { r.outcome.textContent = "…"; delete r.outcome.dataset.outcome; } },
        finished: (r) => {
          if (r.title === FIRST.title && r.outcome === PASS && bench.info.mac !== info.mac) {     // another board: start its table afresh
            results.clear();
            rows.forEach((row) => { row.outcome.textContent = ""; row.detail.textContent = ""; delete row.outcome.dataset.outcome; });
          }
          info = bench.info.mac ? bench.info : info;
          showRevD(info.board === "D");
          results.set(r.title, r);
          show(r);
          if (!rows.has(r.title)) log("!! " + r.title + ": " + r.detail);
          sum();
        },
      });
      const extra = results.get("Bench mode");
      say(extra && extra.outcome === FAIL ? extra.detail : "Result: " + verdict(complete([...results.values()])), "Done");
      results.delete("Bench mode");
    } finally {
      await link.close();
    }
  });

  save.onclick = () => download(fileName(info), report([...results.values()], info, firmware && firmware.version));
  saveLog.onclick = () => download("16m_box_log.txt", logLines.join("\n") + "\n");

  loadFirmware(new URL("firmware/", import.meta.url)).then((f) => {
    firmware = f;
    carried.textContent = `This page carries firmware ${f.version}.`;
    flashBtn.textContent = "Flash firmware " + f.version;
    refresh();
  }, (e) => {
    carried.textContent = "The firmware could not be fetched (" + e.message + "). Testing still works.";
  });
  refresh();
}
