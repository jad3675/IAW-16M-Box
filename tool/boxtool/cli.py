"""The command line. With no arguments, the window."""
import argparse
import sys
import time
from pathlib import Path

from . import __version__, report
from .checks import CHECKS, FAIL, Bench, Operator, wait_for_start
from .firmware import Firmware, NotFirmware
from .journal import Journal
from .link import Cancelled, Link, LinkError, describe, pick, ports


class Terminal(Operator):
    def ask(self, title, text):
        print("\n" + text)
        while True:
            a = input("  y = yes, n = no, s = skip: ").strip().lower()
            if a[:1] in ("y", "n", "s"):
                return {"y": True, "n": False, "s": None}[a[0]]

    def watch(self, title, text, look, yes_no=False, every=0.3):
        if yes_no:
            # The box has to be kept at it while the person looks, so the question runs beside it.
            import threading
            answer = []
            asker = threading.Thread(target=lambda: answer.append(self.ask(title, text)), daemon=True)
            asker.start()
            while not answer:
                look()
                asker.join(every)
            return answer[0]
        print("\n" + text + "\n  (Ctrl-C to skip)")
        try:
            while True:
                done, words = look()
                print("\r  %-24s" % words, end="", flush=True)
                if done:
                    print()
                    return True
                time.sleep(every)
        except KeyboardInterrupt:
            print()
            return None


def do_ports(args):
    for device, what in ports():
        print(device, what)
    return 0


def do_flash(args):
    from .flash import flash
    firmware = Firmware(args.file)
    port = pick(args.port)
    last = [-1]

    def progress(f):
        if int(f * 100) != last[0]:
            last[0] = int(f * 100)
            print("\r  %3d%%" % last[0], end="" if f < 1 else "\n", flush=True)
    args.log(describe(port))

    def say(text, title=""):
        print("\n" + (title + "\n  " if title else "") + text.replace("\n\n", " "), flush=True)
    flash(port, firmware, log=args.log, say=say, progress=progress, erase=args.erase, baud=args.baud)
    print("Written and checked. Restarting it.")
    with Link(port, log=args.log) as link:
        if not wait_for_start(link, 8):
            print("Tap RESET to start it.")
            if not wait_for_start(link):
                raise LinkError("The box has not started. Tap RESET, then run the test.")
    print("The box is running.")
    return 0


def chosen(text):
    """"led,wb" as keys: a whole key, or the start of several."""
    keys = set()
    for word in text.lower().replace(" ", "").split(","):
        hits = {c.key for c in CHECKS if c.key == word} or {c.key for c in CHECKS if word and c.key.startswith(word)}
        if not hits:
            raise LinkError("No check called \"%s\". There are: %s." % (word, ", ".join(c.key for c in CHECKS)))
        keys |= hits
    return keys


def do_test(args):
    if args.list:
        for c in CHECKS:
            print("%-9s %-22s %s" % (c.key, c.title, "" if c.person else "by itself"))
        return 0
    only = chosen(args.only) if args.only else None
    expected = None
    try:
        expected = Firmware().version
    except NotFirmware:
        pass
    port = pick(args.port)
    args.log(describe(port))
    with Link(port, log=args.log) as link:
        bench = Bench(link, Terminal(), expected)
        results = bench.run(only, guided=not args.auto, finished=lambda r: print("%-24s %-8s %s" % (r.title, r.outcome, r.detail)))
    print("\nResult: " + report.verdict(results if only else report.complete(results)))
    if args.report:
        path = Path(args.report)
        path = path / report.file_name(bench.info) if path.is_dir() else path
        path.write_text(report.text(results, bench.info, __version__), encoding="utf-8")
        print("Saved " + str(path))
    return 1 if any(r.outcome == FAIL for r in results) else 0


def do_log(args):
    with Link(pick(args.port), log=args.log) as link:
        try:
            while True:
                for _ in link.lines(3600):
                    pass
        except KeyboardInterrupt:
            return 0


def parser():
    p = argparse.ArgumentParser(prog="16M-Box-Tool", description="Flashes and bench-tests the 16M daughter box. With no arguments, opens a window.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="command")
    sub.add_parser("ports", help="list serial ports").set_defaults(run=do_ports)
    f = sub.add_parser("flash", help="write the firmware through J5")
    f.add_argument("--file", help="another firmware.bin instead of the one packed in")
    f.add_argument("--erase", action="store_true", help="wipe the board first: code, name, paired phones, calibration")
    f.add_argument("--baud", type=int, default=460800)
    f.set_defaults(run=do_flash)
    t = sub.add_parser("test", help="bench test, no bike connected")
    t.add_argument("--auto", action="store_true", help="only the steps that need nobody")
    t.add_argument("--only", metavar="CHECKS", help="some of them, for instance --only adc,led,wb1")
    t.add_argument("--list", action="store_true", help="list the checks and their names for --only")
    t.add_argument("--report", help="save the results to this file or folder")
    t.set_defaults(run=do_test)
    l = sub.add_parser("log", help="show what the box is saying")
    l.set_defaults(run=do_log)
    for s in (f, t, l):
        s.add_argument("--port", help="COM5, for instance; not needed with one adapter plugged in")
        s.add_argument("--verbose", action="store_true", help="show the log as well as saving it")
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    if not args.command:
        from .gui import main as window
        return window()
    if args.command == "ports" or getattr(args, "list", False):
        return args.run(args)
    args.log = Journal(print if args.verbose or args.command == "log" else lambda line: None)
    try:
        return args.run(args)
    except (LinkError, NotFirmware, OSError) as e:
        args.log.error()
        print("\n" + str(e), file=sys.stderr)
        return 2
    except (Cancelled, KeyboardInterrupt):
        args.log("Stopped by the person")
        print("\nStopped.")
        return 3
    finally:
        if args.log.path:
            print("Log: %s" % args.log.path)
        args.log.close()
