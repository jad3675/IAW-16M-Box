// Writes the firmware to a board through its serial port, with Espressif's esptool-js. The person
// is talked through the buttons by listening to what the chip says as it starts, as in the
// Windows tool. Rev C puts itself in download mode through its USB bridge; rev B needs the buttons.
//
// The chip's own loader in ROM does the writing. esptool-js would rather upload a helper program
// first (its "stub"), which is faster at high speeds; this does not, because the ROM is enough at
// 115200 baud, it is one thing fewer to go wrong over three jumper wires, and it is the path that
// can be run from end to end against Espressif's emulator, which carries the real ROM.
import { Cancelled, LinkError } from "./bench.js";
import { Link, heard, waitForStart } from "./serial.js";

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const ADDRESS = { "bootloader.bin": 0x1000, "partitions.bin": 0x8000, "boot_app0.bin": 0xE000, "firmware.bin": 0x10000 };
// Where the box keeps its name, code, paired phones and calibration: the nvs partition of min_spiffs.csv.
const SETTINGS = { address: 0x9000, size: 0x5000 };

/** The files to write, checked against the list that came with them: { version, parts: [{ name, address, data }] } */
export async function loadFirmware(base, get = fetch) {
  const listed = await get(new URL("manifest.json", base));
  if (!listed.ok) throw new Error("No firmware beside this page.");
  const manifest = await listed.json();
  const parts = [];
  for (const { name, sha256 } of manifest.parts) {
    if (!(name in ADDRESS)) throw new Error("Unexpected file in the firmware list: " + name);
    const got = await get(new URL(name, base));
    if (!got.ok) throw new Error("Could not fetch " + name);
    const data = new Uint8Array(await got.arrayBuffer());
    const sum = [...new Uint8Array(await crypto.subtle.digest("SHA-256", data))].map((b) => b.toString(16).padStart(2, "0")).join("");
    if (sum !== sha256) throw new Error(name + " did not arrive whole. Reload the page and try again.");
    parts.push({ name, address: ADDRESS[name], data });
  }
  if (parts.length !== 4) throw new Error("The firmware list is not complete.");
  return { version: manifest.version, parts, size: parts.reduce((n, p) => n + p.data.length, 0) };
}

/** The two-transistor reset every ESP32 board with a USB bridge has: EN low, then up with IO0 held low. */
async function intoDownload(port) {
  try {
    await port.setSignals({ dataTerminalReady: false, requestToSend: true });
    await sleep(100);
    await port.setSignals({ dataTerminalReady: true, requestToSend: false });
    await sleep(60);
    await port.setSignals({ dataTerminalReady: false, requestToSend: false });
  } catch (e) { /* an adapter without the lines: the buttons, then */ }
}

/**
 * port      the serial port, closed
 * firmware  from loadFirmware
 * esptool   { ESPLoader, Transport } from esptool-js
 * say(text, title)   what the person should see now
 * progress(0..1), log(line), cancelled()
 * Resolves to { chip, mac, started }: started is false if the box was not heard to start afterwards.
 */
export async function flash({ port, firmware, esptool, erase = false, say, log, progress = () => {}, cancelled = () => false, patience = 180 }) {
  const { ESPLoader, Transport } = esptool;
  const terminal = { clean() {}, write(text) { if (text.trim()) log(text.trim()); }, writeLine(text) { if (text.trim()) log(text.trim()); } };

  /** The chip's loader, or null if nothing answered. Leaves the port closed either way. */
  const attempt = async () => {
    const transport = new Transport(port, false);
    const loader = new ESPLoader({ transport, baudrate: 115200, romBaudrate: 115200, terminal, debugLogging: false });
    try {
      await loader.detectChip("no_reset");
      return { loader, transport };
    } catch (e) {
      log("No answer from the chip's loader (" + String(e.message || e).split("\n")[0] + ")");
      try { await transport.disconnect(); } catch (e2) { /* was not open */ }
      return null;
    }
  };

  /** Listens until the chip says something worth acting on, or seconds pass. */
  const listen = async (seconds, auto) => {
    const link = await new Link(port, { log, cancelled }).open();
    try {
      if (auto) await intoDownload(port);
      for await (const line of link.lines(seconds)) {
        const what = line ? heard(line) : "";
        if (what === "download" || what === "restarted" || what === "running") return what;
      }
      return link.bytes ? "noise" : "";
    } finally {
      await link.close();
    }
  };

  log(`Firmware ${firmware.version}, ${firmware.size} bytes in ${firmware.parts.length} parts, at 115200 baud`);
  say("Looking for the board.", "Looking");
  // Rev C, or any adapter with the reset lines wired, goes into download mode by itself.
  let what = await listen(1.5, true);
  let found = what === "download" || what === "" ? await attempt() : null;
  const end = performance.now() + patience * 1000;
  while (!found) {
    if (performance.now() > end) throw new LinkError("Gave up waiting for the board. Check the three wires and its 12 V, then try again.");
    say(what === "restarted" || what === "running"
      ? "It restarted, but BOOT was not down at that moment.\n\nPress BOOT and keep it down, then tap RESET."
      : "Press BOOT and KEEP IT DOWN. With your other hand, tap RESET. Then let go of BOOT.\n\n" +
        "If nothing happens here when you do: adapter RX goes to TXD0, adapter TX to RXD0, grounds together, and the board needs its 12 V.",
      "Put the board in download mode");
    what = await listen(15, false);
    if (what === "download") {
      log("The chip says it is in download mode");
      say("Got it. Let go of BOOT.", "Let go");
    }
    // Silence can also be a chip that was already waiting in download mode: ask it.
    if (what === "download" || what === "") found = await attempt();
  }

  const { loader, transport } = found;
  try {
    const chip = loader.chip.CHIP_NAME;
    if (chip !== "ESP32") throw new LinkError(`That is an ${chip}, not this box's ESP32. Nothing was written.`);
    const mac = String(await loader.chip.readMac(loader)).replace(/:/g, "").toUpperCase();
    log(`Chip: ${await loader.chip.getChipDescription(loader)}, MAC ${mac}`);
    // Two things esptool-js leaves to its helper program. The ROM does not turn the flash chip on by
    // itself, and it takes 1 KB at a time, not the helper's 16 KB (it answers "invalid message" to more).
    await loader.flashSpiAttach(0);
    loader.FLASH_WRITE_SIZE = loader.chip.FLASH_WRITE_SIZE || 0x400;
    const id = await loader.readFlashId();
    log("Flash ID: " + id.toString(16).toUpperCase().padStart(6, "0"));
    if (id === 0xFFFFFF || id === 0) throw new LinkError("The board's flash chip does not answer. Nothing was written.");
    say(`Board found. Writing version ${firmware.version}` + (erase ? ", and clearing the box's settings" : "") +
      ".\n\nHands off both buttons, and leave the cable alone: about two minutes.", "Writing");
    // Settings are cleared by writing over them: the ROM cannot erase a whole chip, and need not.
    const files = (erase ? [{ data: new Uint8Array(SETTINGS.size).fill(0xFF), address: SETTINGS.address }] : [])
      .concat(firmware.parts.map((p) => ({ data: p.data, address: p.address })));
    const sizes = files.map((f) => f.data.length);
    const whole = sizes.reduce((a, b) => a + b, 0);
    await loader.writeFlash({
      fileArray: files, flashSize: "keep", flashMode: "keep", flashFreq: "keep", eraseAll: false, compress: true,
      reportProgress: (index, written, total) => {
        const before = sizes.slice(0, index).reduce((a, b) => a + b, 0);
        progress(Math.min(1, (before + sizes[index] * (total ? written / total : 1)) / whole));
      },
    });
    progress(1);
    log("Written and checked");
    try {
      await loader.after("hard_reset");
    } catch (e) {
      log("The chip did not take the restart: " + (e.message || e));
    }
    await transport.disconnect();

    // Rev C restarts through its bridge. Rev B has to be tapped.
    say("Written. Waiting for the box to start.", "Starting");
    const link = await new Link(port, { log, cancelled }).open();
    try {
      let started = await waitForStart(link, 5);
      if (!started) {
        say("Written. Now tap RESET once to start it.", "Tap RESET");
        started = await waitForStart(link, 60);
      }
      return { chip, mac, started };
    } finally {
      await link.close();
    }
  } catch (e) {
    try { await transport.disconnect(); } catch (e2) { /* already closed */ }
    throw e;
  }
}

export { Cancelled };
