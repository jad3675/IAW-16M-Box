// A box that is not there: answers the bench commands as the firmware does, behind something that
// looks like a Web Serial port. For the tests, in Node and in a browser.

export class PretendBox {
  constructor(over = {}) {
    Object.assign(this, {
      version: "0.9", mac: "7CD544B35CF8", flash: 4194304, name: "16M Box 5CF8",
      adcFitted: true, adcDrops: 0,           // adcDrops: one look in this many says found=0, as firmware 0.6 to 0.8 did
      echo: "done=1 a=16/16/0 b=64/64/0", hearsLow: 0, hearsHigh: 1,
      radio: "wifi=1 seen=3 best=-52 bluetooth=1", ecu: false,
      benchEndsAfter: 0,                        // leave bench mode by itself after this many commands, once
      wb: [0, 0],                               // millivolts at each wideband input; a test moves them
      noise: true, chunk: 7,                    // log lines between answers; bytes per read, to split lines across reads
    }, over);
    this.benching = false;
    this.looks = 0;
    this.commands = 0;
    this.good = 100;
    this.presses = 0;
    this.led = [];
    this.held = "high";
    this.heard = [];
    this.opens = 0;
    this.isOpen = false;
    this.signals = [];
    const box = this;
    this.port = {
      getInfo: () => ({ usbVendorId: 0x0403, usbProductId: 0x6001 }),
      async open(options) {
        if (box.isOpen) throw new Error("The port is already open.");
        box.isOpen = true;
        box.opens++;
        box.baud = options.baudRate;
        box.partial = "";
        this.readable = new ReadableStream({ start(c) { box.out = c; }, cancel() { box.out = null; } });
        this.writable = new WritableStream({ write(bytes) { box.take(new TextDecoder().decode(bytes)); } });
      },
      async close() {
        box.isOpen = false;
        try { if (box.out) box.out.close(); } catch (e) { /* cancelled already */ }
        box.out = null;
      },
      async setSignals(s) { box.signals.push(s); },
    };
  }

  say(text) {
    if (!this.out) return;
    const bytes = new TextEncoder().encode(text);
    for (let i = 0; i < bytes.length; i += this.chunk) this.out.enqueue(bytes.slice(i, i + this.chunk));
  }

  take(text) {
    this.partial += text;
    let at;
    while ((at = this.partial.indexOf("\n")) >= 0) {
      const line = this.partial.slice(0, at).trim();
      this.partial = this.partial.slice(at + 1);
      if (line) this.command(line);
    }
  }

  command(s) {
    this.heard.push(s);
    this.commands++;
    if (this.noise && this.commands % 3 === 0) this.say("[   93s] waiting for the ECU, ECU found 0 time(s)\r\n");
    const answer = (text) => this.say("\r\n" + text + "\r\n");
    if (s === "@info") {
      return answer(`@info version=${this.version} slot=app0 trial=0 setup=0 mac=${this.mac} flash=${this.flash} rev=301 reset=1 heap=92376 state=1 name=${this.name}`);
    }
    if (s === "@bench on") {
      this.benching = !this.ecu;
      return answer("@bench " + (this.ecu ? "refused an ECU is answering" : "on"));
    }
    if (this.benchEndsAfter && this.commands > this.benchEndsAfter) {
      this.benchEndsAfter = 0;
      this.benching = false;
    }
    if (!this.benching) return answer("@error bench is off");
    if (s === "@bench off") {
      this.benching = false;
      return answer("@bench off");
    }
    if (s === "@echo") return answer("@echo " + this.echo);
    if (s === "@low" || s === "@high") {
      this.held = s.slice(1);
      return answer("@line hears=" + (s === "@low" ? this.hearsLow : this.hearsHigh));
    }
    if (s === "@adc") {
      this.looks++;
      this.good += 2;
      const found = this.adcFitted && !(this.adcDrops && this.looks % this.adcDrops === 0);
      return answer(`@adc found=${found ? 1 : 0} mv1=${this.wb[0]} mv2=${this.wb[1]}` + (this.version >= "0.6" ? ` good=${this.adcFitted ? this.good : 0} retried=1 lost=0` : ""));
    }
    if (s === "@button") return answer(`@button down=0 presses=${this.presses}`);
    if (s === "@led on" || s === "@led off") {
      this.led.push(s.slice(5));
      return answer("@led ok");
    }
    if (s === "@radio") return answer(`@radio ${this.radio} name=${this.name}`);
    return answer("@error unknown");
  }
}
