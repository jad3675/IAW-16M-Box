"""The window: the same checks as the command line, and the rig driven by hand."""
import queue
import re
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import __version__, report, scale, settings
from .checks import CHECKS, FAIL, PASS, Bench, Operator
from .firmware import Firmware, NotFirmware
from .journal import Journal
from .link import Cancelled, LinkError, ports
from .session import Session, find

NONE = "(not connected)"
QUICK = {"box", "volts", "aimout"}       # needs no ECU: three wires for the wideband, two resistors and a diode for AiM
POLL = re.compile(r" r[<>] @(ecu|aim)\b")
# name, label, low, high, step, where it starts
SLIDERS = [
    ("rpm", "Engine speed, rpm", 0, 12000, 100, 1100),
    ("throttle", "Throttle, degrees", 0, 85, 1, 0),
    ("water", "Water, C", -20, 130, 1, 80),
    ("air", "Air, C", -20, 60, 1, 23),
    ("battery", "Battery, V", 8, 16, 0.1, 13.9),
    ("wb1", "Wideband 1, V", 0, 3.2, 0.05, 0),
    ("wb2", "Wideband 2, V", 0, 3.2, 0.05, 0),
]
FAULTS = [("mute", "ECU says nothing"), ("drop", "One reply in fifty goes missing"), ("noise", "FFh to every byte, as a dead line")]


class Window(Operator):
    def __init__(self, root):
        self.root = root
        root.title("16M Rig Tool " + __version__)
        self.ui = queue.Queue()
        self.job = None
        self.stop = threading.Event()
        self.skip = threading.Event()
        self.results, self.rig_info, self.box_info = [], {}, {}
        self.quiet = False          # by hand, the same two questions go out twice a second: keep those off the screen
        self.journal = Journal(lambda line: self.quiet and POLL.search(line) or self.on_ui(self._log, line))
        try:
            self.firmware = Firmware()
        except NotFirmware:
            self.firmware = None
        self._build()
        self.wanted = self._wanted()
        self.refresh()
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(50, self._drain)

    # ------------------------------------------------------------ layout

    def _build(self):
        root = self.root
        root.columnconfigure(0, weight=1)
        root.rowconfigure(2, weight=3)
        root.rowconfigure(5, weight=1)

        top = ttk.Frame(root, padding=(8, 8, 8, 2))
        top.grid(row=0, column=0, sticky="ew")
        ttk.Label(top, text="Rig").pack(side="left")
        self.rig_port = ttk.Combobox(top, width=22, state="readonly")
        self.rig_port.pack(side="left", padx=(4, 12))
        ttk.Label(top, text="Box's own port (J5)").pack(side="left")
        self.box_port = ttk.Combobox(top, width=22, state="readonly")
        self.box_port.pack(side="left", padx=(4, 12))
        ttk.Button(top, text="Refresh", command=self.refresh).pack(side="left")
        self.find_button = ttk.Button(top, text="Find them", command=self.find)
        self.find_button.pack(side="left", padx=4)

        bar = ttk.Frame(root, padding=(8, 2))
        bar.grid(row=1, column=0, sticky="ew")
        self.flash_button = ttk.Button(bar, text="Flash the rig", command=self.flash)
        self.flash_button.pack(side="left")
        self.test_button = ttk.Button(bar, text="Run the test", command=self.test)
        self.test_button.pack(side="left", padx=4)
        self.quick_button = ttk.Button(bar, text="Just wideband and AiM", command=lambda: self.test(QUICK))
        self.quick_button.pack(side="left", padx=(0, 4))
        self.guided = tk.BooleanVar(value=False)
        ttk.Checkbutton(bar, text="with the two checks that need me", variable=self.guided).pack(side="left", padx=4)
        self.hand_button = ttk.Button(bar, text="Drive it by hand", command=self.by_hand)
        self.hand_button.pack(side="left", padx=4)
        self.aim_button = ttk.Button(bar, text="Watch the AiM output", command=self.watch_aim)
        self.aim_button.pack(side="left", padx=4)
        self.stop_button = ttk.Button(bar, text="Stop", command=self.stop.set, state="disabled")
        self.stop_button.pack(side="left", padx=4)
        ttk.Button(bar, text="Save results", command=self.save).pack(side="left", padx=4)
        self.wiring_button = ttk.Button(bar, text="Wiring", command=self.wiring)
        self.wiring_button.pack(side="left", padx=4)

        middle = ttk.Frame(root, padding=(8, 2))
        middle.grid(row=2, column=0, sticky="nsew")
        middle.columnconfigure(0, weight=1)
        middle.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(middle, columns=("outcome", "detail"), height=len(CHECKS))
        self.tree.heading("#0", text="Check")
        self.tree.heading("outcome", text="Result")
        self.tree.heading("detail", text="What was found")
        self.tree.column("#0", width=300, stretch=False)
        self.tree.column("outcome", width=70, stretch=False)
        self.tree.column("detail", width=560)
        self.tree.tag_configure(FAIL, foreground="#b00020")
        self.tree.tag_configure(PASS, foreground="#1b6e2d")
        self.tree.grid(row=0, column=0, sticky="nsew")
        self.tree.bind("<<TreeviewSelect>>", self._picked)
        for c in CHECKS:
            self.tree.insert("", "end", iid=c.title, text=c.title, values=("", ""))

        hand = ttk.LabelFrame(middle, text="By hand", padding=6)
        hand.grid(row=0, column=1, sticky="ns", padx=(8, 0))
        self.key = tk.BooleanVar(value=True)
        ttk.Checkbutton(hand, text="Key on", variable=self.key).grid(row=0, column=0, columnspan=3, sticky="w")
        self.values, self.shown = {}, {}
        for row, (name, label, low, high, step, start) in enumerate(SLIDERS, 1):
            ttk.Label(hand, text=label).grid(row=row, column=0, sticky="w")
            var = tk.DoubleVar(value=start)
            shown = ttk.Label(hand, width=6, anchor="e")
            ttk.Scale(hand, from_=low, to=high, variable=var, length=170).grid(row=row, column=1, padx=4)
            shown.grid(row=row, column=2)
            var.trace_add("write", lambda *_, v=var, s=shown, st=step: s.config(text=self._round(v.get(), st)))
            shown.config(text=self._round(start, step))
            self.values[name], self.shown[name] = var, step
        self.faults = {}
        for row, (name, label) in enumerate(FAULTS, len(SLIDERS) + 1):
            self.faults[name] = tk.BooleanVar(value=False)
            ttk.Checkbutton(hand, text=label, variable=self.faults[name]).grid(row=row, column=0, columnspan=3, sticky="w")
        self.reads = ttk.Label(hand, text="Logger reads: nothing yet", justify="left", wraplength=330)
        self.reads.grid(row=20, column=0, columnspan=3, sticky="w", pady=(8, 0))
        self.asks = ttk.Label(hand, text="", justify="left", wraplength=330)
        self.asks.grid(row=21, column=0, columnspan=3, sticky="w")

        say = ttk.Frame(root, padding=(8, 4))
        say.grid(row=3, column=0, sticky="ew")
        say.columnconfigure(0, weight=1)
        self.title = ttk.Label(say, text="Plug in the rig, choose its port, and run the test.", font=("TkDefaultFont", 11, "bold"))
        self.title.grid(row=0, column=0, sticky="w")
        self.text = ttk.Label(say, text="", wraplength=900, justify="left")
        self.text.grid(row=1, column=0, sticky="w")
        self.skip_button = ttk.Button(say, text="Skip this one", command=self.skip.set)
        self.progress = ttk.Progressbar(root, maximum=1.0)
        self.progress.grid(row=4, column=0, sticky="ew", padx=8)

        self.log = tk.Text(root, height=8, wrap="none", state="disabled", font=("TkFixedFont", 9))
        self.log.grid(row=5, column=0, sticky="nsew", padx=8, pady=(4, 8))

    @staticmethod
    def _round(value, step):
        return "%d" % (round(value / step) * step) if step >= 1 else "%.2f" % (round(value / step) * step)

    def value(self, name):
        step = self.shown[name]
        return round(self.values[name].get() / step) * step

    def _wanted(self):
        """The by-hand controls as they stand, read here on the window's own thread for the worker to pick up."""
        return (self.key.get(), tuple(self.value(n) for n, *_ in SLIDERS), tuple(self.faults[n].get() for n, _ in FAULTS))

    # ------------------------------------------------------------ from other threads

    def on_ui(self, work, *args):
        self.ui.put((work, args))

    def _drain(self):
        try:
            while True:
                work, args = self.ui.get_nowait()
                work(*args)
        except queue.Empty:
            pass
        self.wanted = self._wanted()
        self.root.after(50, self._drain)

    def _log(self, line):
        self.log.config(state="normal")
        self.log.insert("end", line + "\n")
        if int(self.log.index("end-1c").split(".")[0]) > 2000:
            self.log.delete("1.0", "500.0")
        self.log.see("end")
        self.log.config(state="disabled")

    def _say(self, title, text="", skippable=False):
        self.title.config(text=title)
        self.text.config(text=text)
        if skippable:
            self.skip_button.grid(row=0, column=1, rowspan=2, padx=8)
        else:
            self.skip_button.grid_forget()

    def _row(self, result):
        self.tree.item(result.title, values=(result.outcome, result.detail), tags=(result.outcome,))
        self.tree.see(result.title)

    def _picked(self, _):
        picked = self.tree.selection()
        if picked and not self.job:
            values = self.tree.item(picked[0], "values")
            if values and values[1]:
                self._say(picked[0] + ": " + values[0], values[1])

    def watch(self, title, text, look, every=0.3):
        """Called on the worker's thread by a check that needs somebody."""
        self.skip.clear()
        self.on_ui(self._say, title, text, True)
        while True:
            if self.stop.is_set():
                raise Cancelled()
            if self.skip.is_set():
                return None
            done, words = look()
            self.on_ui(self._say, title, text + "\n\n" + words, True)
            if done:
                return True
            time.sleep(every)

    # ------------------------------------------------------------ ports

    def refresh(self):
        names = [device for device, _ in ports()]
        kept = settings.load()
        self.rig_port["values"] = names
        self.box_port["values"] = [NONE] + names
        if not self.rig_port.get() or self.rig_port.get() not in names:
            self.rig_port.set(kept.get("rig") if kept.get("rig") in names else (names[0] if names else ""))
        if not self.box_port.get() or self.box_port.get() not in [NONE] + names:
            self.box_port.set(kept.get("box") if kept.get("box") in names else NONE)

    def find(self):
        def work():
            self.on_ui(self._say, "Asking each port what it is")
            rig, box = find(self.journal)
            self.on_ui(self._found, rig, box)
        self._start(work)

    def _found(self, rig, box):
        self.refresh()
        if rig:
            self.rig_port.set(rig)
        self.box_port.set(box or NONE)
        self._say("Rig on %s" % rig if rig else "No rig answered",
                  ("The box's own port is %s." % box if box else "The box's own port is not connected: two checks will be skipped.") if rig else
                  "If the dev board is new, choose its port and press Flash the rig.")

    def _ports(self):
        rig, box = self.rig_port.get(), self.box_port.get()
        if not rig:
            raise LinkError("Choose the rig's port first.")
        settings.save(rig=rig, box=None if box == NONE else box)
        return rig, ("none" if box == NONE or box == rig else box)

    # ------------------------------------------------------------ jobs

    def _start(self, work):
        if self.job:
            return
        self.stop.clear()
        self._controls(False)
        self.job = threading.Thread(target=self._guarded, args=(work,), daemon=True)
        self.job.start()

    def _guarded(self, work):
        try:
            work()
        except Cancelled:
            self.on_ui(self._say, "Stopped")
        except (LinkError, NotFirmware, OSError) as e:
            self.journal("! %s" % e)
            self.on_ui(self._say, "That did not work", str(e))
        except Exception as e:                           # a bug: say so and keep the window alive
            self.journal("! %r" % e)
            self.on_ui(self._say, "Something went wrong in this program", repr(e))
        finally:
            self.quiet = False
            self.on_ui(self._finish)

    def _finish(self):
        self.job = None
        self._controls(True)
        self.progress["value"] = 0

    def _controls(self, on):
        state = "normal" if on else "disabled"
        for b in (self.flash_button, self.test_button, self.quick_button, self.hand_button, self.aim_button, self.find_button, self.wiring_button):
            b.config(state=state)
        self.stop_button.config(state="disabled" if on else "normal")

    def flash(self):
        if not self.firmware:
            self._say("No rig firmware packed with this program", "Run build.py first, or use the exe from the Releases page.")
            return
        try:
            rig, _ = self._ports()
        except LinkError as e:
            self._say(str(e))
            return

        def work():
            from .flash import flash
            self.on_ui(self._say, "Writing the rig's firmware", "About twenty seconds. The board restarts by itself.")
            found = flash(rig, self.firmware, log=self.journal, progress=lambda f: self.on_ui(self.progress.config, {"value": f}), cancelled=self.stop.is_set)
            self.on_ui(self._say, "Rig firmware %s is on the board" % self.firmware.version, "%s, MAC %s. Wire it up and run the test." % (found["chip"], found["mac"]))
        self._start(work)

    def test(self, only=None):
        try:
            rig_port, box_port = self._ports()
        except LinkError as e:
            self._say(str(e))
            return
        for c in CHECKS:
            self.tree.item(c.title, values=("", ""), tags=())
        self.results = []
        guided = self.guided.get() and only is None

        def work():
            with Session(rig_port, box_port, self.journal, self.stop.is_set) as (rig, box):
                bench = Bench(rig, self, box, self.firmware.version if self.firmware else None)
                count = [0]
                total = sum((guided or not c.person) and (only is None or c.key in only or c.key == "rig") for c in CHECKS)

                def finished(result):
                    count[0] += 1
                    self.results.append(result)
                    self.on_ui(self._row, result)
                    self.on_ui(self.progress.config, {"value": count[0] / total})
                bench.run(only, guided, started=lambda title: self.on_ui(self._say, title, "Working on it."), finished=finished)
                self.rig_info, self.box_info = bench.info, bench.box_info_
            done = report.complete(self.results) if only is None else self.results
            failed = [r.title for r in done if r.outcome == FAIL]
            self.on_ui(self._say, "Result: " + report.verdict(done), ("Failed: " + ", ".join(failed) + ". Click a line to read it in full.") if failed else "")
        self._start(work)

    def by_hand(self):
        try:
            rig_port, _ = self._ports()
        except LinkError as e:
            self._say(str(e))
            return

        def work():
            with Session(rig_port, "none", self.journal, self.stop.is_set) as (rig, _):
                rig.dac_points = settings.dac_points(settings.load(), rig.id()["mac"])
                self.on_ui(self._say, "By hand", "The sliders are what the ECU and the two wideband outputs say. Stop when you are done.")
                rig.fault()
                last, before = None, rig.ecu()["req"]
                self.quiet = True
                while not self.stop.is_set():
                    now = self.wanted
                    if now != last:
                        key, (rpm, throttle, water, air, battery, wb1, wb2), (mute, drop, noise) = now
                        rig.fault(mute=int(mute), drop=2 if drop else 0, noise=int(noise))
                        rig.set(rpm=rpm, throttle=throttle, water=water, air=air, battery=battery, turning=rpm > 0)
                        rig.dac(rig.code_for(wb1 * 1000), rig.code_for(wb2 * 1000))
                        if last is None or key != last[0]:
                            rig.key("on" if key else "off")
                        last = now
                    rig.link.listen(0.5)
                    e, a = rig.ecu(), rig.aim()
                    reads = "\n".join("  %-9s %s" % (k, scale.aim_words(k, a[k].value) if 0 <= a[k].age < 1500 else "--") for k in scale.AIM)
                    rate = (e["req"] - before) * 2
                    asks = "ECU: %s, %d requests a second, %d handshakes%s" % (
                        "key off" if not e["key"] else "being read" if e["diag"] and rate else "in diagnostic mode, not being asked" if e["diag"] else
                        "key on, waiting for the box", rate, e["hs"],
                        ", test %02Xh running" % e["test"] if e["test"] else ", in test mode" if e["testmode"] else "")
                    before = e["req"]
                    self.on_ui(self.reads.config, {"text": "Logger reads:\n" + reads})
                    self.on_ui(self.asks.config, {"text": asks})
                rig.fault()
        self._start(work)

    def watch_aim(self):
        """A window of its own: every byte from the AiM terminal as it arrives, and each channel against AiM's table."""
        from . import aim
        try:
            rig_port, box_port = self._ports()
        except LinkError as e:
            self._say(str(e))
            return
        pattern = box_port != "none"
        top = tk.Toplevel(self.root)
        top.title("AiM output")
        top.geometry("980x640")
        top.columnconfigure(0, weight=1)
        top.rowconfigure(1, weight=1)
        top.rowconfigure(3, weight=2)
        head = ttk.Label(top, padding=8, justify="left", wraplength=940, text=(
            "RS-232, 19200 baud, 8 bits, no parity, 1 stop. Each packet is five bytes: channel, A3, value high, value low, and the sum of those four.\n" +
            ("The box is being asked, over J5, to send its test pattern." if pattern else
             "Showing whatever the box sends. With no ECU it sends nothing: choose the box's own port (J5) and it will be asked for its test pattern.")))
        head.grid(row=0, column=0, sticky="ew")
        table = ttk.Treeview(top, columns=("name", "last", "reading", "seen", "spec", "words"), height=16)
        for key, title, width in (("#0", "Ch", 50), ("name", "AiM's name for it", 200), ("last", "Last packet", 130), ("reading", "Reading", 100),
                                  ("seen", "Seen", 70), ("spec", "AiM says", 70), ("words", "", 330)):
            table.heading(key, text=title)
            table.column(key, width=width, stretch=key == "words")
        table.tag_configure("good", foreground="#1b6e2d")
        table.tag_configure("bad", foreground="#b00020")
        table.tag_configure("absent", foreground="#888888")
        table.grid(row=1, column=0, sticky="nsew", padx=8)
        for channel, spec in aim.CHANNELS.items():
            table.insert("", "end", iid=str(channel), text=str(channel), values=(spec.name, "", "", "", "%d Hz" % spec.hz, ""), tags=("absent",))
        summary = ttk.Label(top, padding=8, text="Waiting for the first byte.", font=("TkDefaultFont", 10, "bold"))
        summary.grid(row=2, column=0, sticky="ew")
        log = tk.Text(top, height=12, wrap="none", state="disabled", font=("TkFixedFont", 9))
        log.tag_configure("junk", foreground="#b00020")
        log.grid(row=3, column=0, sticky="nsew", padx=8, pady=(0, 8))
        alive = [True]

        def closed():
            alive[0] = False
            self.stop.set()
            top.destroy()
        top.protocol("WM_DELETE_WINDOW", closed)

        def show(rows, words, lines):
            if not alive[0]:
                return
            for channel, name, last, reading, hz, spec_hz, good, said in rows:
                iid = str(channel)
                if not table.exists(iid):
                    table.insert("", "end", iid=iid, text=iid)
                table.item(iid, values=(name, last, reading, hz, spec_hz, said), tags=("absent" if good is None else "good" if good else "bad",))
            summary.config(text=words)
            if lines:
                log.config(state="normal")
                for text, junk in lines:
                    log.insert("end", text + "\n", ("junk",) if junk else ())
                if int(log.index("end-1c").split(".")[0]) > 1500:
                    log.delete("1.0", "500.0")
                log.see("end")
                log.config(state="disabled")

        def work():
            with Session(rig_port, box_port, self.journal, self.stop.is_set) as (rig, box):
                if box:
                    rig.key("off")              # the box will not take bench commands while an ECU is answering it
                    box.bench(True)
                    box.aim_pattern(True)
                rig.raw_feed(True)
                self.on_ui(self._say, "Watching the AiM output", "Close its window, or press Stop, when you are done.")
                monitor, began, kept = aim.Monitor(), None, time.monotonic()
                try:
                    while not self.stop.is_set():
                        rig.link.listen(0.3)
                        lines = []
                        for ms, data in rig.take_raw():
                            began = ms if began is None else began
                            for kind, some in monitor.feed(data, ms):
                                lines.append(("%8.3f  %s" % ((ms - began) / 1000, aim.explain(some) if kind == "packet" else
                                                              some.hex(" ").upper() + "   not part of a packet"), kind != "packet"))
                        self.on_ui(show, monitor.rows(), monitor.summary(), lines)
                        if box and time.monotonic() - kept > 30:        # bench mode ends by itself if nothing is said to it
                            box.aim_pattern(True)
                            kept = time.monotonic()
                finally:
                    try:
                        rig.raw_feed(False)
                    except Exception:
                        pass
        self._start(work)

    def wiring(self):
        try:
            rig_port, _ = self._ports()
        except LinkError as e:
            self._say(str(e))
            return
        top = tk.Toplevel(self.root)
        top.title("How the breadboard is wired")
        top.transient(self.root)
        k, aim = tk.StringVar(value="npn"), tk.StringVar(value="direct")
        frame = ttk.Frame(top, padding=10)
        frame.pack()
        ttk.Label(frame, text="K line").grid(row=0, column=0, sticky="w")
        ttk.Radiobutton(frame, text="a transistor and a divider", variable=k, value="npn").grid(row=0, column=1, sticky="w")
        ttk.Radiobutton(frame, text="a line driver chip (L9637D)", variable=k, value="chip").grid(row=0, column=2, sticky="w")
        ttk.Label(frame, text="AiM").grid(row=1, column=0, sticky="w")
        ttk.Radiobutton(frame, text="straight from RS-232, divider and diode", variable=aim, value="direct").grid(row=1, column=1, sticky="w")
        ttk.Radiobutton(frame, text="through a MAX3232", variable=aim, value="chip").grid(row=1, column=2, sticky="w")
        low, high = settings.MEASURE_CODES
        ttk.Label(frame, text="\nThe wideband outputs, by a meter (optional). Press each button, measure either output, type what the meter says.",
                  wraplength=520, justify="left").grid(row=2, column=0, columnspan=3, sticky="w")
        entries = []
        for row, (word, code) in enumerate((("low", low), ("high", high)), 3):
            ttk.Button(frame, text="Set both %s" % word, command=lambda c=code: self._quick(rig_port, lambda rig: rig.dac(c, c))).grid(row=row, column=0, sticky="w")
            entry = ttk.Entry(frame, width=8)
            entry.grid(row=row, column=1, sticky="w")
            ttk.Label(frame, text="mV").grid(row=row, column=2, sticky="w")
            entries.append(entry)

        def apply():
            def work(rig):
                info = rig.id()
                try:
                    mv = [float(e.get()) for e in entries]
                    kept = settings.load().get("dac", {})
                    kept[info["mac"]] = mv
                    settings.save(dac=kept)
                except ValueError:
                    pass                                 # nothing typed: the outputs stay nominal
                rig.dac(0, 0)
                if (k.get(), aim.get()) != (info["k"], info["aim"]):
                    rig.link.ask("@wire k=%s aim=%s" % (k.get(), aim.get()), seconds=4)
                self.on_ui(self._say, "Kept", "The rig has restarted if its wiring was changed.")
            self._quick(rig_port, work)
            top.destroy()
        ttk.Button(frame, text="Keep", command=apply).grid(row=5, column=2, sticky="e", pady=(8, 0))

        def show(rig):
            info = rig.id()
            self.on_ui(k.set, info["k"])
            self.on_ui(aim.set, info["aim"])
        self._quick(rig_port, show)

    def _quick(self, rig_port, work):
        def job():
            with Session(rig_port, "none", self.journal, self.stop.is_set) as (rig, _):
                work(rig)
        self._start(job)

    def save(self):
        if not self.results:
            self._say("Nothing to save yet", "Run the test first.")
            return
        path = filedialog.asksaveasfilename(initialfile=report.file_name(self.box_info), defaultextension=".txt", filetypes=[("Text", "*.txt")])
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write(report.text(self.results, self.rig_info, self.box_info, __version__))
            self._say("Saved", path)

    def close(self):
        if self.job and not messagebox.askokcancel("16M Rig Tool", "Something is still running. Close anyway?"):
            return
        self.stop.set()
        self.journal.close()
        self.root.destroy()


def main():
    root = tk.Tk()
    root.minsize(1100, 720)
    Window(root)
    root.mainloop()
    return 0
