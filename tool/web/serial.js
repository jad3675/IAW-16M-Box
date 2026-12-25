// The serial line to a box through the browser's Web Serial: its log, and the @ commands of its
// bench mode. The same job as the Windows tool's link.py. The port is whatever the browser hands
// over (or a pretend one in the tests): open(), close(), readable, writable, setSignals().
import { Cancelled, LinkError, fields } from "./bench.js";

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

export function explain(error) {
  const text = String((error && error.message) || error);
  if (/already open|Failed to open|in use/i.test(text)) return "Another program or tab has that port open. Close it (a serial monitor, perhaps) and try again.";
  if (/device has been lost|disconnected|NetworkError/i.test(text)) return "The adapter was unplugged.";
  return text;
}

export class Link {
  constructor(port, { log = () => {}, cancelled = () => false } = {}) {
    this.port = port;
    this.log = log;
    this.cancelled = cancelled;
    this.queue = [];
    this.partial = [];
    this.bytes = 0;         // anything at all heard
    this.gone = null;
    this.reader = null;
    this.pump = null;
  }

  async open(baudRate = 115200) {
    try {
      await this.port.open({ baudRate });
    } catch (e) {
      throw new LinkError(explain(e));
    }
    // Some adapters, and rev C's own, have these wired to the board's reset. Leave the box alone.
    try {
      await this.port.setSignals({ dataTerminalReady: false, requestToSend: false });
    } catch (e) { /* an adapter without them */ }
    this.reader = this.port.readable.getReader();
    this.pump = this.read();
    return this;
  }

  async read() {
    try {
      for (;;) {
        const { value, done } = await this.reader.read();
        if (done) return;
        this.bytes += value.length;
        for (const b of value) {
          if (b !== 10) {
            if (this.partial.length < 4096) this.partial.push(b);
            continue;
          }
          const line = new TextDecoder().decode(new Uint8Array(this.partial)).replace(/^[\r\0 ]+|[\r\0 ]+$/g, "");
          this.partial = [];
          if (line && this.queue.length < 4000) this.queue.push(line);
        }
      }
    } catch (e) {
      this.gone = explain(e);
    }
  }

  async close() {
    try {
      if (this.reader) await this.reader.cancel();
    } catch (e) { /* already gone */ }
    await this.pump;
    try {
      if (this.reader) this.reader.releaseLock();
      await this.port.close();
    } catch (e) { /* already closed */ }
    this.reader = null;
  }

  /** Lines as they arrive, until seconds have gone by. A quiet moment gives null, so callers can look around. */
  async *lines(seconds) {
    const end = performance.now() + seconds * 1000;
    while (performance.now() < end) {
      if (this.cancelled()) throw new Cancelled("stopped");
      if (this.queue.length) {
        const line = this.queue.shift();
        this.log("< " + line);
        yield line;
        continue;
      }
      if (this.gone) throw new LinkError("The adapter has gone: " + this.gone);
      await sleep(Math.min(40, Math.max(1, end - performance.now())));
      if (!this.queue.length) yield null;
    }
  }

  async write(text) {
    const writer = this.port.writable.getWriter();
    try {
      await writer.write(new TextEncoder().encode(text));
    } catch (e) {
      throw new LinkError("The adapter has gone: " + explain(e));
    } finally {
      writer.releaseLock();
    }
  }

  /** Sends "@name ..." and returns the fields of the "@name" answer. */
  async ask(command, { seconds = 3, tries = 2 } = {}) {
    const name = command === "@low" || command === "@high" ? "@line" : command.split(" ")[0];
    for (let n = 0; n < tries; n++) {
      // The leading newline ends anything half-typed that noise may have put in its buffer.
      await this.write("\n" + command + "\n");
      this.log("> " + command);
      for await (const line of this.lines(seconds)) {
        if (line === null) continue;
        const at = line.indexOf("@");
        if (at < 0) continue;
        const rest = line.slice(at);
        const space = rest.indexOf(" ");
        const word = space < 0 ? rest : rest.slice(0, space);
        const said = space < 0 ? "" : rest.slice(space + 1);
        if (word === name) return fields(said);
        if (word === "@error") throw new LinkError("The box said: " + said);
      }
    }
    throw new LinkError(`The box did not answer ${command}.`);
  }
}

/** What the chip says as it starts tells whether the buttons did what they should. */
export function heard(line) {
  if (/DOWNLOAD|UART_BOOT|waiting for download/.test(line)) return "download";
  if (/16M daughter box, firmware/.test(line)) return "running";
  if (/FLASH_BOOT/.test(line) && /POWERON_RESET/.test(line)) return "restarted";    // the button; a blank chip's own restarts say otherwise
  if (/invalid header: 0xffffffff/.test(line)) return "blank";
  if (/BROWN_OUT|Brownout/.test(line)) return "brownout";
  return "";
}

/** After flashing: waits for the box's first words. */
export async function waitForStart(link, seconds) {
  for await (const line of link.lines(seconds)) {
    if (line && heard(line) === "running") {
      for await (const _ of link.lines(2.5)) { /* let it bring the radios up */ }
      return true;
    }
  }
  return false;
}
