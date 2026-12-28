"""The window. The work runs in a thread; everything it wants shown goes through one queue."""
import queue
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import __version__, report
from .checks import CHECKS, FAIL, FIRST, PASS, Bench, Operator, wait_for_start
from .firmware import Firmware, NotFirmware
from .journal import Journal, reveal
from .link import Cancelled, Link, LinkError, describe, ports

WIRING = ("1. Power: 12 V into J1. +12V is the last terminal, GND is next to it. No bike.\n"
          "2. Adapter set to 3.3 V, its VCC left off. To J5: GND to pin 1, adapter RX to pin 2, adapter TX to pin 3. "
          "Pin 1 is at the antenna end.\n"
          "3. Pick the port, then Flash, then Test. Untick the checks you do not want.")
ON, OFF = "\u2611 ", "\u2610 "


class Window(Operator):
    def __init__(self, root):
        self.root, self.jobs = root, queue.Queue()
        self.stop, self.answers, self.busy = threading.Event(), queue.Queue(), False
        self.results, self.info, self.app_file = {}, {}, None     # results by title, the latest of each
        root.title("16M Box Tool " + __version__)
        root.geometry("1180x720")
        root.minsize(1000, 640)
        self._build()
        self.log = Journal(lambda line: self.on_ui(self._log, line))
        self._say("Ready", "Flash writes the firmware to a new board. Test checks a board that already has it.\n\n"
                  "First time on a new board? Before the adapter goes on, power it alone and check TP5 reads 3.3 V "
                  "and TP6 about 12 V, black on TP7.")
        self.refresh()
        self.choose(None)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(50, self._drain)

    # ---- layout

    def _build(self):
        pad = {"padx": 10, "pady": 4}
        halves = ttk.PanedWindow(self.root, orient="horizontal"); halves.pack(fill="both", expand=True)
        left, right = ttk.Frame(halves), ttk.Frame(halves)
        halves.add(left, weight=3); halves.add(right, weight=2)
        ttk.Label(left, text=WIRING, wraplength=690, justify="left").pack(anchor="w", **pad)
        row = ttk.Frame(left); row.pack(fill="x", **pad)
        ttk.Label(row, text="Port").pack(side="left")
        self.port = ttk.Combobox(row, state="readonly", width=46); self.port.pack(side="left", padx=6)
        self.again = ttk.Button(row, text="Look again", command=self.refresh); self.again.pack(side="left")
        row = ttk.Frame(left); row.pack(fill="x", **pad)
        self.firmware_text = ttk.Label(row); self.firmware_text.pack(side="left")
        self.other = ttk.Button(row, text="Use another file", command=self.browse); self.other.pack(side="left", padx=6)
        self.erase = tk.BooleanVar()
        self.wipe = ttk.Checkbutton(row, text="Wipe the board first", variable=self.erase); self.wipe.pack(side="left", padx=6)
        row = ttk.Frame(left); row.pack(fill="x", **pad)
        self.b_flash = ttk.Button(row, text="Flash", command=self.flash); self.b_flash.pack(side="left")
        self.b_test = ttk.Button(row, text="Test", command=self.test); self.b_test.pack(side="left", padx=6)
        self.b_log = ttk.Button(row, text="Watch the log", command=self.watch_log); self.b_log.pack(side="left")
        self.b_stop = ttk.Button(row, text="Stop", command=self.stop.set, state="disabled"); self.b_stop.pack(side="left", padx=6)
        self.b_save = ttk.Button(row, text="Save results", command=self.save, state="disabled"); self.b_save.pack(side="right")
        self.bar = ttk.Progressbar(left, maximum=1.0); self.bar.pack(fill="x", **pad)

        # What to do now, in one place, with its buttons
        self.panel = tk.Frame(left, bg="#fff6dd", bd=1, relief="solid"); self.panel.pack(fill="x", **pad)
        self.title = tk.Label(self.panel, bg="#fff6dd", fg="#222", font=("Segoe UI", 11, "bold"), anchor="w"); self.title.pack(fill="x", padx=10, pady=(6, 0))
        self.text = tk.Label(self.panel, bg="#fff6dd", fg="#222", justify="left", anchor="nw", wraplength=670, height=8); self.text.pack(fill="x", padx=10)
        row = tk.Frame(self.panel, bg="#fff6dd"); row.pack(fill="x", padx=10, pady=(0, 8))
        self.live = tk.Label(row, bg="#fff6dd", fg="#8a5a00", font=("Segoe UI", 11), anchor="w"); self.live.pack(side="right")
        self.choices = [ttk.Button(row, text=t, command=lambda v=v: self.answers.put(v), state="disabled")
                        for t, v in (("Yes", True), ("No", False), ("Skip", None))]
        for b in self.choices:
            b.pack(side="left", padx=(0, 6))

        row = ttk.Frame(left); row.pack(fill="x", padx=10)
        ttk.Label(row, text="Checks to run:").pack(side="left")
        self.picks = [ttk.Button(row, text=t, width=w, command=c) for t, w, c in (
            ("All", 6, lambda: self.tick(lambda c: True)), ("None", 6, lambda: self.tick(lambda c: False)),
            ("Not passed yet", 15, lambda: self.tick(lambda c: c.title not in self.results or self.results[c.title].outcome != PASS)))]
        for b in self.picks:
            b.pack(side="left", padx=(6, 0))
        ttk.Label(row, text="Click a check to tick it, double-click to run just that one.").pack(side="left", padx=10)
        box = ttk.Frame(left); box.pack(fill="both", expand=True, **pad)
        self.table = ttk.Treeview(box, columns=("outcome", "detail"), height=len(CHECKS), selectmode="none")
        for column, heading, width in (("#0", "Check", 190), ("outcome", "Result", 70), ("detail", "", 430)):
            self.table.heading(column, text=heading, anchor="w"); self.table.column(column, width=width, stretch=column == "detail")
        self.table.tag_configure(PASS, foreground="#1a7a1a"); self.table.tag_configure(FAIL, foreground="#b00020")
        bar = ttk.Scrollbar(box, command=self.table.yview); bar.pack(side="right", fill="y")
        self.table.configure(yscrollcommand=bar.set); self.table.pack(side="left", fill="both", expand=True)
        self.ticked = {c.key: True for c in CHECKS}
        for c in CHECKS:
            self.table.insert("", "end", iid=c.key)
        self._paint()
        self.table.bind("<Button-1>", self._clicked)
        self.table.bind("<Double-Button-1>", self._double)

        row = ttk.Frame(right); row.pack(fill="x", **pad)
        ttk.Label(row, text="Log").pack(side="left")
        ttk.Button(row, text="Find the log file", command=self.find_log).pack(side="right")
        ttk.Button(row, text="Copy", command=self.copy_log).pack(side="right", padx=6)
        box = ttk.Frame(right); box.pack(fill="both", expand=True, **pad)
        self.log_box = tk.Text(box, width=50, state="disabled", font=("Consolas", 9), wrap="none")
        down = ttk.Scrollbar(box, command=self.log_box.yview); down.pack(side="right", fill="y")
        across = ttk.Scrollbar(box, orient="horizontal", command=self.log_box.xview); across.pack(side="bottom", fill="x")
        self.log_box.configure(yscrollcommand=down.set, xscrollcommand=across.set); self.log_box.pack(side="left", fill="both", expand=True)

    # ---- the checks and their ticks

    def _paint(self):
        """The table as it stands. The first check has no tick to take away: every run starts with it."""
        place = 0
        for c in CHECKS:
            r = self.results.get(c.title)
            # a rev D board's own checks are shown once such a board has answered, and not before
            if c.rev_d and not r and self.info.get("board") != "D":
                self.table.detach(c.key)
                continue
            self.table.move(c.key, "", place)
            place += 1
            self.table.item(c.key, text=(ON if self.ticked[c.key] else OFF) + c.title,
                            values=(r.outcome, r.detail) if r else ("", ""), tags=(r.outcome,) if r else ())

    def tick(self, want):
        self.ticked = {c.key: c is FIRST or bool(want(c)) for c in CHECKS}
        self._paint()

    def _clicked(self, event):
        key = self.table.identify_row(event.y)
        if key and key != FIRST.key and not self.busy and self.table.identify_region(event.x, event.y) in ("tree", "cell"):
            self.ticked[key] = not self.ticked[key]
            self._paint()

    def _double(self, event):
        key = self.table.identify_row(event.y)
        if key and not self.busy:
            self._clicked(event)            # the second click of the two; the ticks end as they began
            self.test({key})
        return "break"

    # ---- from the work thread to the window

    def on_ui(self, work, *args):
        self.jobs.put((work, args))

    def _drain(self):
        for _ in range(200):
            try:
                work, args = self.jobs.get_nowait()
            except queue.Empty:
                break
            work(*args)
        self.root.after(50, self._drain)

    def _log(self, line):
        b = self.log_box
        b.configure(state="normal"); b.insert("end", line + "\n")
        if int(b.index("end").split(".")[0]) > 5000:
            b.delete("1.0", "1000.0")
        b.see("end"); b.configure(state="disabled")

    def _say(self, title, text, choices=()):
        self.title["text"], self.text["text"], self.live["text"] = title, text, ""
        for b in self.choices:
            b["state"] = "normal" if b["text"] in choices else "disabled"

    def _row(self, result):
        self.results[result.title] = result
        self._paint()

    def _now(self, title):
        for c in CHECKS:
            if c.title == title:
                self.table.set(c.key, "outcome", "..."); self.table.see(c.key)

    def _board(self, mac):
        """Another board's results do not belong in this one's file."""
        if mac and self.info.get("mac") not in (None, mac):
            self.results = {FIRST.title: self.results[FIRST.title]} if FIRST.title in self.results else {}
            self._paint()

    # ---- the operator, called from the work thread

    def _answer(self, seconds):
        end = time.monotonic() + seconds
        while True:
            if self.stop.is_set():
                raise Cancelled()
            try:
                return True, self.answers.get(timeout=min(0.1, max(0.01, seconds)))
            except queue.Empty:
                if time.monotonic() >= end:
                    return False, None

    def _fresh(self):
        while not self.answers.empty():
            self.answers.get_nowait()

    def watch(self, title, text, look, yes_no=False, every=0.3):
        self._fresh()
        self.on_ui(self._say, title, text, ("Yes", "No", "Skip") if yes_no else ("Skip",))
        try:
            while True:
                done, words = look()
                self.on_ui(self.live.configure, {"text": words})
                if done:
                    return True
                given, answer = self._answer(every)
                if given:
                    return answer
        finally:
            self.on_ui(self._say, "Working", "")

    # ---- buttons

    def refresh(self):
        found = ports()
        self.devices = [d for d, _ in found]
        self.port["values"] = ["%s  %s" % (d, "" if d in w else w) if d not in w else w for d, w in found]
        if found:
            self.port.current(0)
        else:
            self.port.set("")
            self._say("No serial port", "Plug the USB-serial adapter in, then Look again.")

    def choose(self, path):
        try:
            self.firmware = Firmware(path)
            self.app_file = path
            self.firmware_text["text"] = "Firmware %s%s" % (self.firmware.version, " (your file)" if path else " (packed in)")
        except (NotFirmware, OSError) as e:
            if path:
                messagebox.showerror("16M Box Tool", str(e))
                return
            self.firmware = None
            self.firmware_text["text"] = "No firmware packed in"

    def browse(self):
        path = filedialog.askopenfilename(title="firmware.bin", filetypes=[("Firmware", "*.bin"), ("All files", "*.*")])
        if path:
            self.choose(path)

    def _start(self, work):
        i = self.port.current()
        if self.busy:
            return
        if i < 0:
            messagebox.showinfo("16M Box Tool", "Pick the adapter's port first.")
            return
        self.busy = True
        self.stop.clear()
        self._controls(False)
        threading.Thread(target=self._guarded, args=(work, self.devices[i]), daemon=True).start()

    def _guarded(self, work, port):
        try:
            self.log(describe(port))
            work(port)
        except Cancelled:
            self.log("Stopped by the person")
            self.on_ui(self._say, "Stopped", "")
        except Exception as e:
            self.log.error()
            self.on_ui(self._say, "That did not work", (str(e) or type(e).__name__) + "\n\nThe full story is in the log file.")
        finally:
            self.on_ui(self._finish)

    def _finish(self):
        self.busy = False
        self._controls(True)

    def _controls(self, on):
        for b in (self.b_flash, self.b_test, self.b_log, self.again, self.other, self.wipe, *self.picks):
            b["state"] = "normal" if on else "disabled"
        self.port["state"] = "readonly" if on else "disabled"
        self.b_stop["state"] = "disabled" if on else "normal"
        self.b_save["state"] = "normal" if on and self.results else "disabled"

    def flash(self):
        if not self.firmware:
            return messagebox.showinfo("16M Box Tool", "Choose a firmware file first.")
        firmware, erase = self.firmware, self.erase.get()
        self.bar["value"] = 0

        def work(port):
            from .flash import flash
            flash(port, firmware, log=self.log, say=lambda s, title="Flashing": self.on_ui(self._say, title, s),
                  progress=lambda f: self.on_ui(self.bar.configure, {"value": f}),
                  tick=lambda w: self.on_ui(self.live.configure, {"text": w}), cancelled=self.stop.is_set, erase=erase)
            self.on_ui(self._say, "Written and checked", "Restarting it.")
            with Link(port, self.log, self.stop.is_set) as link:
                ok = wait_for_start(link, 8)
                if not ok:
                    self.on_ui(self._say, "Written and checked", "Now tap RESET (SW1, next to the 4-pin header) to start it.")
                    ok = wait_for_start(link)
            self.on_ui(self._say, *(("The box is running", "Version %s is in. Click Test." % firmware.version) if ok else
                                    ("Not started yet", "The firmware is in, but the box has said nothing. Tap RESET, then click Test.")))
        self._start(work)

    def test(self, only=None):
        only = only or {key for key, on in self.ticked.items() if on}
        for c in CHECKS:
            if c.key in only or c is FIRST:
                self.results.pop(c.title, None)
        self.results.pop("Bench mode", None)
        self._paint()
        expected = self.firmware.version if self.firmware else None

        def work(port):
            self.on_ui(self._say, "Testing", "The checks that need nobody run by themselves.")
            with Link(port, self.log, self.stop.is_set) as link:
                bench = Bench(link, self, expected)

                def finished(result):
                    self.on_ui(self._row, result)
                    if result.title == FIRST.title:
                        self.on_ui(self._board, bench.info.get("mac"))
                        self.on_ui(self.info.update, dict(bench.info))
                        self.on_ui(self._paint)
                results = bench.run(only, started=lambda title: self.on_ui(self._now, title), finished=finished)
            stopped = next((r.detail for r in results if r.title == "Bench mode"), "")
            self.on_ui(self._finished_test, stopped)
        self._start(work)

    def _finished_test(self, stopped):
        self._say("Finished: " + report.verdict(report.complete(self.results.values())),
                  stopped or "Save results keeps a text file for this board: the latest result of every check, and when it was run.")

    def watch_log(self):
        def work(port):
            self.on_ui(self._say, "Watching the log", "What the box is saying appears below. Stop when you have seen enough.")
            with Link(port, self.log, self.stop.is_set) as link:
                while True:
                    for _ in link.lines(3600):
                        pass
        self._start(work)

    def copy_log(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.log_box.get("1.0", "end").strip())

    def find_log(self):
        if self.log.path:
            reveal(self.log.path)
        else:
            messagebox.showinfo("16M Box Tool", "The log could not be saved on this computer. What is on screen can be copied.")

    def save(self):
        path = filedialog.asksaveasfilename(initialfile=report.file_name(self.info), defaultextension=".txt")
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write(report.text(self.results.values(), self.info, __version__))

    def close(self):
        if self.busy and not messagebox.askokcancel("16M Box Tool", "Stop what it is doing and close?"):
            return
        self.stop.set()
        self.root.destroy()


def main():
    root = tk.Tk()
    Window(root)
    root.mainloop()
    return 0
